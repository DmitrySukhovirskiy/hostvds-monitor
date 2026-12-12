"""Synthetic tests for the append-only JSONL journal."""
import json
import os
import tempfile
import unittest
from pathlib import Path

from hostvds_monitor.journal import append_run_record, sanitize_run_record


RECORD = {
    "task_id": "VPS-DAILY-001",
    "status": "success",
    "started_at_utc": "2026-12-13T00:00:00Z",
    "finished_at_utc": "2026-12-13T00:00:01Z",
    "target_results": [{
        "provider": "vps",
        "target_id": "vps-temp-convert",
        "target_label": "/srv/temp-convert/",
        "status": "success",
        "measured_at_utc": "2026-12-13T00:00:01Z",
        "total_bytes": 123,
        "files_count": 2,
        "directories_count": 1,
        "skipped_symlinks": 0,
        "threshold_bytes": 100000000,
        "threshold_exceeded": False,
        "error_code": None,
        "details": "must not be persisted",
    }],
}


class JournalTests(unittest.TestCase):
    def test_append_creates_private_file_and_one_json_line(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "history.jsonl"
            append_run_record(path, RECORD)
            lines = path.read_text(encoding="utf-8").splitlines()
            self.assertEqual(len(lines), 1)
            saved = json.loads(lines[0])
            self.assertEqual(saved["task_id"], "VPS-DAILY-001")
            self.assertNotIn("details", saved["target_results"][0])
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)

    def test_append_never_truncates_existing_records(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "history.jsonl"
            append_run_record(path, RECORD)
            append_run_record(path, RECORD)
            self.assertEqual(len(path.read_text(encoding="utf-8").splitlines()), 2)

    def test_failure_cannot_persist_numeric_measurement(self):
        failed = {**RECORD, "status": "failed", "target_results": [{
            **RECORD["target_results"][0], "status": "failed",
            "total_bytes": 0, "threshold_exceeded": False,
        }]}
        clean = sanitize_run_record(failed)
        self.assertIsNone(clean["target_results"][0]["total_bytes"])
        self.assertIsNone(clean["target_results"][0]["threshold_exceeded"])

    def test_rejects_unknown_top_level_fields(self):
        with self.assertRaises(ValueError):
            sanitize_run_record({**RECORD, "password": "never-store"})

    def test_rejects_non_utc_timestamp(self):
        with self.assertRaises(ValueError):
            sanitize_run_record({**RECORD, "started_at_utc": "2026-12-13T00:00:00+03:00"})

    def test_refuses_symlink_target(self):
        if not hasattr(os, "symlink") or not hasattr(os, "O_NOFOLLOW"):
            self.skipTest("symlink protection is unavailable on this platform")
        with tempfile.TemporaryDirectory() as tmp:
            real = Path(tmp) / "real.jsonl"
            link = Path(tmp) / "linked.jsonl"
            real.write_text("keep\n", encoding="utf-8")
            link.symlink_to(real)
            with self.assertRaises(OSError):
                append_run_record(link, RECORD)
            self.assertEqual(real.read_text(encoding="utf-8"), "keep\n")


if __name__ == "__main__":
    unittest.main()
