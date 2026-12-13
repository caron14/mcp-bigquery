"""Custom exceptions for MCP BigQuery server."""

from __future__ import annotations

import logging
import re
from collections.abc import Callable
from typing import Any

from google.api_core.exceptions import (
    BadRequest,
    Conflict,
    Forbidden,
    GoogleAPIError,
    InternalServerError,
    NotFound,
    ServiceUnavailable,
    TooManyRequests,
    Unauthorized,
)

logger = logging.getLogger(__name__)

_API_PREFIX_RE = re.compile(
    r"^\d{3}\s+(?:GET|POST|PUT|PATCH|DELETE)\s+https?://\S+?(?::\s*|\s+)",
    re.IGNORECASE,
)
_URL_RE = re.compile(r"https?://\S+", re.IGNORECASE)
_BEARER_RE = re.compile(r"\bBearer\s+[A-Za-z0-9._~+/=-]+", re.IGNORECASE)
_OAUTH_TOKEN_RE = re.compile(r"\bya29\.[A-Za-z0-9._-]+\b")
_API_KEY_RE = re.compile(r"\bAIza[0-9A-Za-z_-]{10,}\b")
_PRIVATE_KEY_RE = re.compile(
    r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?-----END [A-Z ]*PRIVATE KEY-----", re.DOTALL
)
_SERVICE_ACCOUNT_RE = re.compile(r"\b[\w.+-]+@[\w-]+\.iam\.gserviceaccount\.com\b", re.IGNORECASE)
_UNIX_PATH_RE = re.compile(
    r"(?:(?<=^)|(?<=[\s'\"(=:]))/(?:Users|home|var|tmp|etc|opt|private|root|srv|proc|sys)(?:/[^\s'\"`,;)]+)+"
)
_WINDOWS_PATH_RE = re.compile(r"\b[A-Za-z]:\\(?:[^\s'\"`,;)]+\\)*[^\s'\"`,;)]+")
_SAFE_ERROR_DETAIL_KEYS = frozenset({"message", "location", "reason", "locationType"})


def sanitize_error_message(message: str, *, max_length: int = 500) -> str:
    """Strip API URLs, credentials, and local paths from an error message."""
    cleaned = _API_PREFIX_RE.sub("", message.strip())
    cleaned = _PRIVATE_KEY_RE.sub("[redacted-key]", cleaned)
    cleaned = _BEARER_RE.sub("Bearer [redacted]", cleaned)
    cleaned = _OAUTH_TOKEN_RE.sub("[redacted-token]", cleaned)
    cleaned = _API_KEY_RE.sub("[redacted-key]", cleaned)
    cleaned = _SERVICE_ACCOUNT_RE.sub("[redacted-service-account]", cleaned)
    cleaned = _URL_RE.sub("[redacted-url]", cleaned)
    cleaned = _UNIX_PATH_RE.sub("[redacted-path]", cleaned)
    cleaned = _WINDOWS_PATH_RE.sub("[redacted-path]", cleaned)
    cleaned = " ".join(cleaned.split())
    if len(cleaned) > max_length:
        cleaned = cleaned[: max_length - 3].rstrip() + "..."
    return cleaned or "BigQuery request failed."


def _sanitize_error_details(errors: Any) -> list[dict[str, Any]] | None:
    """Keep only safe, allowlisted fields from BigQuery error details."""
    if not isinstance(errors, list):
        return None
    sanitized: list[dict[str, Any]] = []
    for item in errors:
        if not isinstance(item, dict):
            continue
        safe_item: dict[str, Any] = {}
        for key in _SAFE_ERROR_DETAIL_KEYS:
            if key in item and item[key] is not None:
                val = item[key]
                safe_item[key] = sanitize_error_message(val) if isinstance(val, str) else val
        if safe_item:
            sanitized.append(safe_item)
    return sanitized or None


class MCPBigQueryError(Exception):
    """Base exception for MCP BigQuery server.

    Every error carries remediation metadata (``hint`` / ``retryable`` /
    ``docs_url``) so that LLM clients can self-recover and human users know
    the next action without hunting through documentation.
    """

    default_hint: str | None = "Run `mcp-bigquery doctor` to diagnose your setup."
    docs_url: str | None = "https://caron14.github.io/mcp-bigquery/troubleshooting/"

    def __init__(
        self,
        message: str,
        code: str | None = None,
        details: Any | None = None,
        hint: str | None = None,
        retryable: bool = False,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.code = code or "UNKNOWN_ERROR"
        self.details = details
        self.hint = hint if hint is not None else self.default_hint
        self.retryable = retryable

    def to_dict(self) -> dict[str, Any]:
        """Convert exception to dictionary for response."""
        result: dict[str, Any] = {"code": self.code, "message": self.message}
        if self.details is not None:
            result["details"] = self.details
        if self.hint:
            result["hint"] = self.hint
        result["retryable"] = self.retryable
        if self.docs_url:
            result["docs_url"] = self.docs_url
        return result


class SQLValidationError(MCPBigQueryError):
    """SQL validation error."""

    def __init__(
        self,
        message: str,
        location: tuple[int, int] | None = None,
        details: Any | None = None,
    ) -> None:
        super().__init__(message, code="INVALID_SQL", details=details)
        self.location = location

    def to_dict(self) -> dict[str, Any]:
        """Convert exception to dictionary with location information."""
        result = super().to_dict()
        if self.location is not None:
            result["location"] = {"line": self.location[0], "column": self.location[1]}
        return result


class SQLAnalysisError(MCPBigQueryError):
    """SQL analysis error."""

    def __init__(self, message: str, details: Any | None = None) -> None:
        super().__init__(message, code="ANALYSIS_ERROR", details=details)


class AuthenticationError(MCPBigQueryError):
    """Authentication error."""

    default_hint = (
        "Run `gcloud auth application-default login` (or set "
        "GOOGLE_APPLICATION_CREDENTIALS to a service-account key), then "
        "verify with `mcp-bigquery doctor`."
    )

    def __init__(self, message: str, details: Any | None = None) -> None:
        super().__init__(message, code="AUTH_ERROR", details=details)


class ConfigurationError(MCPBigQueryError):
    """Configuration error."""

    default_hint = (
        "Check BQ_PROJECT / BQ_LOCATION / LOG_LEVEL in your MCP host "
        "configuration, then run `mcp-bigquery doctor`."
    )

    def __init__(self, message: str, details: Any | None = None) -> None:
        super().__init__(message, code="CONFIG_ERROR", details=details)


class DatasetNotFoundError(MCPBigQueryError):
    """Dataset not found error."""

    def __init__(self, dataset_id: str, project_id: str | None = None) -> None:
        message = (
            f"Dataset not found: {project_id}.{dataset_id}"
            if project_id
            else f"Dataset not found: {dataset_id}"
        )
        super().__init__(
            message,
            code="DATASET_NOT_FOUND",
            hint=(
                "Call bq_list_datasets to see the available datasets, and "
                "check that project_id and dataset_id are spelled correctly."
            ),
        )
        self.dataset_id = dataset_id
        self.project_id = project_id


class TableNotFoundError(MCPBigQueryError):
    """Table not found error."""

    def __init__(self, table_id: str, dataset_id: str, project_id: str | None = None) -> None:
        message = (
            f"Table not found: {project_id}.{dataset_id}.{table_id}"
            if project_id
            else f"Table not found: {dataset_id}.{table_id}"
        )
        super().__init__(
            message,
            code="TABLE_NOT_FOUND",
            hint=(
                "Call bq_list_tables with the dataset_id to see the available "
                "tables. You may also pass a fully-qualified name such as "
                "'project.dataset.table' as table_id."
            ),
        )
        self.table_id = table_id
        self.dataset_id = dataset_id
        self.project_id = project_id


class PermissionError(MCPBigQueryError):
    """Permission error."""

    default_hint = (
        "Grant roles/bigquery.jobUser (dry-run jobs) and roles/bigquery.dataViewer "
        "(metadata) to your user or service account, then run "
        "`mcp-bigquery doctor`. See the IAM guide: "
        "https://caron14.github.io/mcp-bigquery/authentication/"
    )

    def __init__(self, message: str, resource: str | None = None) -> None:
        details = {"resource": resource} if resource else None
        super().__init__(message, code="PERMISSION_DENIED", details=details)


class RateLimitError(MCPBigQueryError):
    """Rate limit error."""

    def __init__(
        self, message: str = "Rate limit exceeded", retry_after: int | None = None
    ) -> None:
        details = {"retry_after": retry_after} if retry_after else None
        super().__init__(
            message,
            code="RATE_LIMIT_EXCEEDED",
            details=details,
            hint="Wait a moment and retry. This error is usually transient.",
            retryable=True,
        )


class InvalidParameterError(MCPBigQueryError):
    """Invalid parameter error."""

    def __init__(self, parameter: str, message: str, expected_type: str | None = None) -> None:
        full_message = f"Invalid parameter '{parameter}': {message}"
        details = (
            {"parameter": parameter, "expected_type": expected_type}
            if expected_type
            else {"parameter": parameter}
        )
        super().__init__(full_message, code="INVALID_PARAMETER", details=details)


def extract_error_location(error_message: str) -> tuple[int, int] | None:
    """Extract error location (line, column) from BigQuery error message."""
    from .constants import REGEX_PATTERNS

    # 1. Bracket format: [line:col] or at [line:col]
    match1 = re.search(REGEX_PATTERNS["error_location_brackets"], error_message)
    if match1:
        return int(match1.group(1)), int(match1.group(2))

    # 2. Near line format: near line X, column Y or at line X, column Y
    match2 = re.search(REGEX_PATTERNS["error_location_near_line_col"], error_message, re.IGNORECASE)
    if match2:
        line = int(match2.group(1))
        col = int(match2.group(2)) if match2.group(2) else 1
        return line, col

    # 3. Near X:Y format: near X:Y
    match3 = re.search(REGEX_PATTERNS["error_location_near_xy"], error_message, re.IGNORECASE)
    if match3:
        return int(match3.group(1)), int(match3.group(2))

    return None


def _handle_not_found(error: GoogleAPIError) -> MCPBigQueryError:
    msg = str(error).lower()
    if "dataset" in msg:
        match = re.search(r"dataset\s+([a-zA-Z0-9_-]+:[a-zA-Z0-9_-]+|[a-zA-Z0-9_-]+)", msg)
        dataset_id = match.group(1) if match else "unknown"
        if ":" in dataset_id:
            project_id, dataset_id = dataset_id.split(":", 1)
            return DatasetNotFoundError(dataset_id, project_id)
        return DatasetNotFoundError(dataset_id)
    elif "table" in msg:
        match = re.search(
            r"table\s+([a-zA-Z0-9_-]+:[a-zA-Z0-9_-]+\.[a-zA-Z0-9_-]+|[a-zA-Z0-9_-]+\.[a-zA-Z0-9_-]+)",
            msg,
        )
        if match:
            table_ref = match.group(1)
            parts = table_ref.replace(":", ".").split(".")
            if len(parts) == 3:
                return TableNotFoundError(parts[2], parts[1], parts[0])
            elif len(parts) == 2:
                return TableNotFoundError(parts[1], parts[0])
        return TableNotFoundError("unknown", "unknown")
    return MCPBigQueryError("Requested BigQuery resource was not found.", code="NOT_FOUND")


def _handle_bad_request(error: GoogleAPIError) -> MCPBigQueryError:
    raw_message = str(error)
    loc = extract_error_location(raw_message)
    safe_message = sanitize_error_message(raw_message)
    errors = _sanitize_error_details(getattr(error, "errors", None))
    if loc is not None:
        return SQLValidationError(safe_message, location=loc, details=errors)
    return SQLValidationError(safe_message, details=errors)


# Declare types for mapping
ErrorHandler = Callable[[GoogleAPIError], MCPBigQueryError]

ERROR_MAPPING: dict[type[GoogleAPIError], ErrorHandler] = {
    NotFound: _handle_not_found,
    Forbidden: lambda _err: PermissionError("Permission denied accessing BigQuery resource."),
    Unauthorized: lambda _err: AuthenticationError("BigQuery authentication failed."),
    TooManyRequests: lambda _err: RateLimitError("BigQuery rate limit or quota exceeded."),
    BadRequest: _handle_bad_request,
    Conflict: lambda _err: MCPBigQueryError("BigQuery resource conflict.", code="CONFLICT"),
    ServiceUnavailable: lambda _err: MCPBigQueryError(
        "BigQuery service is temporarily unavailable.",
        code="SERVICE_UNAVAILABLE",
        hint="BigQuery is temporarily unavailable; wait and retry.",
        retryable=True,
    ),
    InternalServerError: lambda _err: MCPBigQueryError(
        "BigQuery encountered an internal server error.",
        code="INTERNAL_ERROR",
        hint="This error is usually transient; wait a moment and retry.",
        retryable=True,
    ),
}


def handle_bigquery_error(error: GoogleAPIError) -> MCPBigQueryError:
    """Convert Google API errors to safe MCP BigQuery errors using declarative mapping."""
    logger.warning("BigQuery API error (%s): %s", type(error).__name__, error)
    error_class = type(error)

    # Exact match check
    if error_class in ERROR_MAPPING:
        return ERROR_MAPPING[error_class](error)

    # Subclass match check
    for exc_type, handler in ERROR_MAPPING.items():
        if isinstance(error, exc_type):
            return handler(error)

    # Fallback string matching
    error_message = str(error)
    if "403" in error_message or "permission" in error_message.lower():
        return PermissionError("Permission denied accessing BigQuery resource.")
    elif "404" in error_message:
        return _handle_not_found(error)
    elif "401" in error_message or "authentication" in error_message.lower():
        return AuthenticationError("BigQuery authentication failed.")
    elif "429" in error_message or "quota" in error_message.lower():
        return RateLimitError("BigQuery rate limit or quota exceeded.")
    elif "400" in error_message:
        return _handle_bad_request(error)

    return MCPBigQueryError("BigQuery API request failed.", code="BIGQUERY_API_ERROR")
