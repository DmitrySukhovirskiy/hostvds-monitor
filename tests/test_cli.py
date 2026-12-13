"""Synthetic tests for the read-only CLI; no adapters or live services are used."""
import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

from hostvds_monitor.cli import main


REGISTRY = {
    "schema_version": 1,
    "max_active_tasks": 3,
    "execution_mode": "manual_review_required",
    "tasks": [{
        "task_id": "TASK-TEST-001",
        "name": "Synthetic example",
        "enabled": False,
        "frequency": "daily",
        "operation": "read_only",
        "check_type": "directory_size",
        "targets": [{
            "target_id": "vps-temp-convert",
            "provider": "vps",
            "path": "/srv/temp-convert/",
            "threshold_bytes": 100000000,
        }],
        "on_threshold_exceeded": "report_only",
        "allow_delete": False,
        "allow_move": False,
        "allow_modify": False,
    }],
}

RUN_RECORD = {
    "task_id": "TASK-TEST-001",
    "status": "skipped",
    "started_at_utc": "2026-12-13T00:00:00Z",
    "finished_at_utc": "2026-12-13T00:00:01Z",
    "target_results": [],
}


class ReadOnlyCliTests(unittest.TestCase):
    def _write_json(self, directory: str, name: str, value: object) -> str:
        path = Path(directory) / name
        path.write_text(json.dumps(value), encoding="utf-8")
        return str(path)

    def test_validate_only_checks_configuration(self):
        with tempfile.TemporaryDirectory() as directory:
            config = self._write_json(directory, "tasks.json", REGISTRY)
            stdout = io.StringIO()
            with contextlib.redirect_stdout(stdout):
                code = main(["validate", "--config", config])
        self.assertEqual(code, 0)
        self.assertIn("Configuration: VALID", stdout.getvalue())
        self.assertIn("Execution: NOT PERFORMED", stdout.getvalue())

    def test_tasks_lists_disabled_task_without_running_it(self):
        with tempfile.TemporaryDirectory() as directory:
            config = self._write_json(directory, "tasks.json", REGISTRY)
            stdout = io.StringIO()
            with contextlib.redirect_stdout(stdout):
                code = main(["tasks", "--config", config])
        self.assertEqual(code, 0)
        self.assertIn("TASK-TEST-001 [DISABLED]", stdout.getvalue())
        self.assertIn("Execution: NOT PERFORMED", stdout.getvalue())

    def test_report_renders_existing_record(self):
        with tempfile.TemporaryDirectory() as directory:
            record = self._write_json(directory, "run.json", RUN_RECORD)
            stdout = io.StringIO()
            with contextlib.redirect_stdout(stdout):
                code = main(["report", "--input", record])
        self.assertEqual(code, 0)
        self.assertIn("Task: TASK-TEST-001", stdout.getvalue())
        self.assertIn("Status: SKIPPED", stdout.getvalue())

    def test_invalid_registry_returns_error_without_traceback(self):
        with tempfile.TemporaryDirectory() as directory:
            config = self._write_json(directory, "tasks.json", {"unexpected": True})
            stderr = io.StringIO()
            with contextlib.redirect_stderr(stderr):
                code = main(["validate", "--config", config])
        self.assertEqual(code, 2)
        self.assertIn("Error:", stderr.getvalue())
        self.assertNotIn("Traceback", stderr.getvalue())

    def test_invalid_run_record_returns_error(self):
        with tempfile.TemporaryDirectory() as directory:
            record = self._write_json(directory, "run.json", {"bad": "record"})
            stderr = io.StringIO()
            with contextlib.redirect_stderr(stderr):
                code = main(["report", "--input", record])
        self.assertEqual(code, 2)
        self.assertIn("Error:", stderr.getvalue())

    def test_report_rejects_excessively_nested_json_without_traceback(self):
        with tempfile.TemporaryDirectory() as directory:
            record = Path(directory) / "deep.json"
            record.write_text("[" * 10000 + "0" + "]" * 10000, encoding="utf-8")
            stderr = io.StringIO()
            with contextlib.redirect_stderr(stderr):
                code = main(["report", "--input", str(record)])
        self.assertEqual(code, 2)
        self.assertIn("nesting exceeds", stderr.getvalue())
        self.assertNotIn("Traceback", stderr.getvalue())

    def test_report_rejects_duplicate_json_keys_at_root_and_nested_levels(self):
        nested_record = {
            **RUN_RECORD,
            "target_results": [{
                "provider": "vps",
                "target_id": "vps-temp-convert",
                "status": "skipped",
            }],
        }
        documents = (
            json.dumps(RUN_RECORD).replace(
                '"task_id": "TASK-TEST-001"',
                '"task_id": "TASK-TEST-001", "task_id": "TASK-OTHER"',
                1,
            ),
            json.dumps(nested_record).replace(
                '"target_id": "vps-temp-convert", "status": "skipped"',
                '"target_id": "vps-temp-convert", "status": "skipped", "status": "success"',
                1,
            ),
        )
        with tempfile.TemporaryDirectory() as directory:
            for index, document in enumerate(documents):
                with self.subTest(index=index):
                    record = Path(directory) / f"run-{index}.json"
                    record.write_text(document, encoding="utf-8")
                    stderr = io.StringIO()
                    with contextlib.redirect_stderr(stderr):
                        code = main(["report", "--input", str(record)])
                    self.assertEqual(code, 2)
                    self.assertIn("duplicate JSON object key", stderr.getvalue())


if __name__ == "__main__":
    unittest.main()
