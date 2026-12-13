"""Dataset exploration helpers."""

from __future__ import annotations

from typing import Any

from google.api_core.exceptions import GoogleAPIError

from ..clients import get_bigquery_client
from ..exceptions import MCPBigQueryError
from ..logging_config import get_logger
from ..utils import format_error_response
from ..validators import ListDatasetsRequest, validate_request
from .describe import serialize_timestamp

logger = get_logger(__name__)


async def list_datasets(
    project_id: str | None = None,
    max_results: int | None = None,
    detail: bool = False,
) -> dict[str, Any]:
    """List datasets; lightweight by default, full metadata when detail=True."""
    try:
        request = validate_request(
            ListDatasetsRequest,
            {"project_id": project_id, "max_results": max_results, "detail": detail},
        )
    except MCPBigQueryError as exc:
        return {"error": format_error_response(exc)}

    try:
        return await _list_datasets_impl(request)
    except MCPBigQueryError as exc:
        return {"error": format_error_response(exc)}
    except GoogleAPIError as exc:
        return {"error": format_error_response(exc)}
    except Exception:  # pragma: no cover - defensive guard
        logger.exception("Unexpected error while listing datasets")
        wrapped = MCPBigQueryError(
            "An internal error occurred while listing datasets. Check server logs for details.",
            code="LIST_DATASETS_ERROR",
        )
        return {"error": format_error_response(wrapped)}


async def _list_datasets_impl(request: ListDatasetsRequest) -> dict[str, Any]:
    client = get_bigquery_client(project_id=request.project_id)
    project = request.project_id or client.project

    datasets: list[dict[str, Any]] = []
    list_kwargs: dict[str, Any] = {"project": project}
    if request.max_results is not None:
        list_kwargs["max_results"] = request.max_results + 1

    iterator = client.list_datasets(**list_kwargs)

    # Lightweight by default: avoid one get_dataset call per dataset (N+1),
    # which makes this tool time out on large projects.
    truncated = False
    for dataset in iterator:
        if request.max_results is not None and len(datasets) >= request.max_results:
            truncated = True
            break
        entry: dict[str, Any] = {
            "dataset_id": dataset.dataset_id,
            "project": dataset.project,
        }
        if request.detail:
            ref = client.get_dataset(dataset.reference)
            entry.update(
                {
                    "location": ref.location,
                    "created": serialize_timestamp(ref.created),
                    "modified": serialize_timestamp(ref.modified),
                    "description": ref.description,
                    "labels": ref.labels or {},
                    "default_table_expiration_ms": ref.default_table_expiration_ms,
                    "default_partition_expiration_ms": ref.default_partition_expiration_ms,
                }
            )
        datasets.append(entry)

    return {
        "project": project,
        "dataset_count": len(datasets),
        "datasets": datasets,
        "truncated": truncated,
        "summary": f"Found {len(datasets)} dataset(s) in {project}.",
    }
