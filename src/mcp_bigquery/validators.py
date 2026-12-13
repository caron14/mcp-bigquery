"""Input validation models using Pydantic for MCP BigQuery server."""

from __future__ import annotations

from typing import Annotated, Any, TypeVar

from pydantic import BaseModel, Field, ValidationError, field_validator, model_validator

from .constants import TableType
from .exceptions import InvalidParameterError

PROJECT_ID_PATTERN = r"^(?:[a-z][a-z0-9-]{4,28}[a-z0-9]|[a-z0-9.-]+:[a-z][a-z0-9-]{4,28}[a-z0-9])$"

# Common custom types to make the validation definitions DRY
ProjectId = Annotated[str, Field(pattern=PROJECT_ID_PATTERN)]
DatasetId = Annotated[str, Field(min_length=1, max_length=1024)]
TableId = Annotated[str, Field(min_length=1, max_length=1024)]

T = TypeVar("T", bound=BaseModel)


def _expand_refs(data: Any, *, include_table: bool) -> Any:
    """Resolve all supplied identifiers together before field validation."""
    if not isinstance(data, dict):
        return data
    out = dict(data)
    parents: dict[str, tuple[str, ...]] = {"dataset_id": ("project_id",)}
    if include_table:
        parents["table_id"] = ("project_id", "dataset_id")
    for field, keys in parents.items():
        raw = out.get(field)
        if not isinstance(raw, str):
            continue
        # Split from the right to preserve dots in domain-scoped project IDs.
        parts = [p.strip().strip("`") for p in raw.rsplit(".", len(keys))]
        if not all(parts):
            raise ValueError(f"Empty identifier in {field}")
        out[field] = parts.pop()
        for key, value in zip(reversed(keys), reversed(parts)):
            if out.get(key) is not None and out[key] != value:
                raise ValueError(
                    f"{key} conflicts with {field}. Pass matching IDs or omit the redundant {key}"
                )
            out[key] = value
    return out


class ListDatasetsRequest(BaseModel):
    """Request model for listing datasets."""

    project_id: ProjectId | None = Field(None)
    max_results: int | None = Field(None, ge=1, le=10000)
    detail: bool = Field(False)


class ListTablesRequest(BaseModel):
    """Request model for listing tables."""

    dataset_id: DatasetId
    project_id: ProjectId | None = Field(None)
    max_results: int | None = Field(None, ge=1, le=10000)
    table_type_filter: list[str] | None = Field(None)
    detail: bool = Field(False)

    @model_validator(mode="before")
    @classmethod
    def _expand_dataset_ref(cls, data: Any) -> Any:
        return _expand_refs(data, include_table=False)

    @field_validator("table_type_filter")
    @classmethod
    def validate_table_types(cls, v: list[str] | None) -> list[str] | None:
        """Validate table types are valid."""
        if v is None:
            return v

        valid_types = {t.value for t in TableType}
        for table_type in v:
            if table_type not in valid_types:
                raise ValueError(f"Invalid table type: {table_type}. Must be one of {valid_types}")

        return v


class _TableRefMixin(BaseModel):
    """Shared expansion of ``project.dataset.table`` style references."""

    table_id: TableId
    dataset_id: DatasetId
    project_id: ProjectId | None = Field(None)

    @model_validator(mode="before")
    @classmethod
    def _expand_table_ref(cls, data: Any) -> Any:
        return _expand_refs(data, include_table=True)


class DescribeTableRequest(_TableRefMixin):
    """Request model for describing a table."""

    format_output: bool = Field(False)


class GetTableInfoRequest(_TableRefMixin):
    """Request model for getting table info."""


class PreviewTableRequest(_TableRefMixin):
    """Request model for previewing table data."""

    max_results: int = Field(5, ge=1)


def validate_request(request_class: type[T], data: dict[str, Any]) -> T:
    """
    Validate request data using a Pydantic model.

    Args:
        request_class: The Pydantic model class to use for validation
        data: The data to validate

    Returns:
        Validated model instance

    Raises:
        InvalidParameterError: If validation fails
    """
    try:
        return request_class(**data)
    except ValidationError as e:
        errors = e.errors()
        if errors:
            first_error = errors[0]
            loc = first_error.get("loc", ())
            field_name = str(loc[0]) if loc else "request"
            msg = first_error.get("msg", "Validation error").removeprefix("Value error, ")
            if not loc:
                raise InvalidParameterError("request", f"{msg}.") from e
            raise InvalidParameterError(
                field_name,
                f"Validation error for field '{field_name}': {msg}. " + _field_example(field_name),
            ) from e
        raise InvalidParameterError("request", str(e)) from e
    except Exception as e:
        raise InvalidParameterError("request", str(e)) from e


def _field_example(field_name: str) -> str:
    examples = {
        "dataset_id": 'Example: "analytics", or fully-qualified "project.dataset".',
        "table_id": 'Example: "users", or "project.dataset.users".',
        "project_id": 'Example: "my-gcp-project" (lowercase letters, digits, hyphens).',
        "max_results": "Example: 100.",
    }
    return examples.get(field_name, "")
