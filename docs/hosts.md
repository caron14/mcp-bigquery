# Host Setup

Every host wants the same three things — *command*, *args*, and
*optional env vars* — but they differ in **where** the config lives and
**which key** wraps the entry. `mcp-bigquery init` (interactive) or
`mcp-bigquery init --host <name>` writes the right file for you (including an
absolute `uvx` path for GUI hosts so macOS/Linux GUI `PATH` issues are avoided);
the snippets below show the shape it generates.

Common entry (`BQ_PROJECT` optional if ADC has a default project):

```json
{
  "command": "uvx",
  "args": ["mcp-bigquery"],
  "env": { "BQ_PROJECT": "your-project-id" }
}
```

## Claude Desktop

Config: macOS `~/Library/Application Support/Claude/claude_desktop_config.json` ·
Windows `%APPDATA%\Claude\claude_desktop_config.json` · Linux `~/.config/Claude/claude_desktop_config.json`

```json
{
  "mcpServers": {
    "mcp-bigquery": {
      "command": "uvx",
      "args": ["mcp-bigquery"],
      "env": { "BQ_PROJECT": "your-project-id" }
    }
  }
}
```

Or install the one-click `.mcpb` extension from
[GitHub Releases](https://github.com/caron14/mcp-bigquery/releases)
(double-click to install; it prompts for your project ID).

## Claude Code

CLI (user scope):

```bash
claude mcp add mcp-bigquery --env BQ_PROJECT=your-project-id -- uvx mcp-bigquery
```

Or project scope — `.mcp.json` in your repository root (shareable with your team):

```json
{
  "mcpServers": {
    "mcp-bigquery": {
      "command": "uvx",
      "args": ["mcp-bigquery"],
      "env": { "BQ_PROJECT": "your-project-id" }
    }
  }
}
```

## Cursor

Config: global `~/.cursor/mcp.json` or per-project `.cursor/mcp.json`.

```json
{
  "mcpServers": {
    "mcp-bigquery": {
      "command": "uvx",
      "args": ["mcp-bigquery"],
      "env": { "BQ_PROJECT": "your-project-id" }
    }
  }
}
```

## VS Code

Config: `.vscode/mcp.json`. **Note the different top-level key: `servers`.**

```json
{
  "servers": {
    "mcp-bigquery": {
      "command": "uvx",
      "args": ["mcp-bigquery"],
      "env": { "BQ_PROJECT": "your-project-id" }
    }
  }
}
```

## Windsurf

Config: `~/.codeium/windsurf/mcp_config.json`.

```json
{
  "mcpServers": {
    "mcp-bigquery": {
      "command": "uvx",
      "args": ["mcp-bigquery"],
      "env": { "BQ_PROJECT": "your-project-id" }
    }
  }
}
```

## Zed

In `settings.json` under `context_servers` (custom source):

```json
{
  "context_servers": {
    "mcp-bigquery": {
      "source": "custom",
      "command": "uvx",
      "args": ["mcp-bigquery"],
      "env": { "BQ_PROJECT": "your-project-id" }
    }
  }
}
```

## Any other MCP host

Use the common entry above (`command: "uvx"`, `args: ["mcp-bigquery"]`).
For the MCP Inspector, run `npx @modelcontextprotocol/inspector uvx mcp-bigquery`.

## Verify it works

1. Restart the host (MCP servers are started at launch).
2. Ask: “What datasets are in my BigQuery project?”
3. Check your chosen host with `uvx mcp-bigquery doctor --host claude-code`,
   replacing `claude-code` with your host name. Run from the project root for
   Claude Code or VS Code. See [troubleshooting](troubleshooting.md).
