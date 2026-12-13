# Installation & Setup

Start with the [quick start](quickstart.md) for demo setup or
[authentication](authentication.md) for real BigQuery access.
Install [uv](https://docs.astral.sh/uv/getting-started/installation/) for `uvx`,
or use pipx or pip with Python 3.10 or later.

## Install methods

```bash
# Verify the uvx entry point
uvx mcp-bigquery --version

# pipx
pipx install mcp-bigquery

# pip
pip install mcp-bigquery
```

From source (development): `pip install -e ".[dev]"`.

## Logging controls

Logs go to **stderr** (stdout is reserved for the MCP protocol):

```bash
mcp-bigquery -v                 # INFO
mcp-bigquery -vv                # DEBUG
mcp-bigquery -q                 # ERROR, hides the terminal hint
mcp-bigquery --log-level=INFO   # explicit override
mcp-bigquery --json-logs        # structured JSON logs
MCP_BQ_LOG_FILE=/path/to/log.txt mcp-bigquery   # also write logs to a file
```

Host launches are quiet by default. A terminal launch prints a short hint
while waiting for an MCP client. Use `-v` to see startup details.

## Configuration reference

| Variable | Default | Notes |
|---|---|---|
| `BQ_PROJECT` / `GOOGLE_CLOUD_PROJECT` | ADC default | Precedence: env > `.env` > default |
| `BQ_LOCATION` | dataset default | e.g. `asia-northeast1` |
| `SAFE_PRICE_PER_TIB` | `5.0` | Cost-estimate unit price |
| `MCP_BQ_COST_WARN_USD` | unset | Warn above this estimate |
| `MCP_BQ_ENABLE_PREVIEW` | `false` | Opt-in for `bq_preview_table` |
| `MCP_BQ_DEMO` | `false` | Offline sample data |
| `MCP_BQ_LOG_FILE` | unset | Log file path |
| `LOG_LEVEL` | `WARNING` | Combine with `-v/-q` flags |

The working directory's `.env` can set only the project, location, price and
cost warning threshold. These override the same settings in
`~/.config/mcp-bigquery/.env`. Process environment variables take priority over both.

Set preview, credentials, demo mode and logging in your MCP host environment
or in `~/.config/mcp-bigquery/.env`. Relative paths in that file resolve from
its directory. For a complete template see `.env.example`.

## Next steps

- [Host setup for Claude Desktop / Code, Cursor, VS Code, and more](hosts.md)
- [Authentication paths and least-privilege IAM](authentication.md)
- [Troubleshooting](troubleshooting.md)
