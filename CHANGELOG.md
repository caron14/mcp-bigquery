# Changelog

All notable changes to mcp-bigquery are documented here.
Format follows [Keep a Changelog](https://keepachangelog.com/); this project
follows [Semantic Versioning](https://semver.org/) (pre-1.0: minor releases
may contain additive/breaking-with-notice changes — see `docs/migration.md`).

## [0.8.0] — 2026-12-13

The usability release: no new BigQuery capabilities — everything is about
making installation and daily use dramatically easier. No tools were
removed or renamed; see `docs/migration.md` for the few behaviour notes.

### Added

- **One-command onboarding**: `uvx mcp-bigquery` is now the primary install
  path, with support for pipx, a
  Claude Desktop `.mcpb` bundle (`mcpb/manifest.json`, `scripts/build_mcpb.py`),
  and an MCP Registry entry (`server.json`).
- **`mcp-bigquery doctor`** checks ADC, the resolved project and BigQuery connectivity.
  `--demo` skips Google checks. `--host` checks a single host setup.
- **`mcp-bigquery init --host …`** — writes/merges the correct config for
  Claude Desktop, Claude Code, Cursor, VS Code, Windsurf, Zed, or generic
  hosts (with `.bak` backup; `--dry-run` prints only).
- **`--demo` / `MCP_BQ_DEMO=true` mode** — offline sample-data client so
  every tool can be tried without GCP credentials (`demo.py`); responses
  are marked `"demo": true`.
- Quiet startup under MCP hosts. Use `-v` to see startup details on stderr.
- **MCP Prompts**: `/bq-check-cost`, `/bq-explain-table`, `/bq-find-table`,
  `/bq-review-query` (`prompts.py`).
- **Server `instructions`** telling LLM clients the safe workflow
  with a single dry-run for validation and cost.
- **Tool `annotations`** (`readOnlyHint`, `destructiveHint=False`,
  `idempotentHint`, `openWorldHint`) on all tools for host auto-approval.
- **Error remediation metadata**: `hint`, `retryable`, `docs_url` on all
  errors; table/dataset-not-found errors suggest the exact next tool call.
- **Typed query parameters**: JSON types are preserved (INT64/FLOAT64/BOOL/
  DATE/TIMESTAMP/ARRAY/STRUCT) with an explicit `{"type": …, "value": …}`
  override form.
- **Fully-qualified names** accepted as `table_id`/`dataset_id`
  (e.g. `project.dataset.table`); `project_id`/`location` arguments added
  to the SQL tools; `detail` (lightweight/full) modes for list tools with
  `truncated` reporting; `row_limit_reached` on preview.
- Human-readable summaries alongside the existing SQL result fields.
- **Cost warning**: `MCP_BQ_COST_WARN_USD` adds a `warning` to estimates
  above the threshold. `MCP_BQ_LOG_FILE` enables a log file.
- **Docs**: Quick Start, Host Setup, Authentication & IAM, Troubleshooting,
  Prompt Cookbook (EN/JA), Migration guide, Japanese
  quickstart (`docs/ja`), demo SVG, GitHub
  issue/PR templates.

### Changed

- Tool descriptions rewritten with when-to-use / when-not guidance and
  examples — including clarifying `bq_validate_sql` (authoritative dry-run)
  vs `bq_validate_query_syntax` (offline heuristic), and
  `bq_describe_table` vs `bq_get_table_info`; `bq_list_tables`/`bq_list_datasets`
  are lightweight by default (no N+1 `get_table`/`get_dataset` unless
  `detail=true`), fixing timeouts on large projects.
- `bq_preview_table` is now **hidden from `list_tools` while disabled**
  (previously listed, then errored at call time).
- Working directory `.env` files set only project, location and cost settings.
  Use the host environment or `~/.config/mcp-bigquery/.env` for preview,
  credentials, logging and demo mode. Real environment variables win.
  `GOOGLE_CLOUD_PROJECT` aliases `BQ_PROJECT`. `Config` validates `SAFE_PRICE_PER_TIB`.
- The minimum MCP Python SDK version is 1.7.0. Qualified names that contradict
  separate project or dataset IDs now return `INVALID_PARAMETER`.
- SQL tools now use the shared exception mapping (consistent error
  envelopes) and run dry-runs in a worker thread. Tool handlers return structured errors. The MCP SDK can reject invalid arguments before dispatch.
- Docs corrected where they contradicted the code (nonexistent
  `mcp-bigquery validate` CLI example, Claude Code configuration,
  pre-commit/coverage claims, parameter-type examples).

### Fixed

- List tools no longer issue one metadata call per item by default (major
  timeout source on big projects).
- Array/STRUCT query parameters previously stringified (`"['a', 'b']"`);
  they are now real ARRAY/STRUCT parameters.

## [0.7.1] — 2026-08-17

Refined mcp dependency constraints and streamlined wiki documentation.

## [0.7.0] — 2026-06-21

Added cost-free table preview tool (`bq_preview_table`) and security opt-in configuration.

## [0.6.0] — 2026-06-21

Thread-safe caching, recursive AST queries, backoff retries, and Google API exception mapping.

## [0.5.0] — 2026-01-02

Consolidated formatters, client cache, and unified logging controls.

## [0.4.2] — 2025-12-08

Modular schema explorer and unified client/logging controls.

## [0.4.1] — 2025-01-22

Error handling and debug logging improvements.

## [0.4.0] — 2025-01-22

Added schema discovery tools.

## [0.3.0] — 2025-01-17

Integrated SQL static analysis engine.

## [0.2.0] — 2025-01-16

Initial release supporting basic validation and dry-run queries.
