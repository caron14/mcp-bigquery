# Module map

The source lives in `src/mcp_bigquery/`. Start with the module for the behavior you want to change.

| Area | Files | Responsibility |
|---|---|---|
| CLI | `__main__.py`, `doctor.py`, `wizard.py` | Start the server, diagnose the active setup or configure a host. |
| Settings | `config.py`, `logging_config.py` | Load configuration and route logs to stderr or a file. |
| MCP | `server.py`, `prompts.py` | Register tools and prompts, dispatch requests, build parameters and return SQL results. |
| Local analysis | `sql_analyzer.py` | Extract dependencies and flag common SQL issues with sqlparse. |
| BigQuery | `clients/factory.py`, `cache.py` | Resolve project and location, create and check clients, cache by target. |
| Demo | `demo.py` | Provide an in-memory client with sample metadata, rows and simulated estimates. |
| Schema | `schema_explorer/` | List datasets and tables, describe columns, collect metadata and gate row preview. |
| Inputs and errors | `validators.py`, `exceptions.py`, `utils.py` | Resolve qualified names, validate requests and map exceptions to tool errors. |

See the [development guide](development.md) for test commands and release checks.
