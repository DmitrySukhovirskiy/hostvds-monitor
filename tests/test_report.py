"""Synthetic tests for plain-text task reports."""
import unittest

from hostvds_monitor.report import format_run_report


RECORD = {
    "task_id": "VPS-DAILY-001",
    "status": "failed",
    "started_at_utc": "2026-12-13T00:00:00Z",
    "finished_at_utc": "2026-12-13T00:00:01Z",
    "target_results": [
        {
            "provider": "vps", "target_id": "vps-temp-convert",
            "target_label": "/srv/temp-convert/", "status": "success",
            "measured_at_utc": "2026-12-13T00:00:01Z", "total_bytes": 123,
            "files_count": 1, "directories_count": 1, "skipped_symlinks": 0,
            "threshold_bytes": 100000000, "threshold_exceeded": False,
        },
        {
            "provider": "dropbox", "target_id": "dropbox-tempfile-org",
            "target_label": "/TempFile.org", "status": "failed",
            "total_bytes": None, "threshold_bytes": 100000000,
            "threshold_exceeded": None, "error_code": "adapter_unavailable",
        },
    ],
}


class ReportTests(unittest.TestCase):
    def test_report_shows_each_target_and_failure_without_false_zero(self):
        report = format_run_report(RECORD)
        self.assertIn("Status: FAILED", report)
        self.assertIn("/srv/temp-convert/: SUCCESS", report)
        self.assertIn("Total bytes: 123", report)
        self.assertIn("/TempFile.org: FAILED", report)
        self.assertIn("Error: adapter_unavailable", report)
        self.assertNotIn("Total bytes: 0", report)

    def test_report_does_not_include_free_form_details(self):
        record = {**RECORD, "target_results": [{
            **RECORD["target_results"][1], "details": "secret-token"
        }]}
        report = format_run_report(record)
        self.assertNotIn("secret-token", report)

    def test_control_characters_cannot_inject_report_lines(self):
        record = {
            **RECORD,
            "task_id": "task-1\nStatus: SUCCESS",
            "target_results": [{
                **RECORD["target_results"][1],
                "target_label": "/TempFile.org\n- forged: SUCCESS",
                "error_code": "bad\nTotal bytes: 0",
            }],
        }
        report = format_run_report(record)
        self.assertNotIn("\n- forged: SUCCESS", report)
        self.assertNotIn("\nStatus: SUCCESS", report)
        self.assertIn("\\u000a", report)


if __name__ == "__main__":
    unittest.main()
