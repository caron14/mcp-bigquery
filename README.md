# mcp-bigquery

<!-- mcp-name: io.github.caron14/mcp-bigquery -->

<div align="center">

<img src="docs/assets/images/logo.png" alt="MCP BigQuery Logo" width="160">

**Safe BigQuery exploration for AI assistants — validate SQL and see the cost *before* anything runs.**

[![MIT License](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![PyPI Version](https://img.shields.io/pypi/v/mcp-bigquery.svg)](https://pypi.org/project/mcp-bigquery/)
[![Python Support](https://img.shields.io/pypi/pyversions/mcp-bigquery.svg)](https://pypi.org/project/mcp-bigquery/)
[![Downloads](https://img.shields.io/pypi/dd/mcp-bigquery)](https://pypi.org/project/mcp-bigquery/)

[Documentation](https://caron14.github.io/mcp-bigquery/) ·
[5-minute Quick Start](https://caron14.github.io/mcp-bigquery/quickstart/) ·
[日本語ガイド](https://caron14.github.io/mcp-bigquery/ja/quickstart/)

</div>

> **🔒 Dry-run only, by design.** Every query operation is a BigQuery *dry-run*:
> your AI assistant can validate SQL and estimate cost, but it can **never**
> execute a query, mutate data, or incur a scanning charge.

![Demo](docs/assets/demo.svg)

---

## ⚡ Try the demo without GCP credentials

Install [uv](https://docs.astral.sh/uv/getting-started/installation/), then run the interactive setup wizard (or the one-liner below for Claude Code):

```bash
uvx mcp-bigquery init                             # interactive wizard (picks host & mode)
uvx mcp-bigquery init --host claude-code --demo   # one-liner for Claude Code (.mcp.json)
```

For a different host, replace `claude-code` with [your host name](https://caron14.github.io/mcp-bigquery/hosts/).
Add `--dry-run` to inspect the entry first. Restart your host and ask
**“Use mcp-bigquery to list the tables in analytics.”** Expect `users`,
`events` and `orders`. SQL validation and prices in demo mode are simulated.
When you are ready for real BigQuery, re-run `init` without `--demo` as shown below.

Using **Claude Desktop**? You can also double-click the `.mcpb` bundle from
[GitHub Releases](https://github.com/caron14/mcp-bigquery/releases) and toggle Demo Mode in its settings.

Running `uvx mcp-bigquery --demo` directly starts a stdio server that waits
for an MCP client. Type questions in your host.

## 🚀 Quick start (5 minutes)

**Prerequisites:** [uv](https://docs.astral.sh/uv/getting-started/installation/)
(or pipx) and Google Cloud authentication
(`gcloud auth application-default login` — see the
[authentication guide](https://caron14.github.io/mcp-bigquery/authentication/)).

```bash
# 1. Check your environment (tells you exactly what to fix if anything is missing)
uvx mcp-bigquery doctor --project YOUR_PROJECT_ID

# 2. Let the wizard write your MCP host config (interactive or with --host)
uvx mcp-bigquery init --host claude-code --project YOUR_PROJECT_ID

# 3. Restart your MCP host, then ask:
#    "What datasets are in my BigQuery project?"
#    or use the /bq-check-cost prompt with your SQL.
```

Prefer manual setup? The one-liner config for every host is in the
[host setup guide](https://caron14.github.io/mcp-bigquery/hosts/). Claude Desktop
users can also install the one-click `.mcpb` bundle from
[GitHub Releases](https://github.com/caron14/mcp-bigquery/releases).

### Manual configuration (any MCP host)

```json
{
  "mcpServers": {
    "mcp-bigquery": {
      "command": "uvx",
      "args": ["mcp-bigquery"],
      "env": { "BQ_PROJECT": "your-gcp-project-id" }
    }
  }
}
```

> If your GUI host cannot find `uvx`, set `command` to the absolute path
> shown by `uvx mcp-bigquery doctor`. VS Code uses a `"servers"` key.

You can also install with `pipx install mcp-bigquery` or `pip install mcp-bigquery`.

---

## 🧰 Tools

| Tool | What it does |
|---|---|
| `bq_validate_sql` | Authoritative BigQuery validation via dry-run (syntax + table/column existence) |
| `bq_dry_run_sql` | Validation and cost in one call, plus referenced tables and output schema |
| `bq_extract_dependencies` | Offline static analysis: tables/columns a query reads (no credentials needed) |
| `bq_validate_query_syntax` | Offline heuristic syntax check with warnings |
| `bq_list_datasets` | List datasets in a project |
| `bq_list_tables` | List tables in a dataset (fast lightweight mode by default) |
| `bq_describe_table` | Column schema, partitioning, clustering for one table |
| `bq_get_table_info` | Full metadata: statistics, encryption, view definitions, time travel |
| `bq_preview_table` | Preview up to 10 rows for free — **opt-in only** (`MCP_BQ_ENABLE_PREVIEW=true`), hidden while disabled |

All tools declare `readOnlyHint` annotations, so hosts can auto-approve these
safe calls. Fully-qualified names work everywhere, e.g.
`bq_describe_table(table_id="my-project.analytics.users")`.
If you also pass a project or dataset ID it must match the qualified name.

### Guided prompts

Hosts that support MCP Prompts get slash commands: `/bq-check-cost`,
`/bq-explain-table`, `/bq-find-table`, `/bq-review-query`. See the
[prompt cookbook](https://caron14.github.io/mcp-bigquery/prompts/)
(English/Japanese) for ready-to-ask examples.

## ⚙️ Configuration

| Variable | Purpose | Default |
|----------|---------|---------|
| `BQ_PROJECT` (alias: `GOOGLE_CLOUD_PROJECT`) | GCP project ID | ADC default |
| `BQ_LOCATION` | BigQuery location (`US`, `asia-northeast1`, …) | dataset default |
| `SAFE_PRICE_PER_TIB` | $/TiB for cost estimates | `5.0` |
| `MCP_BQ_COST_WARN_USD` | Warn when an estimate exceeds this | off |
| `MCP_BQ_ENABLE_PREVIEW` | Enable `bq_preview_table` (`true`) | `false` |
| `MCP_BQ_DEMO` | Offline demo mode (`true`) | `false` |
| `LOG_LEVEL` | `DEBUG/INFO/WARNING/ERROR/CRITICAL` | `WARNING` |

Host environment variables take precedence over files. The working directory's
`.env` can override only project, location and cost settings in
`~/.config/mcp-bigquery/.env`. Use the host environment or that personal file
for preview, credentials, logging and demo mode.
See [`.env.example`](.env.example).

CLI flags: `--project`, `--location`, `--demo`, `--version`, `-v/-q`,
`--log-level`, `--json-logs`. Subcommands: `doctor`, `init`.

## 🛠 Troubleshooting

Run `uvx mcp-bigquery doctor` to check credentials, project selection and
BigQuery connectivity. Add `--host claude-code` to inspect a specific host
configuration or `--demo` to skip Google checks. Review project IDs and file
paths before sharing `--json` output.

More: [Troubleshooting guide](https://caron14.github.io/mcp-bigquery/troubleshooting/)

## 🔒 Security model

- **Dry-run only.** Query tools use `dry_run=True, use_query_cache=False`;
  there is no execution path.
- **Preview is opt-in** and capped at 10 rows; row contents are sent to your
  model provider, so treat it accordingly.
- **Minimum IAM:** `roles/bigquery.jobUser` + `roles/bigquery.dataViewer`
  (per-tool breakdown in the [auth guide](https://caron14.github.io/mcp-bigquery/authentication/)).

## 💻 Development

```bash
git clone https://github.com/caron14/mcp-bigquery.git
cd mcp-bigquery
pip install -e ".[dev]"   # or: uv sync --extra dev
pytest tests/             # no GCP credentials needed (all mocked)
```

See [CONTRIBUTING.md](CONTRIBUTING.md). Release history: [CHANGELOG.md](CHANGELOG.md).

## 📄 License

MIT — see [LICENSE](LICENSE).
