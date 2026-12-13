"""``mcp-bigquery init``: write a correct MCP host configuration for the user.

Hand-editing JSON in the wrong file (or with a trailing comma) is the #1
setup failure for MCP servers. This module knows where each host keeps its
config, which top-level key it expects, and merges our entry in without
touching the user's other servers. A ``.bak`` backup is always written.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import sys
import tempfile
from collections.abc import Callable
from pathlib import Path
from typing import Any

SERVER_NAME = "mcp-bigquery"

# User-scoped GUI hosts often launch without shell PATH (~/.local/bin, Homebrew).
# Project-scoped configs (.mcp.json, .vscode/mcp.json) stay portable with bare "uvx".
GUI_HOSTS = frozenset({"claude-desktop", "cursor", "windsurf", "zed"})


def _claude_desktop_path() -> Path:
    if sys.platform == "darwin":
        return (
            Path.home()
            / "Library"
            / "Application Support"
            / "Claude"
            / "claude_desktop_config.json"
        )
    if sys.platform.startswith("win"):
        appdata = os.environ.get("APPDATA", str(Path.home()))
        return Path(appdata) / "Claude" / "claude_desktop_config.json"
    return Path.home() / ".config" / "Claude" / "claude_desktop_config.json"


def _zed_path() -> Path:
    if sys.platform == "darwin":
        return Path.home() / ".config" / "zed" / "settings.json"
    if sys.platform.startswith("win"):
        return Path(os.environ.get("APPDATA", str(Path.home()))) / "Zed" / "settings.json"
    return Path.home() / ".config" / "zed" / "settings.json"


# host -> (config path factory, top-level key) ; zed is handled specially.
HOST_CONFIG_PATHS: dict[str, Callable[[], Path]] = {
    "claude-desktop": _claude_desktop_path,
    "claude-code": lambda: Path.cwd() / ".mcp.json",
    "cursor": lambda: Path.home() / ".cursor" / "mcp.json",
    "vscode": lambda: Path.cwd() / ".vscode" / "mcp.json",
    "windsurf": lambda: Path.home() / ".codeium" / "windsurf" / "mcp_config.json",
    "zed": _zed_path,
}

HOST_CHOICES = sorted([*HOST_CONFIG_PATHS, "generic"])


def host_section(host: str) -> str:
    """Return the JSON section read by the host."""
    return {"vscode": "servers", "zed": "context_servers"}.get(host, "mcpServers")


def _strip_jsonc(text: str) -> str:
    """Strip ``//`` and ``/* */`` comments and trailing commas outside strings."""
    out: list[str] = []
    i = 0
    n = len(text)
    in_string = False
    while i < n:
        ch = text[i]
        if in_string:
            out.append(ch)
            if ch == "\\" and i + 1 < n:
                out.append(text[i + 1])
                i += 2
                continue
            if ch == '"':
                in_string = False
            i += 1
            continue
        if ch == '"':
            in_string = True
            out.append(ch)
            i += 1
        elif ch == "/" and i + 1 < n and text[i + 1] == "/":
            i += 2
            while i < n and text[i] != "\n":
                i += 1
        elif ch == "/" and i + 1 < n and text[i + 1] == "*":
            i += 2
            while i + 1 < n and not (text[i] == "*" and text[i + 1] == "/"):
                i += 1
            i = i + 2 if i + 1 < n else n
        else:
            out.append(ch)
            i += 1
    no_comments = "".join(out)
    # Remove trailing commas before closing } or ] (safe outside strings because
    # we only match commas followed solely by whitespace and } or ]).
    return re.sub(r",(\s*[}\]])", r"\1", no_comments)


def loads_jsonc(text: str) -> Any:
    """Parse JSON or JSONC (comments and trailing commas allowed)."""
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        return json.loads(_strip_jsonc(text))


def build_command(host: str | None = None) -> tuple[str, list[str]]:
    """Prefer ``uvx``, using an absolute path for user-scoped GUI hosts."""
    uvx = shutil.which("uvx")
    if uvx:
        command = uvx if host in GUI_HOSTS else "uvx"
        return command, [SERVER_NAME]
    script = shutil.which(SERVER_NAME)
    if script:
        return script, []
    return "uvx", [SERVER_NAME]  # assume uv will be installed; doctor explains


def build_entry(
    project: str | None,
    location: str | None,
    demo: bool = False,
    *,
    host: str | None = None,
) -> dict[str, Any]:
    """Build the standard ``mcpServers`` entry for this server."""
    command, args = build_command(host=host)
    if demo:
        args = [*args, "--demo"]
    env: dict[str, str] = {}
    if project:
        env["BQ_PROJECT"] = project
    if location:
        env["BQ_LOCATION"] = location
    entry: dict[str, Any] = {"command": command, "args": args}
    if env:
        entry["env"] = env
    return entry


def _reject_symlink(path: Path) -> None:
    """Refuse to read or write through a symbolic link."""
    if path.is_symlink():
        raise ValueError(f"Refusing to follow symbolic link: {path}")


def _write_private_text(path: Path, content: str) -> None:
    """Atomically write UTF-8 text with owner-only permissions (0o600 on POSIX)."""
    _reject_symlink(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
    tmp_path = Path(tmp_name)
    try:
        if os.name == "posix":
            os.fchmod(fd, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(content)
        os.replace(tmp_path, path)
    except BaseException:
        tmp_path.unlink(missing_ok=True)
        raise


def _load_json(path: Path) -> dict[str, Any]:
    _reject_symlink(path)
    if not path.exists():
        return {}
    text = path.read_text(encoding="utf-8").strip()
    if not text:
        return {}
    data = loads_jsonc(text)
    if not isinstance(data, dict):
        raise ValueError(f"{path} does not contain a JSON object; refusing to overwrite it.")
    return data


def merge_into_config(
    path: Path, host: str, entry: dict[str, Any], *, dry_run: bool = False
) -> str:
    """Merge our entry into ``path`` (with backup). Returns the snippet text."""
    top_key = host_section(host)
    if host == "zed":
        entry = {"source": "custom", "env": {}, **entry}
    snippet = {top_key: {SERVER_NAME: entry}}

    if dry_run:
        return json.dumps(snippet, indent=2)

    _reject_symlink(path)
    data = _load_json(path)
    if path.exists():
        original_text = path.read_text(encoding="utf-8")
        if original_text.strip():
            backup = path.with_suffix(path.suffix + ".bak")
            _write_private_text(backup, original_text)
    section = data.get(top_key)
    if not isinstance(section, dict):
        section = {}
    section[SERVER_NAME] = snippet[top_key][SERVER_NAME]
    data[top_key] = section
    _write_private_text(path, json.dumps(data, indent=2) + "\n")
    return json.dumps(snippet, indent=2)


def detect_adc_project() -> str | None:
    """Best-effort detection of the default ADC project without failing."""
    try:
        import google.auth

        _, project = google.auth.default()  # type: ignore[no-untyped-call]
        return str(project) if project else None
    except Exception:
        return None


def _prompt(label: str, default: str = "") -> str:
    suffix = f" [{default}]" if default else ""
    value = input(f"{label}{suffix}: ").strip()
    return value or default


def prompt_init_options(
    *,
    project: str | None = None,
    location: str | None = None,
    demo: bool = False,
) -> dict[str, Any]:
    """Interactively collect options for ``mcp-bigquery init`` on a TTY."""
    print("mcp-bigquery setup wizard", file=sys.stderr)
    print("Choose your MCP host:", file=sys.stderr)
    for idx, name in enumerate(HOST_CHOICES, start=1):
        marker = ""
        if name in HOST_CONFIG_PATHS:
            cfg_path = HOST_CONFIG_PATHS[name]()
            if cfg_path.exists() or cfg_path.parent.exists():
                marker = " (detected)"
        print(f"  {idx}. {name}{marker}", file=sys.stderr)

    host: str | None = None
    while host is None:
        raw = _prompt("Host number or name", "claude-code")
        if raw.isdigit():
            pos = int(raw) - 1
            if 0 <= pos < len(HOST_CHOICES):
                host = HOST_CHOICES[pos]
        elif raw in HOST_CHOICES:
            host = raw
        if host is None:
            print(
                f"Please enter 1-{len(HOST_CHOICES)} or one of: {', '.join(HOST_CHOICES)}",
                file=sys.stderr,
            )

    if not demo:
        adc_project = project or detect_adc_project()
        default_mode = "2" if adc_project else "1"
        print("Choose mode:", file=sys.stderr)
        print("  1. Demo mode (offline sample data, no GCP credentials needed)", file=sys.stderr)
        print("  2. Connect to BigQuery (uses your GCP credentials)", file=sys.stderr)
        mode = _prompt("Mode", default_mode)
        if mode in {"1", "demo", "d"}:
            demo = True
        else:
            if not project:
                entered = _prompt("GCP project ID (leave blank for ADC default)", adc_project or "")
                project = entered or None
            if not location:
                entered_loc = _prompt("BigQuery location, e.g. US, asia-northeast1 (optional)", "")
                location = entered_loc or None

    return {"host": host, "project": project, "location": location, "demo": demo}


def init_host(
    host: str,
    project: str | None = None,
    location: str | None = None,
    demo: bool = False,
    dry_run: bool = False,
    config_path: Path | None = None,
) -> dict[str, Any]:
    """Generate (and optionally write) the config snippet for ``host``.

    Returns a dict with ``path``, ``entry``, ``snippet`` and ``written``.
    For ``generic`` no file is touched; the snippet is printed for the
    user's host of choice.
    """
    entry = build_entry(project, location, demo=demo, host=host)
    if host == "generic":
        snippet = json.dumps({"mcpServers": {SERVER_NAME: entry}}, indent=2)
        return {"path": None, "entry": entry, "snippet": snippet, "written": False}
    path = config_path or HOST_CONFIG_PATHS[host]()
    snippet = merge_into_config(path, host, entry, dry_run=dry_run)
    return {"path": str(path), "entry": entry, "snippet": snippet, "written": not dry_run}
