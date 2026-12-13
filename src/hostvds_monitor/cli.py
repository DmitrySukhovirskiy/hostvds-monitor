"""Safe, read-only command-line interface for registry inspection and reports.

This CLI deliberately has no task execution, adapter loading, network, scheduler,
or journal-writing command. It only reads a registry or a supplied run-record
JSON file and prints a summary/report.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Sequence

from .config import ConfigError, load_task_registry
from .report import format_run_report


def _reject_duplicate_json_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    """Reject ambiguous repeated member names in an input JSON object."""
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate JSON object key")
        result[key] = value
    return result


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="hostvds-monitor",
        description="Inspect task configuration and render an existing run report (read-only).",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    tasks = subparsers.add_parser("tasks", help="list configured tasks without executing them")
    tasks.add_argument("--config", default="config/tasks.example.json", help="path to a task registry JSON file")

    validate = subparsers.add_parser("validate", help="validate a task registry without executing it")
    validate.add_argument("--config", default="config/tasks.example.json", help="path to a task registry JSON file")

    report = subparsers.add_parser("report", help="render a report from an existing run-record JSON file")
    report.add_argument("--input", required=True, help="path to a JSON run-record file")

    return parser


def _list_tasks(config_path: str) -> int:
    registry = load_task_registry(config_path)
    print(f"Configuration: VALID ({config_path})")
    print(f"Tasks: {len(registry['tasks'])}")
    for task in registry["tasks"]:
        state = "ENABLED" if task["enabled"] else "DISABLED"
        print(f"- {task['task_id']} [{state}] {task['name']}")
        for target in task["targets"]:
            print(f"  - {target['provider']}:{target['target_id']} ({target['path']})")
    print("Execution: NOT PERFORMED")
    return 0


def _validate(config_path: str) -> int:
    registry = load_task_registry(config_path)
    print(f"Configuration: VALID ({config_path})")
    print(f"Tasks: {len(registry['tasks'])}")
    print("Execution: NOT PERFORMED")
    return 0


def _render_report(input_path: str) -> int:
    try:
        with Path(input_path).open("r", encoding="utf-8") as handle:
            record = json.load(handle, object_pairs_hook=_reject_duplicate_json_keys)
    except RecursionError as exc:
        raise ValueError("run record JSON nesting exceeds the parser limit") from exc
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"cannot read valid UTF-8 JSON run record: {exc}") from exc
    print(format_run_report(record))
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        if args.command == "tasks":
            return _list_tasks(args.config)
        if args.command == "validate":
            return _validate(args.config)
        if args.command == "report":
            return _render_report(args.input)
    except (ConfigError, ValueError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2
    return 2
