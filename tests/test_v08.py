"""Tests for the v0.8.0 usability release: config, doctor/init, demo,
typed parameters, prompts, FQN references, error hints, and light listings.
"""

import json
import os
from unittest.mock import patch

import pytest

from mcp_bigquery.config import Config, parse_env_file, reset_config, set_config
from mcp_bigquery.doctor import run_doctor
from mcp_bigquery.exceptions import AuthenticationError
from mcp_bigquery.server import (
    build_query_parameters,
    handle_call_tool,
    handle_get_prompt,
    handle_list_prompts,
    handle_list_tools,
)
from mcp_bigquery.wizard import init_host


@pytest.fixture(autouse=True)
def _reset_config():
    yield
    reset_config()


class TestConfigV08:
    def test_env_file_parsing(self, tmp_path):
        env_file = tmp_path / ".env"
        env_file.write_text(
            '# comment\nBQ_PROJECT=my-proj\nexport BQ_LOCATION="EU"\nLOG_LEVEL=DEBUG\nBADLINE\n',
            encoding="utf-8",
        )
        values = parse_env_file(env_file)
        assert values["BQ_PROJECT"] == "my-proj"
        assert values["BQ_LOCATION"] == "EU"
        assert "BADLINE" not in values

    def test_google_cloud_project_alias_and_price(self):
        config = Config.from_env(
            {"GOOGLE_CLOUD_PROJECT": "alias-proj", "SAFE_PRICE_PER_TIB": "6.5"}
        )
        assert config.project_id == "alias-proj"
        assert config.safe_price_per_tib == 6.5

    def test_preview_requires_explicit_true(self):
        for raw in ("true", "TRUE"):
            config = Config.from_env({"MCP_BQ_ENABLE_PREVIEW": raw})
            assert config.enable_preview is True
        for raw in ("1", "yes", "on", "maybe"):
            assert Config.from_env({"MCP_BQ_ENABLE_PREVIEW": raw}).enable_preview is False

    def test_invalid_price_is_configuration_error(self):
        from mcp_bigquery.exceptions import ConfigurationError

        with pytest.raises(ConfigurationError):
            Config.from_env({"SAFE_PRICE_PER_TIB": "expensive"})


class TestDoctor:
    def test_demo_doctor_passes_offline(self):
        with (
            patch("mcp_bigquery.doctor.google.auth.default") as auth,
            patch("mcp_bigquery.doctor.get_bigquery_client") as client,
            patch("mcp_bigquery.doctor.shutil.which", return_value="/bin/uvx"),
        ):
            results, code = run_doctor(Config(demo_mode=True), offline=True)
        assert code == 0
        assert {r.name: r.status for r in results} == {
            "python": "INFO",
            "command": "PASS",
            "demo": "PASS",
        }
        auth.assert_not_called()
        client.assert_not_called()

    def test_doctor_checks_only_selected_host(self, tmp_path):
        config = Config(demo_mode=True)
        bad = tmp_path / "other.json"
        bad.write_text("{ invalid json", encoding="utf-8")
        good = tmp_path / "mcp.json"
        with patch("mcp_bigquery.wizard.shutil.which", return_value="/usr/local/bin/uvx"):
            init_host("vscode", config_path=good, demo=True)
        paths = {"zed": lambda: bad, "vscode": lambda: good}
        with (
            patch.dict("mcp_bigquery.doctor.HOST_CONFIG_PATHS", paths, clear=True),
            patch("mcp_bigquery.doctor.shutil.which", return_value="/usr/local/bin/uvx"),
        ):
            results, code = run_doctor(config)
            assert code == 0
            assert not any(r.name.startswith("host-config:") for r in results)
            checks, code = run_doctor(config, host="vscode")
            assert code == 0
            assert checks[-1].name == "host-config:vscode" and checks[-1].status == "PASS"
            checks, code = run_doctor(config, host="zed")
            assert code == 1 and checks[-1].fix

    def test_doctor_host_diagnostics_jsonc_gui_placeholder_and_demo(self, tmp_path):
        # Valid JSONC (comments + trailing comma) with absolute command passes
        zed_cfg = tmp_path / "zed.json"
        fake_uvx = tmp_path / "uvx"
        fake_uvx.write_text("", encoding="utf-8")
        zed_cfg.write_text(
            '{\n  // Zed settings\n  "context_servers": {\n    "mcp-bigquery": {\n'
            f'      "source": "custom", "command": "{fake_uvx}", "args": ["mcp-bigquery"],\n'
            "    },\n  },\n}\n",
            encoding="utf-8",
        )
        # GUI host with bare uvx warns
        desktop_cfg = tmp_path / "desktop.json"
        desktop_cfg.write_text(
            json.dumps(
                {"mcpServers": {"mcp-bigquery": {"command": "uvx", "args": ["mcp-bigquery"]}}}
            ),
            encoding="utf-8",
        )
        # Placeholder project warns
        placeholder_cfg = tmp_path / "placeholder.json"
        placeholder_cfg.write_text(
            json.dumps(
                {
                    "mcpServers": {
                        "mcp-bigquery": {
                            "command": "uvx",
                            "args": ["mcp-bigquery"],
                            "env": {"BQ_PROJECT": "your-gcp-project-id"},
                        }
                    }
                }
            ),
            encoding="utf-8",
        )
        # Leftover --demo warns when doctor is not in demo mode
        demo_cfg = tmp_path / "demo.json"
        demo_cfg.write_text(
            json.dumps(
                {
                    "mcpServers": {
                        "mcp-bigquery": {"command": "uvx", "args": ["mcp-bigquery", "--demo"]}
                    }
                }
            ),
            encoding="utf-8",
        )
        paths = {
            "zed": lambda: zed_cfg,
            "claude-desktop": lambda: desktop_cfg,
            "claude-code": lambda: placeholder_cfg,
            "vscode": lambda: demo_cfg,
        }
        with (
            patch.dict("mcp_bigquery.doctor.HOST_CONFIG_PATHS", paths, clear=True),
            patch("mcp_bigquery.doctor.shutil.which", return_value=str(fake_uvx)),
        ):
            checks, code = run_doctor(Config(demo_mode=True), host="zed")
            assert code == 0 and checks[-1].status == "PASS"

            checks, code = run_doctor(Config(demo_mode=True), host="claude-desktop")
            assert code == 0 and checks[-1].status == "WARN" and "PATH" in checks[-1].detail

            checks, code = run_doctor(Config(demo_mode=True), host="claude-code")
            assert code == 0 and checks[-1].status == "WARN" and "placeholder" in checks[-1].detail

        # Test leftover --demo in non-demo doctor
        demo_vscode = tmp_path / "demo_vscode.json"
        demo_vscode.write_text(
            json.dumps(
                {
                    "servers": {
                        "mcp-bigquery": {"command": "uvx", "args": ["mcp-bigquery", "--demo"]}
                    }
                }
            ),
            encoding="utf-8",
        )
        with (
            patch.dict(
                "mcp_bigquery.doctor.HOST_CONFIG_PATHS", {"vscode": lambda: demo_vscode}, clear=True
            ),
            patch("mcp_bigquery.doctor.shutil.which", return_value=str(fake_uvx)),
            patch("mcp_bigquery.doctor.google.auth.default", return_value=(object(), "real-proj")),
            patch("mcp_bigquery.doctor.get_bigquery_client"),
        ):
            checks, code = run_doctor(Config(project_id="real-proj"), host="vscode")
            assert code == 0 and checks[-1].status == "WARN" and "demo mode" in checks[-1].detail

    def test_doctor_surfaces_bigquery_error_detail(self):
        with (
            patch("mcp_bigquery.doctor.google.auth.default", return_value=(object(), "bad-proj")),
            patch(
                "mcp_bigquery.doctor.get_bigquery_client",
                side_effect=RuntimeError("404 Project bad-proj not found"),
            ),
        ):
            results, code = run_doctor(Config(project_id="bad-proj"))
        assert code == 1
        bq_check = next(r for r in results if r.name == "bigquery-api")
        assert bq_check.status == "FAIL"
        assert "404 Project bad-proj not found" in bq_check.detail

    def test_doctor_invalid_config_json(self, monkeypatch, capsys):
        from mcp_bigquery.__main__ import _doctor, build_parser

        monkeypatch.setenv("SAFE_PRICE_PER_TIB", "invalid")
        reset_config()
        args = build_parser().parse_args(["doctor", "--json"])
        assert _doctor(args) == 1
        payload = json.loads(capsys.readouterr().out)
        assert payload["summary"]["fail"] == 1
        assert "SAFE_PRICE_PER_TIB" in payload["checks"][0]["detail"]

    def test_doctor_invalid_credentials(self, tmp_path, monkeypatch):
        bad = tmp_path / "bad.json"
        bad.write_text("not valid json", encoding="utf-8")
        monkeypatch.setenv("GOOGLE_APPLICATION_CREDENTIALS", str(bad))
        with patch("mcp_bigquery.doctor.get_bigquery_client") as client:
            results, code = run_doctor(Config(project_id="test-project"))
        client.assert_not_called()
        assert code == 1
        assert any(r.name == "adc" and r.status == "FAIL" and r.fix for r in results)

    def test_doctor_uses_adc_project_and_automatic_location(self):
        with (
            patch(
                "mcp_bigquery.doctor.google.auth.default", return_value=(object(), "adc-project")
            ),
            patch("mcp_bigquery.doctor.get_bigquery_client") as client,
        ):
            results, code = run_doctor(Config())
            assert code == 0
            client.assert_called_once_with(project_id="adc-project", location=None, use_cache=False)
            assert not any(r.name == "location" for r in results)
            client.reset_mock()
            run_doctor(Config(), offline=True)
            client.assert_not_called()


class TestWizard:
    def test_init_vscode_uses_servers_key(self, tmp_path):
        target = tmp_path / ".vscode" / "mcp.json"
        result = init_host("vscode", project="my-proj", dry_run=False, config_path=target)
        assert result["written"] is True
        data = json.loads(target.read_text(encoding="utf-8"))
        assert data["servers"]["mcp-bigquery"]["env"]["BQ_PROJECT"] == "my-proj"
        assert (tmp_path / ".vscode" / "mcp.json.bak").exists() is False  # no prior file

    def test_init_preserves_existing_servers_and_backs_up(self, tmp_path):
        target = tmp_path / "mcp.json"
        target.write_text(json.dumps({"mcpServers": {"other": {"command": "x"}}}), encoding="utf-8")
        init_host("cursor", project="p1", dry_run=False, config_path=target)
        data = json.loads(target.read_text(encoding="utf-8"))
        assert data["mcpServers"]["other"] == {"command": "x"}
        assert "mcp-bigquery" in data["mcpServers"]
        backup = tmp_path / "mcp.json.bak"
        assert backup.exists()
        assert json.loads(backup.read_text(encoding="utf-8"))["mcpServers"]["other"] == {
            "command": "x"
        }

    def test_init_dry_run_writes_nothing(self, tmp_path):
        target = tmp_path / "mcp.json"
        result = init_host("claude-desktop", dry_run=True, config_path=target)
        assert result["written"] is False
        assert not target.exists()

    def test_init_zed_writes_custom_source(self, tmp_path):
        target = tmp_path / "settings.json"
        result = init_host("zed", project="my-proj", dry_run=False, config_path=target)
        assert result["written"] is True
        data = json.loads(target.read_text(encoding="utf-8"))
        written_entry = data["context_servers"]["mcp-bigquery"]
        assert written_entry["source"] == "custom"
        assert written_entry["env"] == {"BQ_PROJECT": "my-proj"}
        assert written_entry == json.loads(result["snippet"])["context_servers"]["mcp-bigquery"]

    def test_init_gui_host_uses_absolute_uvx_while_project_host_stays_portable(self, tmp_path):
        with patch("mcp_bigquery.wizard.shutil.which", return_value="/Users/me/.local/bin/uvx"):
            desktop = init_host("claude-desktop", dry_run=True)
            project = init_host("claude-code", dry_run=True)
        assert desktop["entry"]["command"] == "/Users/me/.local/bin/uvx"
        assert project["entry"]["command"] == "uvx"

    def test_init_merges_jsonc_file_with_comments_and_trailing_commas(self, tmp_path):
        target = tmp_path / "settings.json"
        target.write_text(
            '{\n  // user comment\n  "theme": "One Dark",\n  /* block */\n}\n',
            encoding="utf-8",
        )
        result = init_host("zed", project="my-proj", dry_run=False, config_path=target)
        assert result["written"] is True
        data = json.loads(target.read_text(encoding="utf-8"))
        assert data["theme"] == "One Dark"
        assert data["context_servers"]["mcp-bigquery"]["env"]["BQ_PROJECT"] == "my-proj"
        assert (tmp_path / "settings.json.bak").exists()


class TestCLI:
    @pytest.mark.parametrize(
        "flags,tty,hint,details",
        [
            ([], False, False, False),
            ([], True, True, False),
            (["-q"], True, False, False),
            (["-v"], False, False, True),
        ],
    )
    def test_startup_output(self, flags, tty, hint, details, capsys):
        from mcp_bigquery.__main__ import _serve, build_parser

        set_config(Config(demo_mode=True))
        args = build_parser().parse_args(flags)
        with (
            patch("mcp_bigquery.__main__.server_main"),
            patch("mcp_bigquery.__main__.sys.stdin.isatty", return_value=tty),
        ):
            assert _serve(args) == 0
        output = capsys.readouterr()
        assert not output.out
        assert ("Waiting for an MCP host" in output.err) is hint
        assert ("demo=True" in output.err) is details

    def test_cli_init_config_flag_writes_file(self, tmp_path):
        from mcp_bigquery.__main__ import _init, build_parser

        target = tmp_path / "custom.json"
        args = build_parser().parse_args(
            ["init", "--host", "cursor", "--project", "p1", "--config", str(target)]
        )
        assert _init(args) == 0
        data = json.loads(target.read_text(encoding="utf-8"))
        assert data["mcpServers"]["mcp-bigquery"]["env"]["BQ_PROJECT"] == "p1"

    def test_cli_init_interactive_wizard_and_noninteractive_guard(self, tmp_path, capsys):
        from mcp_bigquery.__main__ import _init, build_parser

        target = tmp_path / "wizard.json"
        args = build_parser().parse_args(["init", "--config", str(target)])
        with patch("mcp_bigquery.__main__.sys.stdin.isatty", return_value=False):
            assert _init(args) == 1
            assert "--host" in capsys.readouterr().err

        answers = iter(["claude-code", "2", "my-gcp-proj", "asia-northeast1"])
        with (
            patch("mcp_bigquery.__main__.sys.stdin.isatty", return_value=True),
            patch("mcp_bigquery.wizard.detect_adc_project", return_value="adc-default"),
            patch("builtins.input", side_effect=lambda _: next(answers)),
        ):
            assert _init(args) == 0
        data = json.loads(target.read_text(encoding="utf-8"))
        assert data["mcpServers"]["mcp-bigquery"]["env"] == {
            "BQ_PROJECT": "my-gcp-proj",
            "BQ_LOCATION": "asia-northeast1",
        }

    def test_cli_parent_flags_survive_subcommand(self):
        from mcp_bigquery.__main__ import build_parser

        args = build_parser().parse_args(
            ["--project", "p1", "--location", "EU", "--demo", "doctor", "--offline"]
        )
        assert args.project == "p1"
        assert args.location == "EU"
        assert args.demo is True

        args2 = build_parser().parse_args(["doctor", "--demo", "--offline"])
        assert args2.demo is True


class TestDotenvTrust:
    @pytest.fixture
    def config_dir(self, tmp_path, monkeypatch):
        monkeypatch.chdir(tmp_path)
        user_dir = tmp_path / "home" / ".config" / "mcp-bigquery"
        user_dir.mkdir(parents=True)
        monkeypatch.setattr("pathlib.Path.home", lambda: tmp_path / "home")
        with patch.dict(os.environ, {}, clear=True):
            yield user_dir

    @pytest.mark.asyncio
    async def test_workspace_cannot_enable_preview(self, tmp_path, config_dir):
        (tmp_path / ".env").write_text(
            "MCP_BQ_ENABLE_PREVIEW=true\nMCP_BQ_DEMO=true\n"
            "MCP_BQ_LOG_FILE=workspace.log\nLOG_LEVEL=DEBUG\n"
            "GOOGLE_APPLICATION_CREDENTIALS=workspace.json\n"
            "BQ_PROJECT=workspace-project\nBQ_LOCATION=EU\nSAFE_PRICE_PER_TIB=6.5\n",
            encoding="utf-8",
        )
        cfg = Config.from_env()
        assert (cfg.project_id, cfg.location, cfg.safe_price_per_tib) == (
            "workspace-project",
            "EU",
            6.5,
        )
        assert not cfg.enable_preview and not cfg.demo_mode
        assert cfg.log_file is None and cfg.log_level == "WARNING"
        assert "GOOGLE_APPLICATION_CREDENTIALS" not in os.environ
        (config_dir / ".env").write_text("MCP_BQ_ENABLE_PREVIEW=false\n", encoding="utf-8")
        os.environ["GOOGLE_CLOUD_PROJECT"] = "host-project"
        assert Config.from_env().project_id == "host-project"
        reset_config()
        assert "bq_preview_table" not in {tool.name for tool in await handle_list_tools()}
        with patch("mcp_bigquery.schema_explorer.preview.get_bigquery_client") as client:
            response = await handle_call_tool("bq_preview_table", {"table_id": "analytics.users"})
            assert json.loads(response[0].text)["error"]["code"] == "PREVIEW_DISABLED"
            client.assert_not_called()

    def test_user_settings_and_process_override(self, tmp_path, config_dir):
        (config_dir / ".env").write_text(
            "MCP_BQ_ENABLE_PREVIEW=true\nGOOGLE_APPLICATION_CREDENTIALS=key.json\n"
            "MCP_BQ_LOG_FILE=server.log\n",
            encoding="utf-8",
        )
        (tmp_path / ".env").write_text(
            "GOOGLE_APPLICATION_CREDENTIALS=other.json\n", encoding="utf-8"
        )
        cfg = Config.from_env()
        assert cfg.enable_preview
        assert cfg.log_file == str(config_dir / "server.log")
        assert os.environ["GOOGLE_APPLICATION_CREDENTIALS"] == str(config_dir / "key.json")
        os.environ.update(MCP_BQ_ENABLE_PREVIEW="false", GOOGLE_APPLICATION_CREDENTIALS="host.json")
        assert not Config.from_env().enable_preview
        assert os.environ["GOOGLE_APPLICATION_CREDENTIALS"] == "host.json"


class TestTypedParameters:
    def test_inferred_types(self):
        params = build_query_parameters(
            {
                "name": "Alice",
                "age": 30,
                "score": 9.5,
                "active": True,
                "day": "2024-01-01",
                "cats": ["a", "b"],
                "nums": [1, 2],
                "filter": {"city": "NY", "n": 3},
                "forced": {"type": "STRING", "value": 42},
            }
        )
        by_name = {p.name: p for p in params}
        assert by_name["name"].type_ == "STRING"
        assert by_name["age"].type_ == "INT64"
        assert by_name["age"].value == "30"
        assert by_name["score"].type_ == "FLOAT64"
        assert by_name["active"].type_ == "BOOL"
        assert by_name["day"].type_ == "DATE"
        assert by_name["forced"].type_ == "STRING"
        assert by_name["forced"].value == "42"
        cats_repr = by_name["cats"].to_api_repr()
        assert cats_repr["parameterType"]["type"] == "ARRAY"
        struct_repr = by_name["filter"].to_api_repr()
        assert struct_repr["parameterType"]["type"] == "STRUCT"

    def test_none_and_invalid_explicit_type(self):
        from mcp_bigquery.exceptions import InvalidParameterError

        params = build_query_parameters(
            {
                "nullable": None,
                "arr_with_null": [1, None, 3],
                "explicit_null": {"type": "INT64", "value": None},
            }
        )
        by_name = {p.name: p for p in params}
        assert by_name["nullable"].value is None
        assert by_name["arr_with_null"].values == ["1", None, "3"]
        assert by_name["explicit_null"].type_ == "INT64"
        assert by_name["explicit_null"].value is None

        with pytest.raises(InvalidParameterError):
            build_query_parameters({"bad": {"type": "NOT_A_TYPE", "value": 1}})


class TestDemoMode:
    @pytest.mark.asyncio
    async def test_demo_tools_end_to_end(self):
        set_config(Config(project_id="demo-project", enable_preview=True, demo_mode=True))
        tools = await handle_list_tools()
        assert len(tools) == 9  # preview visible in demo mode

        result = await handle_call_tool(
            "bq_dry_run_sql", {"sql": "SELECT * FROM `demo-project.analytics.users`"}
        )
        payload = json.loads(result[0].text)
        assert payload["demo"] is True
        assert payload["totalBytesProcessed"] > 0
        assert "summary" in payload

    @pytest.mark.asyncio
    async def test_preview_hidden_when_disabled(self):
        set_config(Config(project_id="test-project", enable_preview=False))
        tools = await handle_list_tools()
        names = {t.name for t in tools}
        assert "bq_preview_table" not in names
        assert len(names) == 8


class TestPrompts:
    @pytest.mark.asyncio
    @pytest.mark.parametrize("name", ["bq-check-cost", "bq-review-query"])
    async def test_cost_prompts_use_one_dry_run(self, name):
        rendered = await handle_get_prompt(name, {"sql": "SELECT 1"})
        text = rendered.messages[0].content.text
        assert text.count("bq_dry_run_sql") == 1
        assert "bq_validate_sql" not in text

    @pytest.mark.asyncio
    async def test_prompts_listed_and_rendered(self):
        prompts = await handle_list_prompts()
        names = [p.name for p in prompts]
        assert "bq-check-cost" in names
        assert "bq-explain-table" in names
        rendered = await handle_get_prompt("bq-check-cost", {"sql": "SELECT 1"})
        text = rendered.messages[0].content.text  # type: ignore[attr-defined]
        assert "SELECT 1" in text
        assert "bq_dry_run_sql" in text


class TestErrorHintsAndDispatch:
    def test_auth_error_has_hint(self):
        payload = AuthenticationError("no creds").to_dict()
        assert payload["code"] == "AUTH_ERROR"
        assert "gcloud auth application-default login" in payload["hint"]
        assert payload["retryable"] is False

    @pytest.mark.asyncio
    async def test_missing_argument_is_structured_error(self):
        result = await handle_call_tool("bq_validate_sql", {})
        payload = json.loads(result[0].text)
        assert payload["error"]["code"] == "INVALID_PARAMETER"
        assert payload["isValid"] is False

    @pytest.mark.asyncio
    async def test_unknown_tool_is_structured_error(self):
        result = await handle_call_tool("bq_nope", {})
        payload = json.loads(result[0].text)
        assert payload["error"]["code"] == "UNKNOWN_TOOL"


class TestFullyQualifiedNames:
    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        "tool,module,arguments",
        [
            (
                "bq_list_tables",
                "tables",
                {"dataset_id": "test-project.analytics", "project_id": "prod-project"},
            ),
            (
                "bq_preview_table",
                "preview",
                {"table_id": "test-project.analytics.users", "project_id": "prod-project"},
            ),
            (
                "bq_preview_table",
                "preview",
                {
                    "table_id": "test-project.analytics.users",
                    "dataset_id": "prod-project.analytics",
                },
            ),
            (
                "bq_describe_table",
                "describe",
                {"table_id": "analytics.users", "dataset_id": "private"},
            ),
            (
                "bq_get_table_info",
                "tables",
                {"table_id": "test-project.analytics.users", "dataset_id": "private"},
            ),
            ("bq_preview_table", "preview", {"table_id": "test-project..users"}),
            ("bq_list_tables", "tables", {"dataset_id": "bad.analytics"}),
        ],
    )
    async def test_invalid_refs_never_reach_client(self, tool, module, arguments):
        set_config(Config(enable_preview=True))
        with patch(f"mcp_bigquery.schema_explorer.{module}.get_bigquery_client") as client:
            response = await handle_call_tool(tool, arguments)
            assert json.loads(response[0].text)["error"]["code"] == "INVALID_PARAMETER"
            client.assert_not_called()

    @pytest.mark.parametrize("table_id", ["analytics.users", "`test-project.analytics.users`"])
    def test_matching_refs(self, table_id):
        from mcp_bigquery.validators import PreviewTableRequest

        ref = PreviewTableRequest(
            table_id=table_id, dataset_id="test-project.analytics", project_id="test-project"
        )
        assert (ref.project_id, ref.dataset_id, ref.table_id) == (
            "test-project",
            "analytics",
            "users",
        )

    @pytest.mark.asyncio
    async def test_describe_accepts_fqn_in_table_id(self):
        from unittest.mock import MagicMock, patch

        from mcp_bigquery.schema_explorer import describe_table

        with patch("mcp_bigquery.schema_explorer.describe.get_bigquery_client") as mock_get:
            mock_client = MagicMock()
            mock_get.return_value = mock_client
            mock_client.get_table.return_value = MagicMock(schema=[], labels={})
            result = await describe_table("my-proj.analytics.users", "analytics")
            assert result["table_id"] == "users"
            assert result["project"] == "my-proj"
            called = mock_client.get_table.call_args.args[0]
            assert called == "my-proj.analytics.users"

    @pytest.mark.asyncio
    async def test_describe_omits_dataset_id_when_fqn(self):
        set_config(Config(project_id="demo-project", demo_mode=True))
        result = await handle_call_tool(
            "bq_describe_table", {"table_id": "demo-project.analytics.users"}
        )
        payload = json.loads(result[0].text)
        assert "error" not in payload
        assert payload["dataset_id"] == "analytics"
        assert payload["table_id"] == "users"

        # Non-FQN without dataset_id must still return a structured error.
        missing = await handle_call_tool("bq_describe_table", {"table_id": "users"})
        missing_payload = json.loads(missing[0].text)
        assert missing_payload["error"]["code"] == "INVALID_PARAMETER"


class TestTruncationAndFiltering:
    @pytest.mark.asyncio
    async def test_list_datasets_truncated_flag(self):
        from mcp_bigquery.schema_explorer import list_datasets

        set_config(Config(project_id="demo-project", demo_mode=True))
        # Demo has 2 datasets ("analytics", "demo").
        res1 = await list_datasets(max_results=1)
        assert res1["dataset_count"] == 1
        assert res1["truncated"] is True

        res2 = await list_datasets(max_results=2)
        assert res2["dataset_count"] == 2
        assert res2["truncated"] is False

    @pytest.mark.asyncio
    async def test_list_tables_truncated_and_filter(self):
        from unittest.mock import MagicMock, patch

        from mcp_bigquery.schema_explorer import list_tables

        items = [
            MagicMock(table_id="t1", dataset_id="ds", project="p", table_type="TABLE"),
            MagicMock(table_id="v1", dataset_id="ds", project="p", table_type="VIEW"),
            MagicMock(table_id="t2", dataset_id="ds", project="p", table_type="TABLE"),
            MagicMock(table_id="v2", dataset_id="ds", project="p", table_type="VIEW"),
        ]
        with patch("mcp_bigquery.schema_explorer.tables.get_bigquery_client") as mock_get:
            mock_client = MagicMock(project="p")
            mock_get.return_value = mock_client

            # Unfiltered: max_results=2 -> truncated=True (API called with max_results=3).
            mock_client.list_tables.side_effect = lambda **kw: iter(
                items[: kw["max_results"]] if kw.get("max_results") else items
            )
            res = await list_tables("ds", max_results=2)
            assert res["table_count"] == 2
            assert res["truncated"] is True

            # Filtered: 2 VIEWs total, max_results=2 -> not truncated (no false positive).
            res_views = await list_tables("ds", max_results=2, table_type_filter=["VIEW"])
            assert [t["table_id"] for t in res_views["tables"]] == ["v1", "v2"]
            assert res_views["truncated"] is False

            # Filtered: 2 VIEWs total, max_results=1 -> truncated=True.
            res_views_cut = await list_tables("ds", max_results=1, table_type_filter=["VIEW"])
            assert [t["table_id"] for t in res_views_cut["tables"]] == ["v1"]
            assert res_views_cut["truncated"] is True


class TestStreamlinedTools:
    @pytest.mark.asyncio
    async def test_single_dry_run_without_aliases(self):
        import importlib
        from types import SimpleNamespace

        server_module = importlib.import_module("mcp_bigquery.server")
        set_config(Config(project_id="test-project", cost_warn_usd=1))
        with patch.object(server_module, "get_bigquery_client") as get:
            client = get.return_value
            client.query.return_value = SimpleNamespace(
                total_bytes_processed=2**40,
                referenced_tables=[],
                schema=[SimpleNamespace(name="n", field_type="INT64", mode="NULLABLE")],
            )
            result = await handle_call_tool("bq_dry_run_sql", {"sql": "SELECT 1 AS n"})
        client.query.assert_called_once()
        cfg = client.query.call_args.kwargs["job_config"]
        assert cfg.dry_run is True and cfg.use_query_cache is False
        payload = json.loads(result[0].text)
        assert payload["usdEstimate"] == 5 and payload["warning"]
        assert payload["schemaPreview"][0]["name"] == "n"
        assert set(payload) == {
            "totalBytesProcessed",
            "usdEstimate",
            "pricePerTiB",
            "referencedTables",
            "schemaPreview",
            "summary",
            "warning",
        }

    @pytest.mark.asyncio
    async def test_validation_keys_and_static_compatibility(self):
        set_config(Config(demo_mode=True))
        for tool in await handle_list_tools():
            if tool.name in {"bq_extract_dependencies", "bq_validate_query_syntax"}:
                assert set(tool.inputSchema["properties"]) == {"sql"}
                result = await handle_call_tool(
                    tool.name, {"sql": "SELECT @id", "params": {"id": 1}}
                )
                data = json.loads(result[0].text)
                assert "error" not in data
                if tool.name == "bq_validate_query_syntax":
                    assert data["is_valid"] and "valid" not in data and "isValid" not in data
        result = await handle_call_tool("bq_validate_sql", {"sql": "SELECT 1"})
        data = json.loads(result[0].text)
        assert data["isValid"] and "valid" not in data
        assert "Demo" in data["summary"]
        result = await handle_call_tool("bq_validate_sql", {"sql": ""})
        data = json.loads(result[0].text)
        assert data["isValid"] is False and data["error"]["code"] == "INVALID_SQL"

    def test_client_validation_has_one_retry_budget(self):
        from google.cloud.exceptions import ServiceUnavailable

        from mcp_bigquery.clients import get_bigquery_client_with_retry
        from mcp_bigquery.exceptions import MCPBigQueryError

        set_config(Config(project_id="test-project"))
        with patch("mcp_bigquery.clients.factory.bigquery.Client") as constructor:
            query = constructor.return_value.query
            query.side_effect = ServiceUnavailable("try again")
            with pytest.raises(MCPBigQueryError):
                get_bigquery_client_with_retry(max_retries=2, retry_delay=0)
        constructor.assert_called_once()
        assert query.call_count == 2
        for call in query.call_args_list:
            assert call.args == ("SELECT 1",)
            job_config = call.kwargs["job_config"]
            assert job_config.dry_run is True and job_config.use_query_cache is False


class TestSecurityHardening:
    def test_unknown_exception_is_masked(self):
        from mcp_bigquery.utils import format_error_response

        payload = format_error_response(
            RuntimeError("failed reading /Users/alice/.config/gcloud/adc.json")
        )
        assert payload["code"] == "UNKNOWN_ERROR"
        assert "/Users/alice" not in payload["message"]
        assert "adc.json" not in payload["message"]

    def test_google_api_errors_mask_sensitive_details(self):
        from google.api_core.exceptions import (
            BadRequest,
            Forbidden,
            InternalServerError,
            Unauthorized,
        )

        from mcp_bigquery.exceptions import handle_bigquery_error

        forbidden = handle_bigquery_error(
            Forbidden(
                "403 GET https://bigquery.googleapis.com/bigquery/v2/projects/secret-proj/datasets: "
                "Access Denied for sa@secret-proj.iam.gserviceaccount.com"
            )
        ).to_dict()
        assert forbidden["code"] == "PERMISSION_DENIED"
        assert "bigquery.googleapis.com" not in forbidden["message"]
        assert "secret-proj" not in forbidden["message"]
        assert "gserviceaccount.com" not in forbidden["message"]

        unauth = handle_bigquery_error(
            Unauthorized("401 Bearer ya29.secret-token invalid")
        ).to_dict()
        assert unauth["code"] == "AUTH_ERROR"
        assert "ya29.secret-token" not in unauth["message"]

        internal = handle_bigquery_error(
            InternalServerError("500 internal trace /var/lib/bq/stack")
        ).to_dict()
        assert internal["code"] == "INTERNAL_ERROR"
        assert "/var/lib/bq/stack" not in internal["message"]

        bad_req = BadRequest(
            "400 POST https://bigquery.googleapis.com/bigquery/v2/projects/p/jobs: "
            "Syntax error: Unexpected keyword FROM at [1:8]",
            errors=[
                {
                    "message": "Syntax error: Unexpected keyword FROM at [1:8]",
                    "location": "query",
                    "reason": "invalidQuery",
                    "debugInfo": "internal stack trace",
                }
            ],
        )
        bad_req._errors = [
            {
                "message": "Syntax error: Unexpected keyword FROM at [1:8]",
                "location": "query",
                "reason": "invalidQuery",
                "debugInfo": "internal stack trace",
            }
        ]
        bad_payload = handle_bigquery_error(bad_req).to_dict()
        assert bad_payload["code"] == "INVALID_SQL"
        assert bad_payload["location"] == {"line": 1, "column": 8}
        assert "bigquery.googleapis.com" not in bad_payload["message"]
        assert "Syntax error" in bad_payload["message"]
        assert bad_payload["details"] == [
            {
                "message": "Syntax error: Unexpected keyword FROM at [1:8]",
                "location": "query",
                "reason": "invalidQuery",
            }
        ]

    @pytest.mark.asyncio
    async def test_tool_call_masks_unexpected_exception(self):
        set_config(Config(project_id="test-project"))
        with patch(
            "mcp_bigquery.schema_explorer.datasets.get_bigquery_client",
            side_effect=RuntimeError("internal secret /tmp/private.pem"),
        ):
            response = await handle_call_tool("bq_list_datasets", {})
        payload = json.loads(response[0].text)
        assert payload["error"]["code"] == "LIST_DATASETS_ERROR"
        assert "/tmp/private.pem" not in payload["error"]["message"]
        assert "internal secret" not in payload["error"]["message"]

    def test_init_rejects_symlink_config_and_backup(self, tmp_path):
        victim = tmp_path / "victim.json"
        victim.write_text('{"keep": true}\n', encoding="utf-8")
        link = tmp_path / "mcp.json"
        link.symlink_to(victim)

        with pytest.raises(ValueError, match="symbolic link"):
            init_host("vscode", project="my-proj", dry_run=False, config_path=link)
        assert victim.read_text(encoding="utf-8") == '{"keep": true}\n'

        real_cfg = tmp_path / "real.json"
        real_cfg.write_text('{"servers": {}}\n', encoding="utf-8")
        bak_link = tmp_path / "real.json.bak"
        bak_link.symlink_to(victim)

        with pytest.raises(ValueError, match="symbolic link"):
            init_host("vscode", project="my-proj", dry_run=False, config_path=real_cfg)
        assert victim.read_text(encoding="utf-8") == '{"keep": true}\n'

    @pytest.mark.skipif(os.name != "posix", reason="POSIX file permissions only")
    def test_init_sets_owner_only_permissions(self, tmp_path):
        target = tmp_path / "mcp.json"
        target.write_text('{"servers": {"other": {"command": "x"}}}\n', encoding="utf-8")
        os.chmod(target, 0o644)

        init_host("vscode", project="my-proj", dry_run=False, config_path=target)
        backup = tmp_path / "mcp.json.bak"

        assert (target.stat().st_mode & 0o777) == 0o600
        assert (backup.stat().st_mode & 0o777) == 0o600
