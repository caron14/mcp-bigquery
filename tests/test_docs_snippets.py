"""Docs-as-tests: copy-paste JSON snippets in user-facing docs must parse.

A single trailing comma in a host-setup snippet breaks the user's whole
MCP host, so these blocks are validated in CI.
"""

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FILES = [
    ROOT / "README.md",
    ROOT / "docs" / "hosts.md",
    ROOT / "docs" / "usage.md",
    ROOT / "docs" / "ja" / "quickstart.md",
    ROOT / "server.json",
    ROOT / "mcpb" / "manifest.json",
]

JSON_FENCE = re.compile(r"```json\s*\n(.*?)```", re.DOTALL)


def test_json_snippets_parse():
    checked = 0
    for path in FILES:
        text = path.read_text(encoding="utf-8")
        if path.suffix == ".json":
            json.loads(text)
            checked += 1
            continue
        for block in JSON_FENCE.findall(text):
            json.loads(block)  # raises with the offending snippet on failure
            checked += 1
    assert checked >= 10


def test_no_phantom_cli_examples():
    """Docs must not document commands that don't exist."""
    usage = (ROOT / "docs" / "usage.md").read_text(encoding="utf-8")
    assert 'mcp-bigquery validate "$file"' not in usage


def _read_pyproject_version() -> str:
    text = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    try:
        import tomllib
    except ModuleNotFoundError:  # Python 3.10
        match = re.search(r'^version\s*=\s*"([^"]+)"', text, re.MULTILINE)
        assert match is not None, "version not found in pyproject.toml"
        return match.group(1)
    return tomllib.loads(text)["project"]["version"]


def test_version_single_source_consistent():
    init_py = (ROOT / "src" / "mcp_bigquery" / "__init__.py").read_text(encoding="utf-8")
    version = _read_pyproject_version()
    assert f'__version__ = "{version}"' in init_py
    server_json = json.loads((ROOT / "server.json").read_text(encoding="utf-8"))
    assert server_json["version"] == version
    manifest = json.loads((ROOT / "mcpb" / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["version"] == version
