"""Configuration management for MCP BigQuery server.

Configuration sources, in decreasing precedence:
1. Explicit constructor arguments / real environment variables
2. Working directory ``.env`` (project, location and cost settings only)
3. User settings in ``~/.config/mcp-bigquery/.env``
4. Built-in defaults

``GOOGLE_CLOUD_PROJECT`` is accepted as an alias of ``BQ_PROJECT`` following
the wider GCP convention.
"""

from __future__ import annotations

import os
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from .exceptions import ConfigurationError

_TRUE_VALUES = {"true", "1", "yes", "on"}
_WORKSPACE_KEYS = {
    "BQ_PROJECT",
    "GOOGLE_CLOUD_PROJECT",
    "BQ_LOCATION",
    "SAFE_PRICE_PER_TIB",
    "MCP_BQ_COST_WARN_USD",
}


def parse_env_file(path: Path) -> dict[str, str]:
    """Parse a simple ``KEY=VALUE`` dotenv file (stdlib only).

    Supports ``#`` comments, ``export`` prefixes and single/double quotes.
    Malformed lines are ignored rather than raising, so a stray line in a
    user's file never takes the whole server down.
    """
    values: dict[str, str] = {}
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeDecodeError):
        return values
    for raw in lines:
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[len("export ") :].lstrip()
        if "=" not in line:
            continue
        key, _, value = line.partition("=")
        key = key.strip()
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in {"'", '"'}:
            value = value[1:-1]
        if key:
            values[key] = value
    return values


def _merge_settings(merged: dict[str, str], source: dict[str, str]) -> None:
    """Apply project aliases within each source before combining sources."""
    if "BQ_PROJECT" in source or "GOOGLE_CLOUD_PROJECT" in source:
        merged.pop("BQ_PROJECT", None)
        merged.pop("GOOGLE_CLOUD_PROJECT", None)
    merged.update(source)


def load_dotenv_files() -> dict[str, str]:
    """Only the user's own config can opt into preview, credentials or logging."""
    config_dir = Path.home() / ".config" / "mcp-bigquery"
    merged = parse_env_file(config_dir / ".env")
    for key in ("GOOGLE_APPLICATION_CREDENTIALS", "MCP_BQ_LOG_FILE"):
        if merged.get(key):
            merged[key] = str(config_dir / Path(merged[key]).expanduser())
    workspace = parse_env_file(Path.cwd() / ".env")
    _merge_settings(merged, {k: v for k, v in workspace.items() if k in _WORKSPACE_KEYS})
    return merged


def _parse_bool(raw: str | None, default: bool = False) -> bool:
    if raw is None:
        return default
    return raw.strip().lower() in _TRUE_VALUES


@dataclass
class Config:
    """Configuration for MCP BigQuery server."""

    project_id: str | None = field(default=None)
    location: str | None = field(default=None)
    log_level: str = field(default="WARNING")
    enable_preview: bool = field(default=False)
    safe_price_per_tib: float = field(default=5.0)
    cost_warn_usd: float | None = field(default=None)
    demo_mode: bool = field(default=False)
    log_file: str | None = field(default=None)

    @classmethod
    def from_env(cls, environ: dict[str, str] | None = None) -> Config:
        """Create configuration from environment variables (+ ``.env`` files).

        ``environ`` is injectable for tests; when ``None`` the real process
        environment is merged over any ``.env`` values.
        """
        if environ is None:
            merged = load_dotenv_files()
            # Propagate GOOGLE_APPLICATION_CREDENTIALS from .env into os.environ
            # (without overriding an explicit process env var) so google.auth and
            # doctor see the same credentials path documented in .env.example.
            dotenv_creds = merged.get("GOOGLE_APPLICATION_CREDENTIALS")
            if dotenv_creds:
                os.environ.setdefault("GOOGLE_APPLICATION_CREDENTIALS", dotenv_creds)
            _merge_settings(merged, dict(os.environ))
            environ = merged

        def get(*names: str) -> str | None:
            for name in names:
                value = environ.get(name)
                if value:
                    return value
            return None

        raw_price = get("SAFE_PRICE_PER_TIB")
        try:
            price = float(raw_price) if raw_price is not None else 5.0
        except ValueError as exc:
            raise ConfigurationError(
                "SAFE_PRICE_PER_TIB must be a number, for example 5.0."
            ) from exc

        raw_warn = get("MCP_BQ_COST_WARN_USD")
        warn: float | None = None
        if raw_warn is not None:
            try:
                warn = float(raw_warn)
            except ValueError as exc:
                raise ConfigurationError(
                    f"MCP_BQ_COST_WARN_USD must be a number, got {raw_warn!r}."
                ) from exc

        return cls(
            project_id=get("BQ_PROJECT", "GOOGLE_CLOUD_PROJECT"),
            location=get("BQ_LOCATION"),
            log_level=(get("LOG_LEVEL") or "WARNING").upper(),
            enable_preview=(get("MCP_BQ_ENABLE_PREVIEW") or "").lower() == "true",
            safe_price_per_tib=price,
            cost_warn_usd=warn,
            demo_mode=_parse_bool(get("MCP_BQ_DEMO"), default=False),
            log_file=get("MCP_BQ_LOG_FILE"),
        )

    def validate(self) -> None:
        """Validate configuration values (human-readable messages)."""
        if self.log_level not in ["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"]:
            raise ConfigurationError(
                f"Invalid LOG_LEVEL: {self.log_level!r}. "
                "Use one of DEBUG, INFO, WARNING, ERROR, CRITICAL."
            )
        if self.safe_price_per_tib < 0:
            raise ConfigurationError("SAFE_PRICE_PER_TIB must not be negative.")

    def to_dict(self) -> dict[str, Any]:
        """Convert configuration to dictionary (secrets are never stored here)."""
        return asdict(self)


# Global configuration instance
_config: Config | None = None


def get_config() -> Config:
    """Get the global configuration instance (cached; call reset to reload)."""
    global _config
    if _config is None:
        config = Config.from_env()
        config.validate()
        _config = config
    return _config


def set_config(config: Config) -> None:
    """Set the global configuration instance."""
    global _config
    config.validate()
    _config = config


def reset_config() -> None:
    """Reset the global configuration instance."""
    global _config
    _config = None
