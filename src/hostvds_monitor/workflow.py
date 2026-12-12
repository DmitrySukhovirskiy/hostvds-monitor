"""Explicit task execution with append-only journaling and a text report.

This library workflow runs only the task and adapters explicitly supplied by
its caller. It does not discover adapters, load configuration, access networks,
create directories, or schedule itself.
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Any, Callable, Mapping

from .journal import append_run_record
from .report import format_run_report
from .runner import TaskRunResult, run_task


@dataclass(frozen=True)
class TaskRunWorkflowResult:
    """Execution result, rendered report, and honest journal outcome."""

    task_result: TaskRunResult
    report_text: str
    journal_status: str
    journal_error_code: str | None = None


def run_task_with_journal(
    task: Mapping[str, Any],
    *,
    journal_path: str | os.PathLike[str],
    adapters: Mapping[str, Callable[[], Any]] | None = None,
) -> TaskRunWorkflowResult:
    """Run one task, append its sanitized result, and render its report.

    Adapters are never selected automatically. A disabled task is recorded as
    skipped without calling an adapter. If journal persistence fails, the task
    result and report are still returned, but journal_status is "failed" and
    journal_error_code is "journal_write_failed". The caller must not interpret
    that outcome as a successfully persisted record.
    """
    task_result = run_task(task, adapters=adapters)
    record = task_result.to_dict()
    report_text = format_run_report(record)

    try:
        append_run_record(journal_path, record)
    except (OSError, ValueError):
        return TaskRunWorkflowResult(
            task_result=task_result,
            report_text=report_text,
            journal_status="failed",
            journal_error_code="journal_write_failed",
        )

    return TaskRunWorkflowResult(
        task_result=task_result,
        report_text=report_text,
        journal_status="written",
    )
