# Migration Guide

## 0.7.x → 0.8.0

0.8.0 is a usability release. **No tool was removed or renamed**, and listing tools now default to lightweight responses.

| Change | Impact | Action |
|---|---|---|
| `bq_preview_table` is hidden from `tools/list` while disabled | Hosts that listed 9 tools now list 8 | None — enable with `MCP_BQ_ENABLE_PREVIEW=true` to restore |
| `params` values keep JSON types (int→INT64, bool→BOOL, date-like strings→DATE, arrays/objects→ARRAY/STRUCT) | Previously everything was STRING; queries relying on string coercion of numbers may now type-check differently | Usually an improvement; force STRING with `{"type":"STRING","value":…}` if needed |
| `bq_list_datasets`/`bq_list_tables` default to lightweight mode | Responses omit per-item metadata unless `detail=true` | Pass `detail: true` for the old full payload |
| Errors now include `hint`, `retryable`, `docs_url` | Additive | None |
| Cost checks use one dry-run | Existing response keys are unchanged | Call `bq_dry_run_sql` alone for validation and cost |
| Working directory `.env` files can set project, location and cost settings | Host environment variables take precedence | Set credentials, logging, demo mode and preview in the host environment or `~/.config/mcp-bigquery/.env` |
| `GOOGLE_CLOUD_PROJECT` accepted as alias of `BQ_PROJECT` | Additive | None |
| Qualified names are checked against separately supplied IDs | Conflicting IDs return `INVALID_PARAMETER` before any BigQuery request | Supply just `table_id: "project.dataset.table"` |
| The minimum MCP Python SDK is 1.7.0 | Older versions lack tool annotations | Update any older SDK pins when upgrading |

Recommended new setup (replaces hand-edited configs):

```bash
uvx mcp-bigquery doctor
uvx mcp-bigquery init --host <your-host> --project YOUR_PROJECT_ID
```
