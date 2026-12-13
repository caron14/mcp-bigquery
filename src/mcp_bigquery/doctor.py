"""Diagnose server configuration and, on request, one host's JSON settings."""

from __future__ import annotations

import json
import os
import shutil
import sys
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

import google.auth

from .clients import get_bigquery_client
from .config import Config, get_config
from .exceptions import ConfigurationError
from .wizard import GUI_HOSTS, HOST_CONFIG_PATHS, SERVER_NAME, host_section, loads_jsonc

_PASS, _WARN, _FAIL, _INFO = "PASS", "WARN", "FAIL", "INFO"

_PLACEHOLDER_PROJECTS = {
    "your-gcp-project-id",
    "your-project-id",
    "your-gcp-project",
    "your_project_id",
    "あなたのプロジェクトid",
    "あなたのgcpプロジェクトid",
}


@dataclass
class CheckResult:
    name: str
    status: str
    detail: str
    fix: str | None = None


def config_failure(exc: ConfigurationError) -> CheckResult:
    return CheckResult(
        "config",
        _FAIL,
        str(exc),
        "Correct the setting in your environment or .env file and rerun doctor.",
    )


def _short_error(exc: Exception, limit: int = 160) -> str:
    first_line = str(exc).strip().splitlines()[0] if str(exc).strip() else type(exc).__name__
    return first_line if len(first_line) <= limit else first_line[: limit - 1] + "…"


def _check_host(host: str, *, expect_demo: bool = False) -> CheckResult:
    name = f"host-config:{host}"
    path = HOST_CONFIG_PATHS[host]()
    try:
        data = loads_jsonc(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        data = {}
    except (OSError, ValueError):
        return CheckResult(
            name,
            _FAIL,
            f"Cannot read {path} as JSON/JSONC.",
            "Check file permissions and JSON syntax.",
        )
    section = host_section(host)
    servers = data.get(section) if isinstance(data, dict) else None
    entry = servers.get(SERVER_NAME) if isinstance(servers, dict) else None
    if not isinstance(entry, dict):
        return CheckResult(
            name,
            _WARN,
            f"No {SERVER_NAME} entry in {path}.",
            f"Run mcp-bigquery init --host {host} with your project or --demo.",
        )

    cmd = entry.get("command")
    if not isinstance(cmd, str) or not cmd.strip():
        return CheckResult(
            name,
            _WARN,
            f"{SERVER_NAME} entry in {path} has no command.",
            f"Run uvx mcp-bigquery init --host {host} to regenerate the entry.",
        )
    cmd_path = Path(cmd)
    if cmd_path.is_absolute():
        if not cmd_path.exists():
            return CheckResult(
                name,
                _WARN,
                f"Configured command does not exist: {cmd}",
                f"Re-run uvx mcp-bigquery init --host {host} to update the path.",
            )
    else:
        resolved = shutil.which(cmd)
        if not resolved:
            return CheckResult(
                name,
                _WARN,
                f"Configured command {cmd!r} was not found on PATH.",
                f"Install {cmd} or re-run uvx mcp-bigquery init --host {host}.",
            )
        if host in GUI_HOSTS:
            return CheckResult(
                name,
                _WARN,
                f"{path} uses bare command {cmd!r}; GUI hosts may not inherit your shell PATH.",
                f"Set command to {resolved!r} or re-run uvx mcp-bigquery init --host {host}.",
            )

    raw_env = entry.get("env")
    env: dict[str, Any] = raw_env if isinstance(raw_env, dict) else {}
    raw_project = str(env.get("BQ_PROJECT") or env.get("GOOGLE_CLOUD_PROJECT") or "").strip()
    if raw_project.lower() in _PLACEHOLDER_PROJECTS:
        return CheckResult(
            name,
            _WARN,
            f"{path} still has placeholder BQ_PROJECT={raw_project!r}.",
            f"Replace it with your real GCP project ID or run uvx mcp-bigquery init --host {host} --project YOUR_PROJECT_ID.",
        )

    raw_args = entry.get("args")
    args: list[Any] = raw_args if isinstance(raw_args, list) else []
    entry_demo = "--demo" in args or str(env.get("MCP_BQ_DEMO", "")).strip().lower() in {
        "true",
        "1",
        "yes",
        "on",
    }
    if entry_demo and not expect_demo:
        return CheckResult(
            name,
            _WARN,
            f"{path} is still configured in demo mode (--demo).",
            f"Run uvx mcp-bigquery init --host {host} --project YOUR_PROJECT_ID to switch to real BigQuery.",
        )

    return CheckResult(name, _PASS, f"Found {SERVER_NAME} in {path}.")


def _check_bigquery(cfg: Config, offline: bool) -> list[CheckResult]:
    try:
        _, adc_project = google.auth.default()  # type: ignore[no-untyped-call]
    except Exception:
        if os.environ.get("GOOGLE_APPLICATION_CREDENTIALS"):
            fix = "Check that GOOGLE_APPLICATION_CREDENTIALS points to a readable, valid credentials file."
        elif shutil.which("gcloud"):
            fix = "Run gcloud auth application-default login."
        else:
            fix = "Install the Google Cloud CLI and run gcloud auth application-default login, or set GOOGLE_APPLICATION_CREDENTIALS."
        return [CheckResult("adc", _FAIL, "Cannot load Application Default Credentials.", fix)]

    results = [CheckResult("adc", _PASS, "Application Default Credentials loaded.")]
    project = cfg.project_id or adc_project
    if not project:
        results.append(
            CheckResult(
                "project",
                _FAIL,
                "No GCP project configured.",
                "Set BQ_PROJECT or run mcp-bigquery doctor --project YOUR_PROJECT_ID.",
            )
        )
        return results

    results.append(
        CheckResult("project", _PASS, f"{project} (location: {cfg.location or 'automatic'})")
    )
    if offline:
        results.append(
            CheckResult("bigquery-api", _INFO, "Skipped connectivity check (--offline).")
        )
        return results

    try:
        # Client creation includes a SELECT 1 dry-run. Bypass cached clients for this probe.
        get_bigquery_client(project_id=project, location=cfg.location, use_cache=False)
    except Exception as exc:
        message = str(exc).lower()
        if any(token in message for token in ("invalid_grant", "401", "unauthenticated")):
            fix = "Check your credentials or run gcloud auth application-default login."
        elif "403" in message or "permission" in message:
            fix = "Check that the BigQuery API is enabled and your account has roles/bigquery.jobUser."
        else:
            fix = "Check the project, network connectivity and BigQuery API availability."
        results.append(
            CheckResult(
                "bigquery-api",
                _FAIL,
                f"BigQuery dry-run failed: {_short_error(exc)}",
                fix,
            )
        )
    else:
        results.append(CheckResult("bigquery-api", _PASS, "SELECT 1 dry-run succeeded."))
    return results


def run_doctor(
    config: Config | None = None, *, offline: bool = False, host: str | None = None
) -> tuple[list[CheckResult], int]:
    """Check the active configuration without scanning unrelated host files."""
    try:
        cfg = config or get_config()
        cfg.validate()
    except ConfigurationError as exc:
        return [config_failure(exc)], 1

    results = [CheckResult("python", _INFO, sys.version.split()[0])]
    command = shutil.which("uvx") or shutil.which(SERVER_NAME)
    if command:
        results.append(CheckResult("command", _PASS, command))
    else:
        results.append(
            CheckResult(
                "command",
                _WARN,
                "No uvx or mcp-bigquery on PATH.",
                "Install uv or use an absolute path to the server in your host config.",
            )
        )

    if cfg.demo_mode:
        results.append(
            CheckResult("demo", _PASS, "Offline sample data. No Google credentials required.")
        )
    else:
        results.extend(_check_bigquery(cfg, offline))
        results.append(
            CheckResult(
                "config",
                _INFO,
                f"price/TiB=${cfg.safe_price_per_tib}, preview={'on' if cfg.enable_preview else 'off'}"
                + (
                    f", cost warning at ${cfg.cost_warn_usd}"
                    if cfg.cost_warn_usd is not None
                    else ""
                ),
            )
        )
    if host:
        results.append(_check_host(host, expect_demo=cfg.demo_mode))
    return results, int(any(r.status == _FAIL for r in results))


def format_text(results: list[CheckResult]) -> str:
    """Human-readable doctor report."""
    lines = ["mcp-bigquery doctor", "==================="]
    for r in results:
        lines.append(f"[{r.status}] {r.name}: {r.detail}")
        if r.fix:
            lines.append(f"       fix: {r.fix}")
    failed = sum(1 for r in results if r.status == _FAIL)
    warned = sum(1 for r in results if r.status == _WARN)
    lines.append("===================")
    if failed:
        lines.append(f"FAIL: {failed} problem(s) to fix above ({warned} warning(s)).")
    elif warned:
        lines.append(f"OK with {warned} warning(s). The server should start.")
    else:
        lines.append("All requested checks passed.")
    lines.append("Review project IDs and local paths before sharing doctor --json output.")
    return "\n".join(lines)


def format_json(results: list[CheckResult]) -> str:
    """Return the requested checks as JSON."""
    payload: dict[str, Any] = {
        "checks": [asdict(r) for r in results],
        "summary": {
            "info": sum(1 for r in results if r.status == _INFO),
            "pass": sum(1 for r in results if r.status == _PASS),
            "warn": sum(1 for r in results if r.status == _WARN),
            "fail": sum(1 for r in results if r.status == _FAIL),
        },
    }
    return json.dumps(payload, indent=2)
