"""Main entry point for the MCP BigQuery server.

Usage:
    mcp-bigquery                  Start the MCP server (stdio; used by hosts)
    mcp-bigquery --demo           Start with offline sample data (no GCP needed)
    mcp-bigquery doctor           Diagnose your environment and print fixes
    mcp-bigquery init --host HOST Write host configuration for you
"""

import argparse
import asyncio
import dataclasses
import logging
import sys
from pathlib import Path

from . import __version__
from .config import Config, get_config, set_config
from .doctor import config_failure, format_json, format_text, run_doctor
from .exceptions import ConfigurationError
from .logging_config import resolve_log_level, setup_logging
from .server import main as server_main
from .wizard import HOST_CHOICES, HOST_CONFIG_PATHS, init_host, prompt_init_options

_FIRST_PROMPT_HINT = (
    'Then restart your MCP host and ask: "What datasets are in my BigQuery '
    'project?" (or try the /bq-explain-table prompt).'
)


def _apply_overrides(config: Config, args: argparse.Namespace) -> Config:
    """Apply --project/--location/--demo overrides to the singleton config."""
    changed = {}
    if getattr(args, "project", None):
        changed["project_id"] = args.project
    if getattr(args, "location", None):
        changed["location"] = args.location
    if getattr(args, "demo", False):
        changed["demo_mode"] = True
    if changed:
        config = dataclasses.replace(config, **changed)
        set_config(config)
    return config


def _serve(args: argparse.Namespace) -> int:
    config = _apply_overrides(get_config(), args)
    level = resolve_log_level(
        default_level=config.log_level,
        explicit_level=args.log_level,
        verbose=args.verbose,
        quiet=args.quiet,
    )
    setup_logging(level=level, format_json=args.json_logs, log_file=config.log_file)
    if not args.quiet:
        logging.getLogger(__name__).info(
            "mcp-bigquery %s (stdio) demo=%s project=%s location=%s preview=%s",
            __version__,
            config.demo_mode,
            config.project_id or "ADC",
            config.location or "auto",
            "sample data" if config.demo_mode else config.enable_preview,
        )
        if sys.stdin.isatty() and not args.json_logs:
            print(
                "Waiting for an MCP host. Enter questions in your host or press Ctrl+C to quit.",
                file=sys.stderr,
            )
    try:
        asyncio.run(server_main())
    except KeyboardInterrupt:
        print("\nServer stopped by user", file=sys.stderr)
        return 0
    except Exception as e:  # noqa: BLE001 - top-level guard for the CLI
        print(f"Server error: {e}", file=sys.stderr)
        print("Run `mcp-bigquery doctor` to diagnose your setup.", file=sys.stderr)
        return 1
    return 0


def _doctor(args: argparse.Namespace) -> int:
    try:
        config = _apply_overrides(get_config(), args)
        results, exit_code = run_doctor(config, offline=args.offline, host=args.host)
    except ConfigurationError as exc:
        results, exit_code = [config_failure(exc)], 1
    print(format_json(results) if args.json else format_text(results))
    return exit_code


def _init(args: argparse.Namespace) -> int:
    host = args.host
    project = getattr(args, "project", None)
    location = getattr(args, "location", None)
    demo = bool(getattr(args, "demo", False))

    if not host:
        if not sys.stdin.isatty():
            print(
                f"init requires --host when stdin is not interactive. "
                f"Choose one of: {', '.join(HOST_CHOICES)}",
                file=sys.stderr,
            )
            return 1
        try:
            chosen = prompt_init_options(project=project, location=location, demo=demo)
        except (KeyboardInterrupt, EOFError):
            print("\nSetup cancelled. No files were changed.", file=sys.stderr)
            return 1
        host = chosen["host"]
        project = chosen["project"]
        location = chosen["location"]
        demo = chosen["demo"]

    try:
        result = init_host(
            host=host,
            project=project,
            location=location,
            demo=demo,
            dry_run=args.dry_run,
            config_path=args.config,
        )
    except (ValueError, OSError) as exc:
        print(f"init failed: {exc}", file=sys.stderr)
        print(
            "No files were changed. Fix the error above and retry, or copy the snippet manually.",
            file=sys.stderr,
        )
        return 1

    if args.dry_run or not result["written"]:
        print("Snippet (not written):")
    else:
        print(f"Updated: {result['path']}")
    print(result["snippet"])
    if result["written"]:
        if demo:
            print(
                'Restart your host and ask "List the tables in analytics." Expect users, events and orders.',
                file=sys.stderr,
            )
            print(
                f"To switch to real BigQuery later, run: uvx mcp-bigquery init --host {host} --project YOUR_PROJECT_ID",
                file=sys.stderr,
            )
        else:
            print(_FIRST_PROMPT_HINT, file=sys.stderr)
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="mcp-bigquery",
        description=(
            "MCP BigQuery Server — validate SQL and estimate BigQuery cost "
            "safely (dry-run only). Run without arguments to start the MCP server."
        ),
    )
    parser.add_argument("--version", action="version", version=f"mcp-bigquery {__version__}")
    parser.add_argument(
        "-v",
        "--verbose",
        action="count",
        default=0,
        help="Increase logging verbosity (use -vv for DEBUG)",
    )
    parser.add_argument(
        "-q",
        "--quiet",
        action="count",
        default=0,
        help="Reduce verbosity and hide the terminal hint (-qq for CRITICAL)",
    )
    parser.add_argument(
        "--log-level",
        choices=["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"],
        help="Explicit log level override",
    )
    parser.add_argument(
        "--json-logs", action="store_true", help="Emit logs as JSON (structured ingestion)"
    )
    parser.add_argument(
        "--demo",
        action="store_true",
        help="Offline demo mode: sample data, no GCP credentials or charges (serve mode)",
    )
    parser.add_argument("--project", help="GCP project ID (overrides BQ_PROJECT)")
    parser.add_argument(
        "--location", help="BigQuery location, e.g. asia-northeast1 (overrides BQ_LOCATION)"
    )

    subparsers = parser.add_subparsers(dest="command")

    doctor_parser = subparsers.add_parser(
        "doctor", help="Diagnose Python/GCP/auth/host-config problems and print fixes"
    )
    doctor_parser.add_argument("--json", action="store_true", help="Machine-readable diagnostics")
    doctor_parser.add_argument(
        "--host", choices=sorted(HOST_CONFIG_PATHS), help="Check the specified host configuration"
    )
    doctor_parser.add_argument(
        "--offline", action="store_true", help="Skip the live BigQuery dry-run check"
    )
    doctor_parser.add_argument(
        "--project",
        default=argparse.SUPPRESS,
        help="GCP project ID to check (overrides BQ_PROJECT)",
    )
    doctor_parser.add_argument(
        "--location",
        default=argparse.SUPPRESS,
        help="BigQuery location to check",
    )
    doctor_parser.add_argument(
        "--demo",
        action="store_true",
        default=argparse.SUPPRESS,
        help="Check in offline demo mode",
    )

    init_parser = subparsers.add_parser(
        "init", help="Interactive wizard (or flag-based) to write your MCP host config"
    )
    init_parser.add_argument(
        "--host",
        choices=HOST_CHOICES,
        help="Your MCP host (omit to launch the interactive wizard)",
    )
    init_parser.add_argument(
        "--project",
        default=argparse.SUPPRESS,
        help="GCP project ID to put in BQ_PROJECT",
    )
    init_parser.add_argument(
        "--location",
        default=argparse.SUPPRESS,
        help="BigQuery location (BQ_LOCATION)",
    )
    init_parser.add_argument(
        "--demo",
        action="store_true",
        default=argparse.SUPPRESS,
        help="Use offline demo mode in the generated config",
    )
    init_parser.add_argument(
        "--dry-run", action="store_true", help="Print the snippet without writing any file"
    )
    init_parser.add_argument(
        "--config",
        type=Path,
        help="Explicit config file path (overrides the host default)",
    )

    return parser


def main() -> None:
    """Console script entry point."""
    parser = build_parser()
    args = parser.parse_args()

    if args.command == "doctor":
        sys.exit(_doctor(args))
    if args.command == "init":
        sys.exit(_init(args))
    try:
        sys.exit(_serve(args))
    except ConfigurationError as exc:
        print(f"Configuration error: {exc}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
