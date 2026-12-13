"""MCP Prompts: guided, one-click workflows for users who don't know what to ask.

Hosts render these templates with the user's arguments.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class PromptDef:
    """A prompt template: name, description, arguments, message builder."""

    name: str
    description: str
    arguments: tuple[tuple[str, str, bool], ...]  # (name, description, required)

    def build(self, args: dict[str, str]) -> str:
        builder = _BUILDERS[self.name]
        return builder(args)


def _filled(args: dict[str, str], key: str, placeholder: str) -> str:
    value = (args.get(key) or "").strip()
    return value if value else placeholder


def _check_cost(args: dict[str, str]) -> str:
    sql = _filled(args, "sql", "<paste your SQL here>")
    return (
        "Call bq_dry_run_sql once to validate this SQL and estimate its cost. "
        "If it fails, explain the error and suggest a fix. On success, report USD, "
        "human-readable scan size, referenced tables and output columns. "
        "If expensive, suggest a cheaper query and estimate the revised SQL. "
        "Label simulated demo results clearly. Never execute the query.\n\n"
        f"SQL:\n{sql}"
    )


def _explain_table(args: dict[str, str]) -> str:
    table = _filled(args, "table", "<project.dataset.table>")
    return (
        "Explain this BigQuery table to me.\n"
        f"Table: {table}\n"
        "Steps:\n"
        "1. Call bq_describe_table (you may pass the fully-qualified name as "
        "table_id). Summarize each column: name, type, mode, and description.\n"
        "2. Note partitioning and clustering if present, and what that means "
        "for query cost.\n"
        "3. If the table is not found, call bq_list_tables on the dataset and "
        "show me the closest matches instead of just failing.\n"
        "Use a Markdown table for the schema. Keep it concise."
    )


def _find_table(args: dict[str, str]) -> str:
    keyword = _filled(args, "keyword", "<keyword, e.g. orders>")
    dataset = args.get("dataset", "").strip()
    scope = f"in dataset '{dataset}'" if dataset else "in this project"
    return (
        f'I want to find a BigQuery table related to "{keyword}" {scope}.\n'
        "Steps:\n"
        "1. Call bq_list_datasets if you don't know the dataset yet.\n"
        f"2. Call bq_list_tables on the relevant dataset(s) and pick tables whose "
        f'name or description matches "{keyword}".\n'
        "3. For the best match, call bq_describe_table and summarize the schema.\n"
        "If nothing matches, list the datasets/tables you checked so I can "
        "correct the keyword."
    )


def _review_query(args: dict[str, str]) -> str:
    sql = _filled(args, "sql", "<paste your SQL here>")
    return (
        "Review this BigQuery SQL for correctness, safety, and cost. Do all of "
        "this with tools, not guesses:\n"
        "1. bq_validate_query_syntax for a quick offline sanity check.\n"
        "2. bq_dry_run_sql once for validation and cost. Report any error, "
        "or the estimated USD and human-readable scan size. Label demo estimates.\n"
        "3. bq_extract_dependencies to list the tables/columns it depends on.\n"
        "Give a short verdict (inconclusive in demo mode), plus the top "
        "3 risks or optimizations (e.g. SELECT *, missing partition filter). "
        "If any step fails, explain the fix instead of stopping.\n\n"
        f"SQL:\n{sql}"
    )


_BUILDERS = {
    "bq-check-cost": _check_cost,
    "bq-explain-table": _explain_table,
    "bq-find-table": _find_table,
    "bq-review-query": _review_query,
}

PROMPT_DEFS: list[PromptDef] = [
    PromptDef(
        name="bq-check-cost",
        description="Validate a SQL query and estimate its cost before running it (safe dry-run).",
        arguments=(("sql", "The SQL query to check", True),),
    ),
    PromptDef(
        name="bq-explain-table",
        description="Explain a BigQuery table: columns, types, partitioning, and cost implications.",
        arguments=(("table", "Fully-qualified table name, e.g. project.dataset.table", True),),
    ),
    PromptDef(
        name="bq-find-table",
        description="Find a table by keyword, starting from datasets in the project.",
        arguments=(
            ("keyword", "What you are looking for, e.g. orders", True),
            ("dataset", "Optional dataset to search within", False),
        ),
    ),
    PromptDef(
        name="bq-review-query",
        description="Review SQL end-to-end: syntax, validity, cost, and dependencies.",
        arguments=(("sql", "The SQL query to review", True),),
    ),
]


def get_prompt_def(name: str) -> PromptDef | None:
    """Return the prompt definition for ``name`` or ``None``."""
    matches = [p for p in PROMPT_DEFS if p.name == name]
    return matches[0] if matches else None
