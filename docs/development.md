# Development guide

Use Python 3.10 or later. Unit tests and the bundled demo run without Google
Cloud credentials. For a guide to the code, see the [module map](module_map.md).

## Local setup

```bash
python -m pip install -e ".[dev]"
python -m pip install isort==5.13.2 black==24.8.0
pre-commit install
python -m mcp_bigquery --demo doctor --offline
```

## Verification

```bash
isort --check-only --diff .
black --check --diff .
pytest tests/
ruff check src/ tests/
mypy src/
```

CI checks isort, Black and pytest. Run Ruff and mypy locally when changing
typed code. The pre-commit hooks check imports and formatting.

- `tests/test_core.py` covers the analyzer, schema tools and preview limits.
- `tests/test_v08.py` covers configuration, CLI behavior, prompts and tool responses.
- `tests/test_bundle.py` starts the unpacked MCPB over stdio and calls a tool.
- `tests/test_docs_snippets.py` checks JSON examples and package versions.

Patch `get_bigquery_client` in the module that calls it. Creating a real
client includes a connectivity dry-run. When changing environment variables,
reset the cached configuration before and after each test.

## Adding a tool

Register its schema, annotations and handler in `server.py`. Add input
validation, structured error handling and tests for discovery and invocation.
Update the tool count for both default and demo modes. Every query path must
set `dry_run=True` and `use_query_cache=False`. Keep real row preview opt-in
and limited to ten rows. Reserve server stdout for MCP messages.

## Logging and debugging

[Logging controls](installation.md#logging-controls) describe stderr and file
logging. Use `--demo` for local protocol checks. To test real BigQuery access,
follow the [authentication guide](authentication.md).

## Build the documentation

```bash
python -m pip install -r requirements-docs.txt
mkdocs build --strict
```

## Build and release

```bash
python -m build
python -m twine check dist/*.whl dist/*.tar.gz
python scripts/build_mcpb.py
```

Build from a clean checkout. Python distributions go in `dist/` and the
desktop bundle goes in `build/mcp-bigquery.mcpb`. Follow the
[release checklist](https://github.com/caron14/mcp-bigquery/blob/main/CONTRIBUTING.md#creating-a-release)
to publish through the tag workflow.
