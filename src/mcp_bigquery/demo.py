"""Offline demo client: lets new users try every tool without GCP credentials.

Enabled with ``--demo`` or ``MCP_BQ_DEMO=true``. All responses are marked
with ``"demo": true`` at the MCP layer. No network access, no billing.

The demo intentionally mimics the small surface of ``google.cloud.bigquery``
that the schema explorer and SQL tools use, via the existing builder seam in
``clients/factory.py``.
"""

from __future__ import annotations

import datetime
import re
from collections.abc import Iterator
from typing import Any

from google.cloud.exceptions import BadRequest, NotFound as BQNotFound

from .sql_analyzer import SQLAnalyzer

DEMO_PROJECT = "demo-project"
_DEMO_DATASETS = ["analytics", "demo"]

_SCHEMA: dict[str, list[dict[str, Any]]] = {
    "users": [
        {
            "name": "user_id",
            "field_type": "INT64",
            "mode": "REQUIRED",
            "description": "Primary key",
        },
        {"name": "email", "field_type": "STRING", "mode": "NULLABLE", "description": "Login email"},
        {
            "name": "created_at",
            "field_type": "TIMESTAMP",
            "mode": "REQUIRED",
            "description": "Signup timestamp",
        },
        {
            "name": "profile",
            "field_type": "RECORD",
            "mode": "NULLABLE",
            "description": "Nested profile",
            "fields": [
                {"name": "display_name", "field_type": "STRING", "mode": "NULLABLE"},
                {"name": "age", "field_type": "INT64", "mode": "NULLABLE"},
            ],
        },
    ],
    "events": [
        {"name": "event_id", "field_type": "STRING", "mode": "REQUIRED"},
        {"name": "event_date", "field_type": "DATE", "mode": "REQUIRED"},
        {"name": "event_type", "field_type": "STRING", "mode": "NULLABLE"},
        {"name": "value", "field_type": "FLOAT64", "mode": "NULLABLE"},
    ],
    "orders": [
        {"name": "order_id", "field_type": "INT64", "mode": "REQUIRED"},
        {"name": "user_id", "field_type": "INT64", "mode": "REQUIRED"},
        {"name": "total", "field_type": "NUMERIC", "mode": "NULLABLE"},
        {"name": "status", "field_type": "STRING", "mode": "NULLABLE"},
    ],
}

_ROWS: dict[str, list[dict[str, Any]]] = {
    "users": [
        {"user_id": 1, "email": "alice@example.com", "created_at": "2024-01-01T09:00:00+00:00"},
        {"user_id": 2, "email": "bob@example.com", "created_at": "2024-01-02T10:30:00+00:00"},
        {"user_id": 3, "email": "carol@example.com", "created_at": "2024-01-03T15:45:00+00:00"},
    ],
    "events": [
        {"event_id": "e1", "event_date": "2024-01-01", "event_type": "click", "value": 1.5},
        {"event_id": "e2", "event_date": "2024-01-02", "event_type": "view", "value": 2.5},
    ],
    "orders": [
        {"order_id": 1001, "user_id": 1, "total": "49.99", "status": "shipped"},
        {"order_id": 1002, "user_id": 2, "total": "12.50", "status": "pending"},
    ],
}

_NOW = datetime.datetime(2024, 1, 10, 12, 0, 0, tzinfo=datetime.timezone.utc)


class _Field:
    def __init__(self, spec: dict[str, Any]) -> None:
        self.name = spec["name"]
        self.field_type = spec["field_type"]
        self.mode = spec.get("mode", "NULLABLE")
        self.description = spec.get("description")
        self.fields = [_Field(child) for child in spec.get("fields", [])] or None


class _TableRef:
    def __init__(self, project: str, dataset_id: str, table_id: str) -> None:
        self.project = project
        self.dataset_id = dataset_id
        self.table_id = table_id
        self.reference = f"{project}.{dataset_id}.{table_id}"

    def __str__(self) -> str:
        return self.reference


class _DatasetRef:
    def __init__(self, project: str, dataset_id: str) -> None:
        self.project = project
        self.dataset_id = dataset_id
        self.reference = self

    def table(self, table_id: str) -> _TableRef:
        return _TableRef(self.project, self.dataset_id, table_id)


class _DatasetListItem:
    def __init__(self, project: str, dataset_id: str) -> None:
        self.project = project
        self.dataset_id = dataset_id
        self.reference = _DatasetRef(project, dataset_id)


class _Dataset:
    def __init__(self, project: str, dataset_id: str) -> None:
        self.project = project
        self.dataset_id = dataset_id
        self.location = "US"
        self.created = _NOW
        self.modified = _NOW
        self.description = f"Demo dataset {dataset_id} (offline sample data)"
        self.labels = {"demo": "true"}
        self.default_table_expiration_ms = None
        self.default_partition_expiration_ms = None


class _TableListItem:
    def __init__(self, project: str, dataset_id: str, table_id: str) -> None:
        self.project = project
        self.dataset_id = dataset_id
        self.table_id = table_id
        self.table_type = "TABLE"
        self.reference = _TableRef(project, dataset_id, table_id)


class _Table:
    def __init__(self, project: str, dataset_id: str, table_id: str) -> None:
        self.project = project
        self.dataset_id = dataset_id
        self.table_id = table_id
        self.table_type = "TABLE"
        self.schema = [_Field(spec) for spec in _SCHEMA.get(table_id, [])]
        self.description = f"Demo table {table_id} (offline sample data)"
        self.created = _NOW
        self.modified = _NOW
        self.expires = None
        self.labels = {"demo": "true"}
        self.num_bytes = 2048
        self.num_rows = len(_ROWS.get(table_id, []))
        self.num_long_term_bytes = 1024
        self.num_active_logical_bytes = 2048
        self.num_active_physical_bytes = 2048
        self.num_long_term_logical_bytes = 1024
        self.num_long_term_physical_bytes = 1024
        self.num_total_logical_bytes = 2048
        self.num_total_physical_bytes = 2048
        self.location = "US"
        self.partitioning_type = None
        self.time_partitioning = None
        self.range_partitioning = None
        self.clustering_fields = None
        self.self_link = None
        self.etag = "demo"
        self.encryption_configuration = None
        self.friendly_name = table_id
        self.streaming_buffer = None
        self.max_time_travel_hours = 168
        self.view_query = None
        self.view_use_legacy_sql = None
        self.mview_query = None
        self.mview_last_refresh_time = None
        self.mview_enable_refresh = None
        self.mview_refresh_interval_minutes = None
        self.external_data_configuration = None
        self.table_constraints = None


class _QueryJob:
    def __init__(self, sql: str) -> None:
        self.total_bytes_processed = 2_654_199 + 37 * len(sql)
        analyzer = SQLAnalyzer(sql)
        deps = analyzer.extract_dependencies()
        self.referenced_tables = []
        for table in deps["tables"]:
            parts = (table["full_name"] or "").split(".")
            if len(parts) == 3:
                self.referenced_tables.append(_TableRef(parts[0], parts[1], parts[2]))
            elif len(parts) == 2:
                self.referenced_tables.append(_TableRef(DEMO_PROJECT, parts[0], parts[1]))
        if not self.referenced_tables:
            # Fallback for unquoted two-part names the analyzer flattens.
            for match in re.finditer(
                r"(?:FROM|JOIN)\s+`?([\w\-]+)\.([\w\-]+)`?", sql, re.IGNORECASE
            ):
                self.referenced_tables.append(
                    _TableRef(DEMO_PROJECT, match.group(1), match.group(2))
                )
        self.schema = [_Field(spec) for spec in _SCHEMA["users"][:2]]


def _demo_syntax_error(sql: str) -> str | None:
    if not sql.strip():
        return "Syntax error: query is empty"
    if re.search(r",\s*(FROM|WHERE|GROUP|ORDER)\b", sql, re.IGNORECASE):
        m = re.search(r",\s*(FROM|WHERE|GROUP|ORDER)\b", sql, re.IGNORECASE)
        col = (m.start() + 1) if m else 1
        return f"Syntax error: Unexpected ',' at [1:{col}]"
    if sql.count("(") != sql.count(")"):
        return "Syntax error: Unbalanced parentheses"
    if sql.count("'") % 2 != 0:
        return "Syntax error: Unclosed string literal"
    return None


class DemoBigQueryClient:
    """In-memory stand-in for ``google.cloud.bigquery.Client`` (offline)."""

    def __init__(self, project: str | None = None, location: str | None = None) -> None:
        self.project = project or DEMO_PROJECT
        self.location = location or "US"

    # -- query -------------------------------------------------------------
    def query(self, sql: str, job_config: Any = None) -> _QueryJob:
        error = _demo_syntax_error(sql)
        if error:
            raise BadRequest(error)  # type: ignore[no-untyped-call]
        return _QueryJob(sql)

    # -- datasets ----------------------------------------------------------
    def list_datasets(
        self, project: str | None = None, max_results: int | None = None
    ) -> Iterator[_DatasetListItem]:
        items = [_DatasetListItem(project or self.project, d) for d in _DEMO_DATASETS]
        return iter(items[:max_results] if max_results else items)

    def get_dataset(self, ref: Any) -> _Dataset:
        dataset_id = ref.dataset_id if hasattr(ref, "dataset_id") else str(ref).split(".")[-1]
        if dataset_id not in _DEMO_DATASETS:
            raise BQNotFound(f"Dataset not found: {dataset_id}")  # type: ignore[no-untyped-call]
        return _Dataset(self.project, dataset_id)

    def dataset(self, dataset_id: str, project: str | None = None) -> _DatasetRef:
        return _DatasetRef(project or self.project, dataset_id)

    # -- tables ------------------------------------------------------------
    def list_tables(
        self, dataset: str | None = None, max_results: int | None = None
    ) -> Iterator[_TableListItem]:
        dataset_id = (dataset or "").split(".")[-1] or "analytics"
        if dataset_id not in _DEMO_DATASETS:
            raise BQNotFound(f"Dataset not found: {dataset_id}")  # type: ignore[no-untyped-call]
        items = [_TableListItem(self.project, dataset_id, t) for t in _SCHEMA]
        return iter(items[:max_results] if max_results else items)

    def get_table(self, ref: Any) -> _Table:
        if isinstance(ref, _TableRef):
            project, dataset_id, table_id = ref.project, ref.dataset_id, ref.table_id
        else:
            parts = str(ref).split(".")
            if len(parts) == 3:
                project, dataset_id, table_id = parts
            elif len(parts) == 2:
                project, dataset_id, table_id = self.project, parts[0], parts[1]
            else:
                raise BQNotFound(f"Table not found: {ref}")  # type: ignore[no-untyped-call]
        if table_id not in _SCHEMA:
            raise BQNotFound(f"Table not found: {project}.{dataset_id}.{table_id}")  # type: ignore[no-untyped-call]
        return _Table(project, dataset_id, table_id)

    # -- preview -----------------------------------------------------------
    def list_rows(self, table_ref: Any, max_results: int | None = None) -> Iterator[dict[str, Any]]:
        table_id = (
            table_ref.table_id if hasattr(table_ref, "table_id") else str(table_ref).split(".")[-1]
        )
        if table_id not in _SCHEMA:
            raise BQNotFound(f"Table not found: {table_id}")  # type: ignore[no-untyped-call]
        rows = _ROWS.get(table_id, [])
        return iter(rows[:max_results] if max_results else rows)


def make_demo_client(
    project_id: str | None = None, location: str | None = None
) -> DemoBigQueryClient:
    """Factory entry point used by ``get_bigquery_client`` in demo mode."""
    return DemoBigQueryClient(project=project_id, location=location)
