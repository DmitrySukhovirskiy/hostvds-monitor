"""Synthetic tests for the adapter-injected task coordinator."""
import unittest
from dataclasses import dataclass

from hostvds_monitor.runner import run_task


TASK = {
    "task_id": "VPS-DAILY-001",
    "enabled": True,
    "operation": "read_only",
    "check_type": "directory_size",
    "targets": [
        {"target_id": "vps-temp-convert", "provider": "vps", "path": "/srv/temp-convert/", "threshold_bytes": 100000000},
        {"target_id": "dropbox-tempfile-org", "provider": "dropbox", "path": "/TempFile.org", "threshold_bytes": 100000000},
    ],
}


@dataclass(frozen=True)
class FakeResult:
    provider: str
    target_id: str
    status: str = "success"
    threshold_bytes: int = 100000000
    total_bytes: int | None = 12
    threshold_exceeded: bool | None = False
    measured_at_utc: str = "2026-01-01T00:00:00Z"
    files_count: int | None = 1
    directories_count: int | None = 1
    skipped_symlinks: int | None = 0
    error_code: str | None = None
    details: str = "synthetic"


class TaskRunnerTests(unittest.TestCase):
    def test_disabled_task_is_skipped_without_calling_adapter(self):
        task = {**TASK, "enabled": False}
        called = []
        result = run_task(task, adapters={"vps": lambda: called.append(True)})
        self.assertEqual(result.status, "skipped")
        self.assertEqual(result.target_results, ())
        self.assertEqual(called, [])

    def test_missing_provider_adapter_is_failed_not_zero(self):
        result = run_task(TASK, adapters={"vps": lambda: FakeResult("vps", "vps-temp-convert")})
        self.assertEqual(result.status, "failed")
        self.assertEqual(result.target_results[0]["status"], "success")
        missing = result.target_results[1]
        self.assertEqual(missing["error_code"], "adapter_unavailable")
        self.assertIsNone(missing["total_bytes"])
        self.assertIsNone(missing["threshold_exceeded"])

    def test_all_explicit_adapters_can_complete_independently(self):
        calls = []
        def vps():
            calls.append("vps")
            return FakeResult("vps", "vps-temp-convert")
        def dropbox():
            calls.append("dropbox")
            return FakeResult("dropbox", "dropbox-tempfile-org")
        result = run_task(TASK, adapters={"vps": vps, "dropbox": dropbox})
        self.assertEqual(result.status, "success")
        self.assertEqual(calls, ["vps", "dropbox"])
        self.assertEqual([x["provider"] for x in result.target_results], ["vps", "dropbox"])

    def test_adapter_exception_is_sanitized_and_not_zero(self):
        def broken():
            raise PermissionError("private path must not leak")
        result = run_task({**TASK, "targets": [TASK["targets"][0]]}, adapters={"vps": broken})
        item = result.target_results[0]
        self.assertEqual(result.status, "failed")
        self.assertEqual(item["error_code"], "adapter_error")
        self.assertIsNone(item["total_bytes"])
        self.assertIsNone(item["threshold_exceeded"])
        self.assertNotIn("private path", item["details"])

    def test_mismatched_adapter_result_is_rejected(self):
        result = run_task(
            {**TASK, "targets": [TASK["targets"][0]]},
            adapters={"vps": lambda: FakeResult("vps", "wrong-target")},
        )
        self.assertEqual(result.status, "failed")
        self.assertEqual(result.target_results[0]["error_code"], "adapter_error")

    def test_non_success_adapter_result_cannot_claim_zero_or_threshold(self):
        failed = FakeResult(
            "vps", "vps-temp-convert", status="failed",
            total_bytes=0, threshold_exceeded=False, error_code="permission_denied",
        )
        result = run_task(
            {**TASK, "targets": [TASK["targets"][0]]},
            adapters={"vps": lambda: failed},
        )
        item = result.target_results[0]
        self.assertEqual(result.status, "failed")
        self.assertIsNone(item["total_bytes"])
        self.assertIsNone(item["threshold_exceeded"])

    def test_success_result_rejects_negative_total(self):
        malformed = FakeResult("vps", "vps-temp-convert", total_bytes=-1)
        result = run_task(
            {**TASK, "targets": [TASK["targets"][0]]},
            adapters={"vps": lambda: malformed},
        )
        self.assertEqual(result.status, "failed")
        self.assertEqual(result.target_results[0]["error_code"], "adapter_error")

    def test_success_result_rejects_inconsistent_threshold_flag(self):
        malformed = FakeResult("vps", "vps-temp-convert", total_bytes=100000001, threshold_exceeded=False)
        result = run_task(
            {**TASK, "targets": [TASK["targets"][0]]},
            adapters={"vps": lambda: malformed},
        )
        self.assertEqual(result.status, "failed")
        self.assertEqual(result.target_results[0]["error_code"], "adapter_error")

    def test_success_result_rejects_boolean_byte_count(self):
        malformed = FakeResult("vps", "vps-temp-convert", total_bytes=True)
        result = run_task(
            {**TASK, "targets": [TASK["targets"][0]]},
            adapters={"vps": lambda: malformed},
        )
        self.assertEqual(result.status, "failed")
        self.assertEqual(result.target_results[0]["error_code"], "adapter_error")

    def test_success_result_rejects_invalid_timestamp(self):
        for timestamp in (
            "not-a-timestamp",
            "2026-01-01\\n00:00:00Z",
            "2026-01-01\\t00:00:00Z",
            "2026-01-01 00:00:00Z",
            "2026-01-01X00:00:00Z",
        ):
            with self.subTest(timestamp=timestamp):
                malformed = FakeResult("vps", "vps-temp-convert", measured_at_utc=timestamp)
                result = run_task(
                    {**TASK, "targets": [TASK["targets"][0]]},
                    adapters={"vps": lambda: malformed},
                )
                self.assertEqual(result.status, "failed")
                self.assertEqual(result.target_results[0]["error_code"], "adapter_error")

    def test_result_is_json_serializable(self):
        import json
        result = run_task(
            {**TASK, "targets": [TASK["targets"][0]]},
            adapters={"vps": lambda: FakeResult("vps", "vps-temp-convert")},
        )
        self.assertIn('"task_id": "VPS-DAILY-001"', json.dumps(result.to_dict()))


if __name__ == "__main__":
    unittest.main()
