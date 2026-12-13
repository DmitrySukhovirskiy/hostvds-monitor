"""Explicit one-shot runner entry function with mandatory operator confirmation.

No production adapters are imported or constructed here. The caller must inject
an adapter factory; tests use in-memory fake providers. This module does not
register a console script or alter the existing read-only CLI.
"""
from __future__ import annotations

import argparse
import copy
import sys
from pathlib import Path
from typing import Callable, Sequence

from .composition import ProviderAdapters, TaskSelectionError, run_selected_task_with_journal
from .config import ConfigError, load_task_registry
from .journal import validate_journal_path


_APPROVED_TASK_ID = "VPS-DAILY-001"
_APPROVED_VPS_THRESHOLD = 100_000_000
_APPROVED_TARGETS = (
    ("vps", "vps-temp-convert", "/srv/temp-convert/"),
    ("dropbox", "dropbox-tempfile-org", "/TempFile.org"),
)
_RUNNER_OPTIONS = frozenset({"--config", "--task-id", "--journal", "--dropbox-threshold-bytes", "--confirm"})


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="hostvds-monitor-manual",
        description="One explicitly confirmed, one-shot read-only monitoring task.",
        allow_abbrev=False,
    )
    parser.add_argument("--config", required=True, help="explicit task registry JSON path")
    parser.add_argument("--task-id", required=True, help="exact task identifier")
    parser.add_argument("--journal", required=True, help="explicit append-only JSONL path")
    parser.add_argument("--dropbox-threshold-bytes", type=int, help="one-run Dropbox threshold override in bytes; registry is unchanged")
    parser.add_argument(
        "--confirm",
        action="store_true",
        help="required acknowledgement to execute this one named task once",
    )
    return parser


def _has_duplicate_options(argv: Sequence[str]) -> bool:
    """Reject repeated runner options instead of silently taking the last value."""
    seen: set[str] = set()
    for token in argv:
        if not token.startswith("--"):
            continue
        option = token.partition("=")[0]
        if option in _RUNNER_OPTIONS:
            if option in seen:
                return True
            seen.add(option)
    return False


def _validate_selected_task(registry: dict, task_id: str) -> None:
    if task_id != _APPROVED_TASK_ID:
        raise TaskSelectionError("unsupported task selection")
    task = next((item for item in registry["tasks"] if item["task_id"] == task_id), None)
    if task is None:
        raise TaskSelectionError("task not found")
    if task["enabled"] is not True:
        raise TaskSelectionError("selected task is disabled")
    actual = tuple(
        (target["provider"], target["target_id"], target["path"])
        for target in task["targets"]
    )
    if actual != _APPROVED_TARGETS:
        raise TaskSelectionError("selected task does not match the fixed target contract")
    thresholds = {target["target_id"]: target["threshold_bytes"] for target in task["targets"]}
    if thresholds.get("vps-temp-convert") != _APPROVED_VPS_THRESHOLD:
        raise TaskSelectionError("selected task does not match the fixed VPS threshold contract")
    if type(thresholds.get("dropbox-tempfile-org")) is not int or thresholds["dropbox-tempfile-org"] <= 0:
        raise TaskSelectionError("selected task has an invalid Dropbox threshold")


def _validate_journal_destination(journal: str) -> Path:
    return validate_journal_path(journal)


def main(
    argv: Sequence[str] | None = None,
    *,
    adapter_factory: Callable[[int], ProviderAdapters],
) -> int:
    """Run one task after all preflight checks and explicit confirmation.

    The mandatory injected factory is intentionally not backed by a default.
    Callers must supply the fixed, reviewed adapters; no CLI executable or
    production adapter factory is registered by this module.
    """
    raw_argv = list(sys.argv[1:] if argv is None else argv)
    if _has_duplicate_options(raw_argv):
        print("Error: duplicate_option", file=sys.stderr)
        return 2

    args = _parser().parse_args(raw_argv)
    if not args.confirm:
        print("Error: explicit_confirmation_required", file=sys.stderr)
        return 2

    try:
        registry = load_task_registry(args.config)
        _validate_selected_task(registry, args.task_id)
        selected = next(task for task in registry["tasks"] if task["task_id"] == args.task_id)
        effective_dropbox_threshold = next(target["threshold_bytes"] for target in selected["targets"] if target["target_id"] == "dropbox-tempfile-org")
        if args.dropbox_threshold_bytes is not None:
            if args.dropbox_threshold_bytes <= 0:
                raise ValueError("invalid_dropbox_threshold")
            effective_dropbox_threshold = args.dropbox_threshold_bytes
        effective_registry = copy.deepcopy(registry)
        effective_task = next(task for task in effective_registry["tasks"] if task["task_id"] == args.task_id)
        next(target for target in effective_task["targets"] if target["target_id"] == "dropbox-tempfile-org")["threshold_bytes"] = effective_dropbox_threshold
        journal_path = _validate_journal_destination(args.journal)
        if not callable(adapter_factory):
            raise TypeError("adapter_factory_unavailable")
        adapters = adapter_factory(effective_dropbox_threshold)
        if not isinstance(adapters, ProviderAdapters):
            raise TypeError("invalid_adapter_factory_result")
        result = run_selected_task_with_journal(
            effective_registry,
            args.task_id,
            adapters=adapters,
            journal_path=journal_path,
        )
    except ConfigError:
        print("Error: invalid_task_registry", file=sys.stderr)
        return 2
    except (TaskSelectionError, ValueError, TypeError, OSError):
        print("Error: preflight_or_runner_failure", file=sys.stderr)
        return 2
    except Exception:
        # Adapter construction and unexpected runner failures may contain
        # credentials or provider details. Never expose their messages/tracebacks.
        print("Error: preflight_or_runner_failure", file=sys.stderr)
        return 2

    print(result.report_text)
    print(f"Journal: {result.journal_status.upper()}")
    if result.journal_status != "written" or result.task_result.status != "success":
        return 1
    return 0
