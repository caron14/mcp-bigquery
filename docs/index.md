# MCP BigQuery

Use your AI assistant to explore BigQuery schemas, check SQL and estimate
costs. SQL goes through BigQuery dry-runs only. The server cannot execute
queries or change your data.

[Get started with sample data](quickstart.md){ .md-button .md-button--primary }
[Connect your host](hosts.md){ .md-button }

## What would you like to do?

| Ask your assistant | How it works |
|---|---|
| “What tables are in analytics?” | [Browse datasets and tables](usage.md#schema-discovery) with lightweight listings. |
| “Which columns does this query use?” | [Analyze SQL locally](usage.md#sql-analysis) without credentials. |
| “Is this SQL valid and how much will it cost?” | [Check both in one dry-run](usage.md#dry-run-analysis). |
| “Show me three sample rows.” | [Preview](usage.md#preview-table-data) is disabled by default. Enabling it shares real row values with your host. |

For more examples, see the [prompt cookbook](prompts.md).
Demo mode uses sample data and simulated estimates.

## Setup and support

- [Authentication and permissions](authentication.md)
- [Installation and configuration](installation.md)
- [Troubleshooting](troubleshooting.md)
- [Upgrading from 0.7](migration.md)
- [Release history](https://github.com/caron14/mcp-bigquery/blob/main/CHANGELOG.md)
- [日本語クイックスタート](ja/quickstart.md)
