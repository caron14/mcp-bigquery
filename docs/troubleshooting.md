# Troubleshooting

Start with the doctor — it automates most of this page:

```bash
uvx mcp-bigquery doctor
uvx mcp-bigquery doctor --host claude-code   # check one host
uvx mcp-bigquery doctor --demo               # skip Google checks
uvx mcp-bigquery doctor --json
```

## “The server doesn't appear in my host at all”

| Cause | Fix |
|---|---|
| Host didn't restart after config change | Restart the MCP host fully (quit + relaunch, not just close window) |
| Config JSON is invalid | `doctor --host HOST` validates that file (JSONC comments and trailing commas are supported). |
| Wrong file / wrong key | VS Code uses `"servers"`, others `"mcpServers"` — see [Hosts](hosts.md) |
| Command not found (GUI `PATH`) | Re-run `uvx mcp-bigquery init --host HOST` (writes an absolute `uvx` path for GUI hosts) |

Host logs (where the server's stderr goes):

| Host | Log location |
|---|---|
| Claude Desktop | macOS: `~/Library/Logs/Claude/mcp-server-mcp-bigquery.log` · Windows: `%APPDATA%\Claude\logs\mcp-server-mcp-bigquery.log` |
| Claude Code | `claude --debug` in a terminal |
| Cursor | Settings → MCP → server output / Output panel (`MCP` channel) |
| VS Code | Output panel → “MCP” channel |

You can also redirect logs to a file with `MCP_BQ_LOG_FILE=/path/to/log.txt`,
and raise verbosity with `LOG_LEVEL=DEBUG` or `-v`/`-vv` args.

## Error-code quick reference

Use the error message and the `hint` field when present.

| Code | Meaning | Fix |
|---|---|---|
| `AUTH_ERROR` | ADC not found/expired | `gcloud auth application-default login` |
| `PERMISSION_DENIED` | Missing BigQuery role | Grant `jobUser` + `dataViewer` ([IAM](authentication.md)) |
| `CONFIG_ERROR` | Bad env value (e.g. price) | `mcp-bigquery doctor` shows which |
| `TABLE_NOT_FOUND` / `DATASET_NOT_FOUND` | Wrong name/project | `bq_list_tables` / `bq_list_datasets`; FQN accepted as `table_id` |
| `INVALID_SQL` | SQL rejected by BigQuery | Read `location` (line/column); fix and re-validate |
| `INVALID_PARAMETER` | Missing/bad argument | Check the message — it includes an example |
| `PREVIEW_DISABLED` | Preview not opted in | Set `MCP_BQ_ENABLE_PREVIEW=true` and restart the host |
| `RATE_LIMIT_EXCEEDED` / `SERVICE_UNAVAILABLE` | Transient | Wait and retry (error is marked `retryable: true`) |

## “Permission denied … SERVICE_DISABLED”

The BigQuery API isn't enabled on the project:

```bash
gcloud services enable bigquery.googleapis.com --project=YOUR_PROJECT
```

## “Project not found / could not determine project”

Set `BQ_PROJECT` in the host config (or pass `--project`), or set a gcloud
default project. `doctor`'s *project* check says which source was used.

## Queries validate but reference the wrong project

Unqualified table names (`my_dataset.my_table`) resolve under the
*default* project. Either qualify names (`project.dataset.table`) or pass
`project_id` to the SQL tools.

## “It worked in the terminal but not in Claude Desktop”

Classic GUI-PATH symptom: macOS/Linux GUI apps often do not inherit `~/.local/bin`
or Homebrew from your shell `PATH`, so even bare `"uvx"` or `"mcp-bigquery"` can
fail with `ENOENT`. Re-run `uvx mcp-bigquery init --host claude-desktop` (which
writes the absolute path to `uvx`), or set `"command"` to the absolute path shown
by `uvx mcp-bigquery doctor`.

## Still stuck?

Open a [GitHub issue](https://github.com/caron14/mcp-bigquery/issues) with
`uvx mcp-bigquery doctor --json` output. Review local paths and project IDs before sharing.
