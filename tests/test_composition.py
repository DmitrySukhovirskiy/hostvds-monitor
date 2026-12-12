"""Synthetic tests for the fixed provider composition layer."""
import copy
import json
import tempfile
import unittest
from dataclasses import dataclass
from pathlib import Path

from hostvds_monitor.composition import (
    ProviderAdapters,
    TaskSelectionError,
    run_selected_task_with_journal,
)
from hostvds_monitor.config import ConfigError


REGISTRY = {
    "schema_version": 1,
    "max_active_tasks": 3,
    "execution_mode": "manual_review_required",
    "tasks": [{
        "task_id": "VPS-DAILY-001",
        "name": "Check temporary directory sizes",
        "enabled": True,
        "frequency": "daily",
        "operation": "read_only",
        "check_type": "directory_size",
        "targets": [
            {
                "target_id": "vps-temp-convert",
                "provider": "vps",
                "path": "/srv/temp-convert/",
                "threshold_bytes": 100000000,
            },
            {
                "target_id": "dropbox-tempfile-org",
                "provider": "dropbox",
                "path": "/TempFile.org",
                "threshold_bytes": 100000000,
            },
        ],
        "on_threshold_exceeded": "report_only",
        "allow_delete": False,
        "allow_move": False,
        "allow_modify": False,
    }],
}


@dataclass(frozen=True)
class FakeResult:
    provider: str
    target_id: str
    status: str = "success"
    threshold_bytes: int = 100000000
    total_bytes: int | None = 42
    threshold_exceeded: bool | None = False
    measured_at_utc: str = "2026-12-13T00:00:00Z"
    files_count: int | None = 2
    directories_count: int | None = 1
    skipped_symlinks: int | None = 0
    error_code: str | None = None
    details: str = "synthetic result"


class FixedCompositionTests(unittest.TestCase):
    def _run(self, registry, *, vps, dropbox, journal):
        return run_selected_task_with_journal(
            registry,
            "VPS-DAILY-001",
            adapters=ProviderAdapters(vps=vps, dropbox=dropbox),
            journal_path=journal,
        )

    def test_composes_only_the_two_fixed_providers(self):
        calls = []

        def vps():
            calls.append("vps")
            return FakeResult("vps", "vps-temp-convert")

        def dropbox():
            calls.append("dropbox")
            return FakeResult("dropbox", "dropbox-tempfile-org")

        with tempfile.TemporaryDirectory() as directory:
            journal = Path(directory) / "runs.jsonl"
            result = self._run(REGISTRY, vps=vps, dropbox=dropbox, journal=journal)

            self.assertEqual(result.task_result.status, "success")
            self.assertEqual(result.journal_status, "written")
            self.assertEqual(calls, ["vps", "dropbox"])
            record = json.loads(journal.read_text(encoding="utf-8").splitlines()[0])
            self.assertEqual(
                [item["provider"] for item in record["target_results"]],
                ["vps", "dropbox"],
            )

    def test_disabled_task_is_journaled_without_calling_either_adapter(self):
        calls = []
        registry = copy.deepcopy(REGISTRY)
        registry["tasks"][0]["enabled"] = False

        with tempfile.TemporaryDirectory() as directory:
            journal = Path(directory) / "runs.jsonl"
            result = self._run(
                registry,
                vps=lambda: calls.append("vps"),
                dropbox=lambda: calls.append("dropbox"),
                journal=journal,
            )

            self.assertEqual(result.task_result.status, "skipped")
            self.assertEqual(result.journal_status, "written")
            self.assertEqual(calls, [])

    def test_invalid_registry_fails_before_provider_calls(self):
        calls = []
        registry = copy.deepcopy(REGISTRY)
        registry["tasks"][0]["targets"][0]["path"] = "/unapproved"

        with tempfile.TemporaryDirectory() as directory:
            journal = Path(directory) / "runs.jsonl"
            with self.assertRaises(ConfigError):
                self._run(
                    registry,
                    vps=lambda: calls.append("vps"),
                    dropbox=lambda: calls.append("dropbox"),
                    journal=journal,
                )

            self.assertEqual(calls, [])
            self.assertFalse(journal.exists())

    def test_unknown_task_id_fails_before_provider_calls(self):
        calls = []

        with tempfile.TemporaryDirectory() as directory:
            journal = Path(directory) / "runs.jsonl"
            with self.assertRaises(TaskSelectionError):
                run_selected_task_with_journal(
                    REGISTRY,
                    "NOT-A-REAL-TASK",
                    adapters=ProviderAdapters(
                        vps=lambda: calls.append("vps"),
                        dropbox=lambda: calls.append("dropbox"),
                    ),
                    journal_path=journal,
                )

            self.assertEqual(calls, [])
            self.assertFalse(journal.exists())

    def test_provider_failure_does_not_turn_into_zero_or_skip_other_provider(self):
        calls = []

        def failed_vps():
            calls.append("vps")
            return FakeResult(
                "vps",
                "vps-temp-convert",
                status="failed",
                total_bytes=0,
                threshold_exceeded=False,
                error_code="permission_denied",
            )

        def successful_dropbox():
            calls.append("dropbox")
            return FakeResult("dropbox", "dropbox-tempfile-org")

        with tempfile.TemporaryDirectory() as directory:
            journal = Path(directory) / "runs.jsonl"
            result = self._run(
                REGISTRY,
                vps=failed_vps,
                dropbox=successful_dropbox,
                journal=journal,
            )

            self.assertEqual(result.task_result.status, "failed")
            self.assertEqual(calls, ["vps", "dropbox"])
            vps_result, dropbox_result = result.task_result.target_results
            self.assertIsNone(vps_result["total_bytes"])
            self.assertIsNone(vps_result["threshold_exceeded"])
            self.assertEqual(dropbox_result["status"], "success")

    def test_non_callable_provider_is_rejected(self):
        with self.assertRaises(TypeError):
            ProviderAdapters(vps=None, dropbox=lambda: None).as_mapping()


if __name__ == "__main__":
    unittest.main()
