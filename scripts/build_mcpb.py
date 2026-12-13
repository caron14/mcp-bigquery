"""Build the Claude Desktop ``.mcpb`` bundle (uv server type, manifest 0.4).

Usage:  python scripts/build_mcpb.py
Output: build/mcp-bigquery.mcpb  (zip: manifest.json + pyproject.toml + src/)

The bundle uses the ``uv`` server type: Claude Desktop installs the declared
PyPI dependencies with uv and runs ``src/launch.py``, so no
Python installation is required from the user.
"""

from __future__ import annotations

import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "build" / "mcp-bigquery.mcpb"


def main() -> None:
    OUT.parent.mkdir(parents=True, exist_ok=True)
    files = [ROOT / "pyproject.toml", ROOT / "README.md", ROOT / "LICENSE"]
    files += sorted((ROOT / "src").rglob("*.py"))
    with zipfile.ZipFile(OUT, "w", zipfile.ZIP_DEFLATED) as bundle:
        bundle.write(ROOT / "mcpb" / "manifest.json", "manifest.json")
        bundle.write(ROOT / "mcpb" / "launch.py", "src/launch.py")
        for path in files:
            bundle.write(path, path.relative_to(ROOT))
    print(f"Wrote {OUT} ({OUT.stat().st_size:,} bytes)")


if __name__ == "__main__":
    main()
