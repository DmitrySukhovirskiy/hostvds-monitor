"""Synthetic tests for the explicit journal/report workflow."""
import json
import os
import stat
import tempfile
import unittest
from dataclasses import dataclass
from pathlib import Path

from hostvds_monitor.workflow import run_task_with_journal


TASK = {
    "task_id": "TASK-WORKFLOW-001",
    "enabled": True,
    "operation": "read_only",
    "check_type": "directory_size",
    "targets": [{
        "target_id": "vps-temp-convert",
        "provider": "vps",
        "path": "/srv/temp-convert/",
        "threshold_bytes": 100,
    }],
}


@dataclass(frozen=True)
class FakeResult:
    provider: str = "vps"
    target_id: str = "vps-temp-convert"
    status: str = "success"
    threshold_bytes: int = 100
    total_bytes: int | None = 25
    threshold_exceeded: bool | None = False
    measured_at_utc: str = "2026-12-13T00:00:00Z"
    files_count: int | None = 2
    directories_count: int | None = 1
    skipped_symlinks: int | None = 0
    error_code: str | None = None
    details: str = "synthetic private detail"


class TaskWorkflowTests(unittest.TestCase):
    def test_run_is_appended_and_reported(self):
        with tempfile.TemporaryDirectory() as directory:
            journal = Path(directory) / "runs.jsonl"
            output = run_task_with_journal(
                TASK,
                journal_path=journal,
                adapters={"vps": lambda: FakeResult()},
            )

            self.assertEqual(output.task_result.status, "success")
            self.assertEqual(output.journal_status, "written")
            self.assertIsNone(output.journal_error_code)
            self.assertIn("Status: SUCCESS", output.report_text)
            self.assertIn("Total bytes: 25", output.report_text)

            record = json.loads(journal.read_text(encoding="utf-8").splitlines()[0])
            self.assertEqual(record["task_id"], "TASK-WORKFLOW-001")
            self.assertEqual(record["target_results"][0]["total_bytes"], 25)
            self.assertNotIn("details", record["target_results"][0])
            self.assertEqual(stat.S_IMODE(journal.stat().st_mode), 0o600)

    def test_disabled_task_is_recorded_without_calling_adapter(self):
        with tempfile.TemporaryDirectory() as directory:
            journal = Path(directory) / "runs.jsonl"
            calls = []
            output = run_task_with_journal(
                {**TASK, "enabled": False},
                journal_path=journal,
                adapters={"vps": lambda: calls.append("called")},
            )

            self.assertEqual(output.task_result.status, "skipped")
            self.assertEqual(calls, [])
            self.assertEqual(output.journal_status, "written")
            self.assertIn("Status: SKIPPED", output.report_text)
            record = json.loads(journal.read_text(encoding="utf-8").splitlines()[0])
            self.assertEqual(record["status"], "skipped")

    def test_missing_adapter_is_journaled_as_failure_not_zero(self):
        with tempfile.TemporaryDirectory() as directory:
            journal = Path(directory) / "runs.jsonl"
            output = run_task_with_journal(TASK, journal_path=journal)

            self.assertEqual(output.task_result.status, "failed")
            self.assertEqual(output.journal_status, "written")
            self.assertIn("Error: adapter_unavailable", output.report_text)
            record = json.loads(journal.read_text(encoding="utf-8").splitlines()[0])
            target = record["target_results"][0]
            self.assertIsNone(target["total_bytes"])
            self.assertIsNone(target["threshold_exceeded"])

    def test_journal_failure_is_reported_without_losing_run_report(self):
        with tempfile.TemporaryDirectory() as directory:
            missing_parent = Path(directory) / "missing" / "runs.jsonl"
            output = run_task_with_journal(
                {**TASK, "enabled": False},
                journal_path=missing_parent,
            )

            self.assertEqual(output.task_result.status, "skipped")
            self.assertEqual(output.journal_status, "failed")
            self.assertEqual(output.journal_error_code, "journal_write_failed")
            self.assertIn("Status: SKIPPED", output.report_text)
            self.assertFalse(missing_parent.exists())

    def test_repeated_runs_append_separate_lines(self):
        with tempfile.TemporaryDirectory() as directory:
            journal = Path(directory) / "runs.jsonl"
            first = run_task_with_journal(
                {**TASK, "enabled": False}, journal_path=journal
            )
            second = run_task_with_journal(
                {**TASK, "enabled": False}, journal_path=journal
            )

            self.assertEqual(first.journal_status, "written")
            self.assertEqual(second.journal_status, "written")
            self.assertEqual(len(journal.read_text(encoding="utf-8").splitlines()), 2)


if __name__ == "__main__":
    unittest.main()
