"""Factories and utilities for constructing configured BigQuery clients."""

from __future__ import annotations

import time
from collections.abc import Callable
from functools import partial

from google.auth.exceptions import DefaultCredentialsError
from google.cloud import bigquery
from google.cloud.exceptions import GoogleCloudError

from ..config import get_config
from ..exceptions import (
    AuthenticationError,
    ConfigurationError,
    MCPBigQueryError,
    PermissionError,
    handle_bigquery_error,
)
from ..logging_config import get_logger, log_performance

logger = get_logger(__name__)


def _resolve_target(project_id: str | None, location: str | None) -> tuple[str | None, str | None]:
    """Resolve project and location values using configuration defaults when needed."""
    config = get_config()
    resolved_project = project_id or config.project_id
    resolved_location = location or config.location
    return resolved_project, resolved_location


@log_performance(logger, "create_bigquery_client")
def _instantiate_client(
    project_id: str | None, location: str | None, *, max_retries: int = 3, retry_delay: float = 1.0
) -> bigquery.Client:
    """Instantiate a BigQuery client with optional dry-run validation."""
    resolved_project, resolved_location = _resolve_target(project_id, location)

    try:
        client = bigquery.Client(project=resolved_project, location=resolved_location)
    except DefaultCredentialsError as exc:
        raise AuthenticationError(
            "Application Default Credentials not found. "
            "Run 'gcloud auth application-default login' or set GOOGLE_APPLICATION_CREDENTIALS."
        ) from exc
    except GoogleCloudError as exc:
        raise handle_bigquery_error(exc) from exc
    except Exception as exc:  # pragma: no cover - defensive guard
        logger.exception("Unexpected error while creating BigQuery client")
        raise MCPBigQueryError(
            "Failed to initialize BigQuery client. Check server logs for details.",
            code="CLIENT_INIT_ERROR",
        ) from exc

    # Ensure we have a resolved project after client creation
    if not client.project and not resolved_project:
        raise ConfigurationError(
            "Unable to determine the target project. "
            "Set BQ_PROJECT or provide project_id explicitly."
        )

    # Perform a lightweight dry-run to surface credential issues early.
    # Apply exponential backoff retry strategy for transient connection errors
    for attempt in range(1, max_retries + 1):
        try:
            client.query(
                "SELECT 1", job_config=bigquery.QueryJobConfig(dry_run=True, use_query_cache=False)
            )
            break
        except GoogleCloudError as exc:
            bq_err = handle_bigquery_error(exc)

            # Auth or Permission errors should fail fast
            if isinstance(bq_err, AuthenticationError | PermissionError):
                raise bq_err from exc

            # On last attempt, raise the mapped domain exception
            if attempt == max_retries:
                raise bq_err from exc

            logger.warning(
                "Transient dry-run query failure on client validation (attempt %d/%d): %s. Retrying...",
                attempt,
                max_retries,
                str(exc),
            )
            time.sleep(retry_delay * (2 ** (attempt - 1)))

    return client


def get_bigquery_client(
    project_id: str | None = None,
    location: str | None = None,
    use_cache: bool = True,
    *,
    builder: Callable[[str | None, str | None], bigquery.Client] = _instantiate_client,
) -> bigquery.Client:
    """
    Get a configured BigQuery client with optional caching support.

    Args:
        project_id: Target GCP project (falls back to configuration/ADC default).
        location: BigQuery location to target for requests.
        use_cache: When True, reuse clients keyed by (project, location).
        builder: Client factory callable (primarily for testing).
    """
    resolved_project, resolved_location = _resolve_target(project_id, location)

    # Offline demo mode (--demo / MCP_BQ_DEMO=true): never touch the network.
    if get_config().demo_mode:
        from ..demo import make_demo_client

        return make_demo_client(resolved_project, resolved_location)  # type: ignore[return-value]

    if not use_cache:
        return builder(resolved_project, resolved_location)

    from ..cache import get_client_cache  # Local import to avoid cycle

    client_cache = get_client_cache()
    return client_cache.get_client(
        project_id=resolved_project,
        location=resolved_location,
        builder=builder,
    )


def get_bigquery_client_with_retry(
    project_id: str | None = None,
    location: str | None = None,
    *,
    max_retries: int = 3,
    retry_delay: float = 1.0,
) -> bigquery.Client:
    """Compatibility entry point using the factory's single validation retry loop."""
    if max_retries < 1 or retry_delay < 0:
        raise ConfigurationError("max_retries must be positive and retry_delay nonnegative.")
    return get_bigquery_client(
        project_id,
        location,
        use_cache=False,
        builder=partial(_instantiate_client, max_retries=max_retries, retry_delay=retry_delay),
    )
