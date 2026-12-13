"""Exercise the actual MCPB launcher and the stdio protocol without GCP."""

import json
import sys
import zipfile
from pathlib import Path

import pytest
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.asyncio
async def test_bundle_stdio(tmp_path, monkeypatch):
    # Run the builder in a temporary output directory, without editing the checkout.
    monkeypatch.syspath_prepend(str(ROOT))
    from scripts import build_mcpb

    archive = tmp_path / "test.mcpb"
    monkeypatch.setattr(build_mcpb, "OUT", archive)
    build_mcpb.main()
    with zipfile.ZipFile(archive) as bundle:
        bundle.extractall(tmp_path)
    manifest = json.loads((tmp_path / "manifest.json").read_text(encoding="utf-8"))
    server = manifest["server"]
    launcher = tmp_path / server["entry_point"]
    config = server["mcp_config"]
    assert config["command"] == "uv"
    assert config["args"] == [
        "run",
        "--project",
        "${__dirname}",
        "${__dirname}/" + server["entry_point"],
    ]
    assert config["env"]["MCP_BQ_DEMO"] == "${user_config.demo_mode}"
    assert manifest["user_config"]["demo_mode"]["type"] == "boolean"
    assert manifest["user_config"]["demo_mode"]["default"] is False
    monkeypatch.chdir(tmp_path)
    params = StdioServerParameters(
        command=sys.executable, args=[str(launcher), "--demo"], env={"HOME": str(tmp_path)}
    )
    async with stdio_client(params) as (read, write), ClientSession(read, write) as session:
        info = await session.initialize()
        assert info.serverInfo.version == manifest["version"]
        tools = await session.list_tools()
        assert "bq_preview_table" in {tool.name for tool in tools.tools}
        result = await session.call_tool("bq_list_tables", {"dataset_id": "analytics"})
        payload = json.loads(result.content[0].text)
        assert payload["demo"] is True
        assert {table["table_id"] for table in payload["tables"]} == {"events", "orders", "users"}
