"""MCP server for BigQuery dry-run operations.

Safety invariant: every query path uses ``QueryJobConfig(dry_run=True,
use_query_cache=False)``. The only row-reading tool is ``bq_preview_table``
(``client.list_rows``, no query job), gated by an explicit opt-in.
"""

import asyncio
import json
import logging
import re
from datetime import date, datetime
from typing import Any, cast

import mcp.server.stdio
import mcp.types as types
from google.cloud import bigquery
from google.cloud.exceptions import BadRequest
from mcp.server import NotificationOptions, Server

from . import __version__
from .clients import get_bigquery_client
from .config import get_config
from .exceptions import InvalidParameterError, SQLAnalysisError, handle_bigquery_error
from .prompts import PROMPT_DEFS, get_prompt_def
from .schema_explorer import (
    describe_table,
    get_table_info,
    list_datasets,
    list_tables,
    preview_table,
)
from .sql_analyzer import SQLAnalyzer
from .utils import format_error_response

logger = logging.getLogger(__name__)

server = Server("mcp-bigquery")

SERVER_INSTRUCTIONS = """\
This server provides SAFE, dry-run-only BigQuery analysis. It never executes
queries and never incurs query charges.

Working rules:
1. For cost or readiness, call bq_dry_run_sql once per query. This also
   validates the SQL. Report USD and bytes scanned in human-readable units.
   Use bq_validate_sql only for validation alone. Treat demo results as
   simulated, including validation and costs.
2. Use fully-qualified table names (project.dataset.table) whenever possible.
   If the project is ambiguous, ask the user or use bq_list_datasets first.
3. When a table/column is reported missing, self-recover: list datasets /
   tables or describe the table instead of only repeating the error.
4. bq_validate_query_syntax and bq_extract_dependencies are offline static
   analysis (no BigQuery connection, no credentials needed).
5. bq_preview_table reads actual row data; its contents are sent to the
   model provider. Warn the user before using it on tables that may contain
   personal or sensitive data.
6. Use the hint field when present to recover from errors.
"""

_READ_ONLY_REMOTE = types.ToolAnnotations(
    readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=True
)
_READ_ONLY_LOCAL = types.ToolAnnotations(
    readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False
)

_SQL_PROP = {"type": "string", "description": "The SQL query to analyze"}
_PARAMS_PROP = {
    "type": "object",
    "description": (
        "Optional named query parameters referenced as @name in the SQL. "
        "Values keep their JSON types: numbers become INT64/FLOAT64, booleans BOOL, "
        "'YYYY-MM-DD' strings DATE, arrays ARRAY, objects STRUCT. To force a type, "
        'use {"type": "INT64", "value": 30}.'
    ),
    "additionalProperties": True,
}
_PROJECT_PROP = {
    "type": "string",
    "description": "GCP project ID. Optional; defaults to BQ_PROJECT env var or ADC project.",
}
_LOCATION_PROP = {
    "type": "string",
    "description": "BigQuery location, e.g. US, EU, asia-northeast1. Optional.",
}

TOOL_DEFS: list[tuple[str, str, dict[str, Any], types.ToolAnnotations]] = [
    (
        "bq_validate_sql",
        "Validate SQL via BigQuery dry-run when only a validity check is needed. "
        "Returns isValid and error details on failure. For cost or output schema, "
        "use bq_dry_run_sql alone. For offline checks use bq_validate_query_syntax.",
        {
            "type": "object",
            "properties": {
                "sql": _SQL_PROP,
                "params": _PARAMS_PROP,
                "project_id": _PROJECT_PROP,
                "location": _LOCATION_PROP,
            },
            "required": ["sql"],
        },
        _READ_ONLY_REMOTE,
    ),
    (
        "bq_dry_run_sql",
        "Validate SQL and estimate cost in one BigQuery dry-run. Returns "
        "totalBytesProcessed, usdEstimate, referencedTables and schemaPreview. "
        "Report the USD estimate and bytes scanned. No execution or charge. "
        "pricePerTiB defaults to SAFE_PRICE_PER_TIB or 5.0.",
        {
            "type": "object",
            "properties": {
                "sql": _SQL_PROP,
                "params": _PARAMS_PROP,
                "pricePerTiB": {
                    "type": "number",
                    "description": "USD price per TiB scanned (default: env SAFE_PRICE_PER_TIB or 5.0)",
                },
                "project_id": _PROJECT_PROP,
                "location": _LOCATION_PROP,
            },
            "required": ["sql"],
        },
        _READ_ONLY_REMOTE,
    ),
    (
        "bq_extract_dependencies",
        "Statically extract table and column dependencies from SQL locally "
        "(no BigQuery connection, no credentials, works offline in demo mode). "
        "Use to answer 'what does this query read?' or to list referenced "
        "tables before validation. Table existence is not checked.",
        {
            "type": "object",
            "properties": {"sql": _SQL_PROP},
            "required": ["sql"],
        },
        _READ_ONLY_LOCAL,
    ),
    (
        "bq_validate_query_syntax",
        "Quick OFFLINE syntax sanity check with heuristic warnings "
        "(SELECT *, missing WHERE on DELETE/UPDATE, legacy SQL hints). "
        "No BigQuery connection and no credentials are used, so results are "
        "advisory only.",
        {
            "type": "object",
            "properties": {"sql": _SQL_PROP},
            "required": ["sql"],
        },
        _READ_ONLY_LOCAL,
    ),
    (
        "bq_list_datasets",
        "List datasets in a BigQuery project (first step when exploring an "
        "unknown project). Returns dataset_count and datasets[]. By default "
        "this is a lightweight listing; set detail=true to also fetch each "
        "dataset's metadata (slower on large projects). project_id is "
        "optional and defaults to BQ_PROJECT/ADC.",
        {
            "type": "object",
            "properties": {
                "project_id": _PROJECT_PROP,
                "max_results": {
                    "type": "integer",
                    "description": "Maximum datasets to return (default: all, max 10000)",
                },
                "detail": {
                    "type": "boolean",
                    "description": "Fetch full metadata per dataset (default false; slower)",
                    "default": False,
                },
            },
        },
        _READ_ONLY_REMOTE,
    ),
    (
        "bq_list_tables",
        "List tables/views in one dataset, including type and (in detail "
        "mode) size/row counts. dataset_id may be fully-qualified as "
        "'project.dataset'. If the user names a table but not its dataset, "
        "call bq_list_datasets first. detail=false (default) is fast and "
        "lightweight; detail=true fetches per-table metadata and is slower. "
        "Returns truncated=true plus counts when max_results cuts the list.",
        {
            "type": "object",
            "properties": {
                "dataset_id": {
                    "type": "string",
                    "description": "Dataset ID, or 'project.dataset'",
                },
                "project_id": _PROJECT_PROP,
                "max_results": {
                    "type": "integer",
                    "description": "Maximum tables to return (max 10000)",
                },
                "table_type_filter": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "Filter by table types (TABLE, VIEW, EXTERNAL, MATERIALIZED_VIEW)",
                },
                "detail": {
                    "type": "boolean",
                    "description": "Fetch full metadata per table (default false; slower)",
                    "default": False,
                },
            },
            "required": ["dataset_id"],
        },
        _READ_ONLY_REMOTE,
    ),
    (
        "bq_describe_table",
        "Get a table's column schema (name/type/mode/description, including "
        "nested RECORD fields), partitioning, clustering and basic "
        "statistics. Use this to answer 'what columns does table X have?' "
        "and before writing queries against it. table_id may be a "
        "fully-qualified 'project.dataset.table' (then dataset_id may be "
        "omitted in practice but is still accepted). For storage/encryption/"
        "view-definition details use bq_get_table_info instead.",
        {
            "type": "object",
            "properties": {
                "table_id": {
                    "type": "string",
                    "description": "Table ID or fully-qualified 'project.dataset.table'",
                },
                "dataset_id": {
                    "type": "string",
                    "description": "Dataset ID (optional when table_id is 'dataset.table' or 'project.dataset.table')",
                },
                "project_id": _PROJECT_PROP,
                "format_output": {
                    "type": "boolean",
                    "description": "Also return the schema as a formatted text table",
                },
            },
            "required": ["table_id"],
        },
        _READ_ONLY_REMOTE,
    ),
    (
        "bq_get_table_info",
        "Get comprehensive table metadata: statistics, partitioning, "
        "clustering, encryption, time-travel, and view/materialized-view "
        "definitions. Use for 'tell me about this table' operational "
        "questions. For the plain column list, bq_describe_table is the "
        "lighter choice. table_id may be fully-qualified "
        "'project.dataset.table'.",
        {
            "type": "object",
            "properties": {
                "table_id": {
                    "type": "string",
                    "description": "Table ID or fully-qualified 'project.dataset.table'",
                },
                "dataset_id": {
                    "type": "string",
                    "description": "Dataset ID (optional when table_id is 'dataset.table' or 'project.dataset.table')",
                },
                "project_id": _PROJECT_PROP,
            },
            "required": ["table_id"],
        },
        _READ_ONLY_REMOTE,
    ),
    (
        "bq_preview_table",
        "Preview up to 10 actual rows of a table WITHOUT any query job or "
        "charge (uses the tabledata.list API). WARNING: row contents are "
        "sent to the model provider - warn the user before using this on "
        "tables that may contain personal/sensitive data, and prefer "
        "bq_describe_table when only the schema is needed. This tool is "
        "disabled unless the operator sets MCP_BQ_ENABLE_PREVIEW=true "
        "(it is hidden from the tool list while disabled). max_results is "
        "hard-capped at 10.",
        {
            "type": "object",
            "properties": {
                "dataset_id": {
                    "type": "string",
                    "description": "Dataset ID (optional when table_id is 'dataset.table' or 'project.dataset.table')",
                },
                "table_id": {
                    "type": "string",
                    "description": "Table ID or fully-qualified 'project.dataset.table'",
                },
                "project_id": _PROJECT_PROP,
                "max_results": {
                    "type": "integer",
                    "description": "Maximum rows to preview (default: 5, hard limit: 10)",
                    "default": 5,
                },
            },
            "required": ["table_id"],
        },
        _READ_ONLY_REMOTE,
    ),
]

_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_TIMESTAMP_RE = re.compile(
    r"^\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}(:\d{2})?(\.\d+)?(Z|[+-]\d{2}:?\d{2})?$"
)
_EXPLICIT_TYPES = {
    "STRING",
    "INT64",
    "FLOAT64",
    "BOOL",
    "DATE",
    "TIMESTAMP",
    "DATETIME",
    "BYTES",
    "NUMERIC",
}


def _scalar_api_value(value: Any) -> str | None:
    if value is None:
        return None
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, datetime | date):
        return value.isoformat()
    return str(value)


def _infer_scalar_type(value: Any) -> str:
    if isinstance(value, bool):
        return "BOOL"
    if isinstance(value, int):
        return "INT64"
    if isinstance(value, float):
        return "FLOAT64"
    if isinstance(value, datetime):
        return "TIMESTAMP"
    if isinstance(value, date):
        return "DATE"
    if isinstance(value, str):
        if _DATE_RE.match(value):
            return "DATE"
        if _TIMESTAMP_RE.match(value):
            return "TIMESTAMP"
    return "STRING"


def _build_parameter(name: str, value: Any) -> Any:
    """Build one typed BigQuery query parameter from a JSON value.

    Explicit form: ``{"type": "INT64", "value": 30}`` forces the type.
    Otherwise the type is inferred (bool/int/float/date-like strings keep
    their types, lists become ARRAY, objects become STRUCT).
    """
    if isinstance(value, dict) and set(value.keys()) == {"type", "value"}:
        forced = str(value["type"]).upper()
        if forced not in _EXPLICIT_TYPES:
            supported = ", ".join(sorted(_EXPLICIT_TYPES))
            raise InvalidParameterError(
                name,
                f"Unsupported BigQuery parameter type {value['type']!r}. "
                f"Supported types: {supported}.",
            )
        return bigquery.ScalarQueryParameter(name, forced, _scalar_api_value(value["value"]))
    if value is None:
        return bigquery.ScalarQueryParameter(name, "STRING", None)
    if isinstance(value, bool):
        return bigquery.ScalarQueryParameter(name, "BOOL", _scalar_api_value(value))
    if isinstance(value, int):
        return bigquery.ScalarQueryParameter(name, "INT64", str(value))
    if isinstance(value, float):
        return bigquery.ScalarQueryParameter(name, "FLOAT64", repr(value))
    if isinstance(value, list | tuple):
        non_null = [item for item in value if item is not None]
        elem_type = _infer_scalar_type(non_null[0]) if non_null else "STRING"
        return bigquery.ArrayQueryParameter(
            name, elem_type, [_scalar_api_value(item) for item in value]
        )
    if isinstance(value, dict):
        return bigquery.StructQueryParameter(
            name, *[_build_parameter(str(k), v) for k, v in value.items()]
        )
    type_name = _infer_scalar_type(value)
    return bigquery.ScalarQueryParameter(name, type_name, _scalar_api_value(value))


def build_query_parameters(params: dict[str, Any] | None) -> list[Any]:
    """
    Build typed BigQuery query parameters from a dictionary.

    JSON-native types are preserved (int -> INT64, float -> FLOAT64,
    bool -> BOOL, date/timestamp-like strings -> DATE/TIMESTAMP,
    arrays -> ARRAY, objects -> STRUCT). Use the explicit
    ``{"type": ..., "value": ...}`` form to force a scalar type.
    """
    if not params:
        return []
    return [_build_parameter(str(name), value) for name, value in params.items()]


def _preview_enabled() -> bool:
    config = get_config()
    return bool(config.enable_preview or config.demo_mode)


@server.list_tools()  # type: ignore[misc, no-untyped-call]
async def handle_list_tools() -> list[types.Tool]:
    """List available MCP tools (preview is hidden while disabled)."""
    logger.debug("Listing available tools")
    tools: list[types.Tool] = []
    for name, description, schema, annotations in TOOL_DEFS:
        if name == "bq_preview_table" and not _preview_enabled():
            continue
        tools.append(
            types.Tool(
                name=name, description=description, inputSchema=schema, annotations=annotations
            )
        )
    return tools


@server.list_prompts()  # type: ignore[misc, no-untyped-call]
async def handle_list_prompts() -> list[types.Prompt]:
    """List guided prompt templates (slash commands in MCP hosts)."""
    return [
        types.Prompt(
            name=prompt.name,
            description=prompt.description,
            arguments=[
                types.PromptArgument(name=arg_name, description=arg_desc, required=required)
                for arg_name, arg_desc, required in prompt.arguments
            ],
        )
        for prompt in PROMPT_DEFS
    ]


@server.get_prompt()  # type: ignore[misc, no-untyped-call]
async def handle_get_prompt(name: str, arguments: dict[str, str] | None) -> types.GetPromptResult:
    """Render a prompt template with user-supplied arguments."""
    prompt = get_prompt_def(name)
    if prompt is None:
        raise ValueError(f"Unknown prompt: {name}")
    text = prompt.build(arguments or {})
    return types.GetPromptResult(
        description=prompt.description,
        messages=[
            types.PromptMessage(role="user", content=types.TextContent(type="text", text=text))
        ],
    )


@server.call_tool()  # type: ignore[misc]
async def handle_call_tool(
    name: str, arguments: dict[str, Any]
) -> list[types.TextContent | types.ImageContent | types.EmbeddedResource]:
    """Handle tool execution requests; failures return structured JSON errors."""
    logger.info(f"Executing tool: {name}")
    arguments = arguments or {}

    handlers = {
        "bq_validate_sql": lambda args: validate_sql(
            sql=args["sql"],
            params=args.get("params"),
            project_id=args.get("project_id"),
            location=args.get("location"),
        ),
        "bq_dry_run_sql": lambda args: dry_run_sql(
            sql=args["sql"],
            params=args.get("params"),
            price_per_tib=args.get("pricePerTiB"),
            project_id=args.get("project_id"),
            location=args.get("location"),
        ),
        "bq_extract_dependencies": lambda args: extract_dependencies(sql=args["sql"]),
        "bq_validate_query_syntax": lambda args: validate_query_syntax(sql=args["sql"]),
        "bq_list_datasets": lambda args: list_datasets(
            project_id=args.get("project_id"),
            max_results=args.get("max_results"),
            detail=args.get("detail", False),
        ),
        "bq_list_tables": lambda args: list_tables(
            dataset_id=args["dataset_id"],
            project_id=args.get("project_id"),
            max_results=args.get("max_results"),
            table_type_filter=args.get("table_type_filter"),
            detail=args.get("detail", False),
        ),
        "bq_describe_table": lambda args: describe_table(
            table_id=args["table_id"],
            dataset_id=args.get("dataset_id"),
            project_id=args.get("project_id"),
            format_output=args.get("format_output", False),
        ),
        "bq_get_table_info": lambda args: get_table_info(
            table_id=args["table_id"],
            dataset_id=args.get("dataset_id"),
            project_id=args.get("project_id"),
        ),
        "bq_preview_table": lambda args: preview_table(
            dataset_id=args.get("dataset_id"),
            table_id=args["table_id"],
            project_id=args.get("project_id"),
            max_results=args.get("max_results", 5),
        ),
    }

    handler = handlers.get(name)
    if handler is None:
        result: dict[str, Any] = {
            "error": {
                "code": "UNKNOWN_TOOL",
                "message": f"Unknown tool: {name}",
                "hint": "Call list_tools to see the available tools.",
                "retryable": False,
            }
        }
        return [types.TextContent(type="text", text=json.dumps(result, indent=2))]

    try:
        result = await cast(Any, handler)(arguments)
    except KeyError as exc:
        missing = str(exc).strip("'")
        result = {
            "error": {
                "code": "INVALID_PARAMETER",
                "message": f"Missing required argument: {missing}",
                "hint": "Check the tool's input schema (call list_tools) and pass all required arguments.",
                "retryable": False,
            }
        }
    except Exception as exc:
        logger.exception("Tool %s failed", name)
        result = {"error": format_error_response(exc)}

    if name == "bq_validate_sql" and "error" in result:
        result["isValid"] = False
    if get_config().demo_mode:
        result["demo"] = True
    return [types.TextContent(type="text", text=json.dumps(result, indent=2, default=str))]


def _execute_dry_run(
    sql: str, params: dict[str, Any] | None, project_id: str | None, location: str | None
) -> Any:
    """Run a BigQuery dry-run in a worker thread (keeps the event loop free)."""
    client = get_bigquery_client(project_id=project_id, location=location)
    job_config = bigquery.QueryJobConfig(
        dry_run=True,
        use_query_cache=False,
        query_parameters=build_query_parameters(params),
    )
    return client.query(sql, job_config=job_config)


def _bad_request_result(exc: BadRequest) -> dict[str, Any]:
    formatted = handle_bigquery_error(exc).to_dict()
    safe_msg = formatted["message"]
    if "Table not found" in safe_msg and not safe_msg.startswith("Table not found."):
        formatted["message"] = (
            f"Table not found. {safe_msg}. Please verify the table exists and you have access, "
            "or list tables with bq_list_tables."
        )
        formatted["hint"] = "Call bq_list_tables for the dataset to see the available tables."
    elif "Column not found" in safe_msg:
        formatted["message"] = (
            f"Column not found. {safe_msg}. Please check column names and spelling, "
            "or inspect the schema with bq_describe_table."
        )
    return {"error": formatted}


async def validate_sql(
    sql: str,
    params: dict[str, Any] | None = None,
    project_id: str | None = None,
    location: str | None = None,
) -> dict[str, Any]:
    """Validate SQL and return the original isValid response field."""
    try:
        await asyncio.to_thread(_execute_dry_run, sql, params, project_id, location)
    except BadRequest as exc:
        return {"isValid": False, **_bad_request_result(exc)}
    except Exception as exc:
        return {"isValid": False, "error": format_error_response(exc)}

    if get_config().demo_mode:
        return {
            "isValid": True,
            "demo": True,
            "summary": "Demo syntax check passed. BigQuery has not validated this SQL.",
        }
    return {"isValid": True, "summary": "BigQuery dry-run passed. Nothing was executed."}


async def dry_run_sql(
    sql: str,
    params: dict[str, Any] | None = None,
    price_per_tib: float | None = None,
    project_id: str | None = None,
    location: str | None = None,
) -> dict[str, Any]:
    """Perform a dry-run of a BigQuery SQL query and estimate its cost.

    Price precedence: explicit argument > ``SAFE_PRICE_PER_TIB`` env > 5.0.
    """
    try:
        query_job = await asyncio.to_thread(_execute_dry_run, sql, params, project_id, location)
        if price_per_tib is None:
            price_per_tib = get_config().safe_price_per_tib

        bytes_processed = query_job.total_bytes_processed or 0
        tib_processed = bytes_processed / (2**40)
        usd_estimate = round(tib_processed * float(price_per_tib), 6)

        referenced_tables = []
        if query_job.referenced_tables:
            for table_ref in query_job.referenced_tables:
                referenced_tables.append(
                    {
                        "project": table_ref.project,
                        "dataset": table_ref.dataset_id,
                        "table": table_ref.table_id,
                    }
                )

        schema_preview = []
        if query_job.schema:
            for field in query_job.schema:
                schema_preview.append(
                    {
                        "name": field.name,
                        "type": field.field_type,
                        "mode": field.mode,
                    }
                )

        result: dict[str, Any] = {
            "totalBytesProcessed": bytes_processed,
            "usdEstimate": usd_estimate,
            "pricePerTiB": float(price_per_tib),
            "referencedTables": referenced_tables,
            "schemaPreview": schema_preview,
            "summary": (
                f"Estimated cost ${usd_estimate:.6g} for {bytes_processed:,} bytes scanned "
                f"at ${float(price_per_tib)}/TiB. Dry-run only; nothing was executed."
            ),
        }
        warn_threshold = get_config().cost_warn_usd
        if warn_threshold is not None and usd_estimate > warn_threshold:
            result["warning"] = (
                f"Estimated cost ${usd_estimate:.6g} exceeds your MCP_BQ_COST_WARN_USD "
                f"threshold of ${warn_threshold}. Consider adding a partition filter "
                "or selecting fewer columns before running this query."
            )
        if get_config().demo_mode:
            result["demo"] = True
            result["summary"] = (
                f"Simulated estimate ${usd_estimate:.6g} for {bytes_processed:,} bytes. BigQuery has not checked this SQL."
            )
        return result
    except BadRequest as e:
        return _bad_request_result(e)
    except Exception as e:
        return {"error": format_error_response(e)}


async def extract_dependencies(sql: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
    """Analyze SQL text. params remains accepted for Python callers."""
    try:
        analyzer = SQLAnalyzer(sql)
        return analyzer.extract_dependencies()
    except Exception:
        logger.exception("Failed to extract SQL dependencies")
        return {"error": SQLAnalysisError("Failed to analyze SQL query.").to_dict()}


async def validate_query_syntax(sql: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
    """Check SQL text offline. params remains accepted for Python callers."""
    try:
        analyzer = SQLAnalyzer(sql)
        return analyzer.validate_syntax_enhanced()
    except Exception:
        logger.exception("Failed to validate SQL syntax")
        return {"error": SQLAnalysisError("Failed to validate SQL syntax.").to_dict()}


async def main() -> None:
    """Run the MCP server over stdio."""
    async with mcp.server.stdio.stdio_server() as (read_stream, write_stream):
        await server.run(
            read_stream,
            write_stream,
            mcp.server.InitializationOptions(
                server_name="mcp-bigquery",
                server_version=__version__,
                instructions=SERVER_INSTRUCTIONS,
                capabilities=server.get_capabilities(
                    notification_options=NotificationOptions(),
                    experimental_capabilities={},
                ),
            ),
        )


if __name__ == "__main__":
    asyncio.run(main())
