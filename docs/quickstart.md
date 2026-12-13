# Quick Start (5 minutes)

## Try the demo without credentials

Install [uv](https://docs.astral.sh/uv/getting-started/installation/).
In a Claude Code project directory, run the command below. For another host,
replace `claude-code` with [your host name](hosts.md).

```bash
uvx mcp-bigquery init                             # interactive wizard
uvx mcp-bigquery init --host claude-code --demo   # one-liner for Claude Code
```

This creates or replaces the server entry in `.mcp.json`. Add `--dry-run`
to inspect the change first. Restart the host and ask “Use mcp-bigquery to
list the tables in analytics.” Expect `users`, `events` and `orders`.
Responses carry `"demo": true`. Validation and cost estimates are simulated.
To connect to BigQuery, repeat `init` without `--demo` as shown below.

Running `uvx mcp-bigquery --demo` directly waits for an MCP client.
Enter questions in your host.

## Connect to BigQuery

### 1. Prerequisites

- [uv](https://docs.astral.sh/uv/getting-started/installation/) (recommended)
  or pipx / pip with Python 3.10+
- Google Cloud authentication — see [Authentication](authentication.md).
  The short version:

```bash
gcloud auth application-default login
```

### 2. Diagnose, then configure

```bash
uvx mcp-bigquery doctor --project YOUR_PROJECT_ID
uvx mcp-bigquery init --host claude-code --project YOUR_PROJECT_ID
```

`doctor` checks credentials, resolves the project and tests BigQuery access.
`init` updates the host configuration and backs up existing nonempty files.
To check the resulting JSON, run `uvx mcp-bigquery doctor --host claude-code`.

### 3. Restart the host and ask

Restart your MCP host, then try natural language:

- “What datasets are in my BigQuery project?”
- “Show me the schema of the `users` table in `analytics`.”
- Use the **`/bq-check-cost`** prompt with a SQL query to validate it and see
  the estimated cost before you run it anywhere.

!!! tip "If the host cannot find uvx"
    GUI apps may have a different `PATH` from your shell. Set `command` to
    the absolute path to `uvx` shown by `uvx mcp-bigquery doctor`.

See [installation](installation.md) for pip and pipx, or [Claude Desktop](hosts.md#claude-desktop) for the desktop bundle.

Next: [Host setup](hosts.md) · [Authentication & IAM](authentication.md) ·
[Usage guide](usage.md)
