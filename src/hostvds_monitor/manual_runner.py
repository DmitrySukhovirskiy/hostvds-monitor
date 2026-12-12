"""Explicit one-shot runner entry function with mandatory operator confirmation.

No production adapters are imported or constructed here. The caller must inject
an adapter factory; tests use in-memory fake providers. This module does not
register a console script or alter the existing read-only CLI.
"""
from __future__ import annotations

import argparse
import os
import stat
import sys
from pathlib import Path
from typing import Callable, Sequence

from .composition import ProviderAdapters, TaskSelectionError, run_selected_task_with_journal
from .config import ConfigError, load_task_registry


_APPROVED_TASK_ID = "VPS-DAILY-001"
_APPROVED_THRESHOLD = 100_000_000
_APPROVED_TARGETS = (
    ("vps", "vps-temp-convert", "/srv/temp-convert/"),
    ("dropbox", "dropbox-tempfile-org", "/TempFile.org"),
)


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="hostvds-monitor-manual",
        description="One explicitly confirmed, one-shot read-only monitoring task.",
    )
    parser.add_argument("--config", required=True, help="explicit task registry JSON path")
    parser.add_argument("--task-id", required=True, help="exact task identifier")
    parser.add_argument("--journal", required=True, help="explicit append-only JSONL path")
    parser.add_argument(
        "--confirm",
        action="store_true",
        help="required acknowledgement to execute this one named task once",
    )
    return parser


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
    if any(target["threshold_bytes"] != _APPROVED_THRESHOLD for target in task["targets"]):
        raise TaskSelectionError("selected task does not match the fixed threshold contract")


def _validate_journal_destination(journal: str) -> Path:
    path = Path(journal)
    parent = path.parent
    if not parent.exists() or not parent.is_dir() or parent.is_symlink():
        raise ValueError("journal_parent_unavailable")
    if path.is_symlink():
        raise ValueError("journal_symlink_rejected")
    if path.exists() and not stat.S_ISREG(path.stat(follow_symlinks=False).st_mode):
        raise ValueError("journal_not_regular_file")
    return path


def main(
    argv: Sequence[str] | None = None,
    *,
    adapter_factory: Callable[[], ProviderAdapters],
) -> int:
    """Run one task after all preflight checks and explicit confirmation.

    The mandatory injected factory is intentionally not backed by a default.
    Callers must supply the fixed, reviewed adapters; no CLI executable or
    production adapter factory is registered by this module.
    """
    args = _parser().parse_args(argv)
    if not args.confirm:
        print("Error: explicit_confirmation_required", file=sys.stderr)
        return 2

    try:
        registry = load_task_registry(args.config)
        _validate_selected_task(registry, args.task_id)
        journal_path = _validate_journal_destination(args.journal)
        if not callable(adapter_factory):
            raise TypeError("adapter_factory_unavailable")
        adapters = adapter_factory()
        if not isinstance(adapters, ProviderAdapters):
            raise TypeError("invalid_adapter_factory_result")
        result = run_selected_task_with_journal(
            registry,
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

    print(result.report_text)
    print(f"Journal: {result.journal_status.upper()}")
    if result.journal_status != "written" or result.task_result.status != "success":
        return 1
    return 0
