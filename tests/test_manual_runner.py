"""Synthetic tests for the explicit-confirmation one-shot runner."""
import contextlib
import copy
import io
import json
import tempfile
import unittest
from unittest.mock import patch
from dataclasses import dataclass
from pathlib import Path

from hostvds_monitor.composition import ProviderAdapters
from hostvds_monitor.manual_runner import main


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
    total_bytes: int | None = 123
    threshold_exceeded: bool | None = False
    measured_at_utc: str = "2026-12-13T00:00:00Z"
    files_count: int | None = 1
    directories_count: int | None = 1
    skipped_symlinks: int | None = 0
    error_code: str | None = None
    details: str = "must not appear in output"


class ManualRunnerTests(unittest.TestCase):
    def _files(self, directory):
        root = Path(directory)
        config = root / "tasks.json"
        journal = root / "runs.jsonl"
        config.write_text(json.dumps(REGISTRY), encoding="utf-8")
        return config, journal

    def _factory(self, calls):
        def factory(dropbox_threshold_bytes):
            calls.append("factory")
            return ProviderAdapters(
                vps=lambda: (calls.append("vps") or FakeResult("vps", "vps-temp-convert")),
                dropbox=lambda: (calls.append("dropbox") or FakeResult("dropbox", "dropbox-tempfile-org", threshold_bytes=dropbox_threshold_bytes)),
            )
        return factory

    def test_missing_confirmation_stops_before_file_read_factory_and_journal(self):
        calls = []
        stderr = io.StringIO()
        with tempfile.TemporaryDirectory() as directory:
            config, journal = self._files(directory)
            with contextlib.redirect_stderr(stderr):
                code = main(
                    ["--config", str(config), "--task-id", "VPS-DAILY-001", "--journal", str(journal)],
                    adapter_factory=self._factory(calls),
                )
            self.assertEqual(code, 2)
            self.assertEqual(calls, [])
            self.assertFalse(journal.exists())
        self.assertIn("explicit_confirmation_required", stderr.getvalue())

    def test_duplicate_runner_options_are_rejected_before_factory_and_journal(self):
        duplicate_options = (
            ("--config", "another-tasks.json"),
            ("--task-id", "ANOTHER-TASK"),
            ("--journal", "another-runs.jsonl"),
            ("--confirm",),
        )
        for duplicate in duplicate_options:
            with self.subTest(option=duplicate[0]):
                calls, stderr = [], io.StringIO()
                with tempfile.TemporaryDirectory() as directory:
                    config, journal = self._files(directory)
                    argv = [
                        "--config", str(config),
                        "--task-id", "VPS-DAILY-001",
                        "--journal", str(journal),
                        "--confirm",
                        *duplicate,
                    ]
                    with contextlib.redirect_stderr(stderr):
                        code = main(argv, adapter_factory=self._factory(calls))
                    self.assertEqual(code, 2)
                    self.assertEqual(calls, [])
                    self.assertFalse(journal.exists())
                self.assertIn("duplicate_option", stderr.getvalue())

    def test_confirmed_run_invokes_only_fixed_fake_adapters_and_appends(self):
        calls, stdout = [], io.StringIO()
        with tempfile.TemporaryDirectory() as directory:
            config, journal = self._files(directory)
            with contextlib.redirect_stdout(stdout):
                code = main(
                    ["--config", str(config), "--task-id", "VPS-DAILY-001",
                     "--journal", str(journal), "--confirm"],
                    adapter_factory=self._factory(calls),
                )
            self.assertEqual(code, 0)
            self.assertEqual(calls, ["factory", "vps", "dropbox"])
            self.assertTrue(journal.is_file())
            self.assertIn("Status: SUCCESS", stdout.getvalue())
            self.assertIn("Journal: WRITTEN", stdout.getvalue())
            self.assertNotIn("must not appear", stdout.getvalue())

    def test_registry_dropbox_threshold_is_used_without_override(self):
        calls, stdout = [], io.StringIO()
        with tempfile.TemporaryDirectory() as directory:
            config, journal = self._files(directory)
            registry = json.loads(config.read_text(encoding="utf-8"))
            registry["tasks"][0]["targets"][1]["threshold_bytes"] = 175000000
            config.write_text(json.dumps(registry), encoding="utf-8")
            with contextlib.redirect_stdout(stdout):
                code = main(["--config", str(config), "--task-id", "VPS-DAILY-001", "--journal", str(journal), "--confirm"], adapter_factory=self._factory(calls))
            self.assertEqual(code, 0)
            record = json.loads(journal.read_text(encoding="utf-8").splitlines()[0])
            self.assertEqual(record["target_results"][0]["threshold_bytes"], 100000000)
            self.assertEqual(record["target_results"][1]["threshold_bytes"], 175000000)
            self.assertEqual(calls, ["factory", "vps", "dropbox"])

    def test_one_run_override_is_ephemeral_and_only_changes_dropbox(self):
        calls, stdout = [], io.StringIO()
        with tempfile.TemporaryDirectory() as directory:
            config, journal = self._files(directory)
            original = config.read_text(encoding="utf-8")
            with contextlib.redirect_stdout(stdout):
                code = main(["--config", str(config), "--task-id", "VPS-DAILY-001", "--journal", str(journal), "--dropbox-threshold-bytes", "250000000", "--confirm"], adapter_factory=self._factory(calls))
            self.assertEqual(code, 0)
            record = json.loads(journal.read_text(encoding="utf-8").splitlines()[0])
            self.assertEqual(record["target_results"][0]["threshold_bytes"], 100000000)
            self.assertEqual(record["target_results"][1]["threshold_bytes"], 250000000)
            self.assertEqual(config.read_text(encoding="utf-8"), original)
            self.assertEqual(calls, ["factory", "vps", "dropbox"])

    def test_nonpositive_override_rejected_before_factory(self):
        calls, stderr = [], io.StringIO()
        with tempfile.TemporaryDirectory() as directory:
            config, journal = self._files(directory)
            with contextlib.redirect_stderr(stderr):
                code = main(["--config", str(config), "--task-id", "VPS-DAILY-001", "--journal", str(journal), "--dropbox-threshold-bytes", "0", "--confirm"], adapter_factory=self._factory(calls))
            self.assertEqual(code, 2)
            self.assertEqual(calls, [])
            self.assertFalse(journal.exists())

    def test_invalid_registry_does_not_construct_adapters(self):
        calls, stderr = [], io.StringIO()
        with tempfile.TemporaryDirectory() as directory:
            config, journal = self._files(directory)
            bad = copy.deepcopy(REGISTRY)
            bad["tasks"][0]["targets"][0]["path"] = "/not-approved"
            config.write_text(json.dumps(bad), encoding="utf-8")
            with contextlib.redirect_stderr(stderr):
                code = main(
                    ["--config", str(config), "--task-id", "VPS-DAILY-001",
                     "--journal", str(journal), "--confirm"],
                    adapter_factory=self._factory(calls),
                )
            self.assertEqual(code, 2)
            self.assertEqual(calls, [])
            self.assertFalse(journal.exists())

    def test_unknown_task_does_not_construct_adapters(self):
        calls, stderr = [], io.StringIO()
        with tempfile.TemporaryDirectory() as directory:
            config, journal = self._files(directory)
            with contextlib.redirect_stderr(stderr):
                code = main(
                    ["--config", str(config), "--task-id", "UNKNOWN",
                     "--journal", str(journal), "--confirm"],
                    adapter_factory=self._factory(calls),
                )
            self.assertEqual(code, 2)
            self.assertEqual(calls, [])
            self.assertFalse(journal.exists())

    def test_disabled_task_does_not_construct_adapters(self):
        calls, stderr = [], io.StringIO()
        with tempfile.TemporaryDirectory() as directory:
            config, journal = self._files(directory)
            disabled = copy.deepcopy(REGISTRY)
            disabled["tasks"][0]["enabled"] = False
            config.write_text(json.dumps(disabled), encoding="utf-8")
            with contextlib.redirect_stderr(stderr):
                code = main(
                    ["--config", str(config), "--task-id", "VPS-DAILY-001",
                     "--journal", str(journal), "--confirm"],
                    adapter_factory=self._factory(calls),
                )
            self.assertEqual(code, 2)
            self.assertEqual(calls, [])
            self.assertFalse(journal.exists())

    def test_wrong_threshold_rejected_before_factory(self):
        calls, stderr = [], io.StringIO()
        with tempfile.TemporaryDirectory() as directory:
            config, journal = self._files(directory)
            wrong = copy.deepcopy(REGISTRY)
            wrong["tasks"][0]["targets"][0]["threshold_bytes"] = 1
            config.write_text(json.dumps(wrong), encoding="utf-8")
            with contextlib.redirect_stderr(stderr):
                code = main(
                    ["--config", str(config), "--task-id", "VPS-DAILY-001",
                     "--journal", str(journal), "--confirm"],
                    adapter_factory=self._factory(calls),
                )
            self.assertEqual(code, 2)
            self.assertEqual(calls, [])
            self.assertFalse(journal.exists())

    def test_journal_parent_must_already_exist(self):
        calls, stderr = [], io.StringIO()
        with tempfile.TemporaryDirectory() as directory:
            config, _ = self._files(directory)
            journal = Path(directory) / "missing" / "runs.jsonl"
            with contextlib.redirect_stderr(stderr):
                code = main(
                    ["--config", str(config), "--task-id", "VPS-DAILY-001",
                     "--journal", str(journal), "--confirm"],
                    adapter_factory=self._factory(calls),
                )
            self.assertEqual(code, 2)
            self.assertEqual(calls, [])
            self.assertFalse(journal.parent.exists())

    def test_failed_target_returns_nonzero_and_journals_null_total(self):
        calls, stdout = [], io.StringIO()
        with tempfile.TemporaryDirectory() as directory:
            config, journal = self._files(directory)
            def factory(dropbox_threshold_bytes):
                calls.append("factory")
                return ProviderAdapters(
                    vps=lambda: FakeResult(
                        "vps", "vps-temp-convert", status="failed",
                        total_bytes=0, threshold_exceeded=False,
                        error_code="permission_denied",
                    ),
                    dropbox=lambda: FakeResult("dropbox", "dropbox-tempfile-org"),
                )
            with contextlib.redirect_stdout(stdout):
                code = main(
                    ["--config", str(config), "--task-id", "VPS-DAILY-001",
                     "--journal", str(journal), "--confirm"],
                    adapter_factory=factory,
                )
            self.assertEqual(code, 1)
            record = json.loads(journal.read_text(encoding="utf-8").splitlines()[0])
            self.assertIsNone(record["target_results"][0]["total_bytes"])
            self.assertIsNone(record["target_results"][0]["threshold_exceeded"])

    def test_adapter_factory_exception_is_sanitized_and_does_not_write_journal(self):
        calls, stderr = [], io.StringIO()
        with tempfile.TemporaryDirectory() as directory:
            config, journal = self._files(directory)

            def broken_factory(dropbox_threshold_bytes):
                calls.append("factory")
                raise RuntimeError("sensitive provider token must not be printed")

            with contextlib.redirect_stderr(stderr):
                code = main(
                    ["--config", str(config), "--task-id", "VPS-DAILY-001",
                     "--journal", str(journal), "--confirm"],
                    adapter_factory=broken_factory,
                )

            self.assertEqual(code, 2)
            self.assertEqual(calls, ["factory"])
            self.assertFalse(journal.exists())

        self.assertIn("preflight_or_runner_failure", stderr.getvalue())
        self.assertNotIn("sensitive provider token", stderr.getvalue())
        self.assertNotIn("Traceback", stderr.getvalue())

    def test_journal_failure_returns_nonzero(self):
        calls, stdout = [], io.StringIO()
        with tempfile.TemporaryDirectory() as directory:
            config, journal = self._files(directory)
            with patch("hostvds_monitor.workflow.append_run_record", side_effect=OSError):
                with contextlib.redirect_stdout(stdout):
                    code = main(
                        ["--config", str(config), "--task-id", "VPS-DAILY-001",
                         "--journal", str(journal), "--confirm"],
                        adapter_factory=self._factory(calls),
                    )
            self.assertEqual(code, 1)
            self.assertIn("Journal: FAILED", stdout.getvalue())


    def test_symlinked_journal_ancestor_rejected_before_adapter_factory(self):
        calls, stderr = [], io.StringIO()
        with tempfile.TemporaryDirectory() as directory:
            config, _ = self._files(directory)
            root = Path(directory)
            real_parent = root / "real"
            real_parent.mkdir()
            alias = root / "alias"
            alias.symlink_to(real_parent, target_is_directory=True)
            journal = alias / "runs.jsonl"
            with contextlib.redirect_stderr(stderr):
                code = main(
                    ["--config", str(config), "--task-id", "VPS-DAILY-001",
                     "--journal", str(journal), "--confirm"],
                    adapter_factory=self._factory(calls),
                )
            self.assertEqual(code, 2)
            self.assertEqual(calls, [])
            self.assertFalse((real_parent / "runs.jsonl").exists())


if __name__ == "__main__":
    unittest.main()
