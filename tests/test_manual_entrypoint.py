from __future__ import annotations

import contextlib
import io
import json
import os
import tempfile
import unittest
from dataclasses import dataclass
from pathlib import Path
from unittest.mock import patch

from hostvds_monitor.composition import ProviderAdapters
from hostvds_monitor.manual_entrypoint import main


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
    total_bytes: int = 123
    threshold_exceeded: bool = False
    measured_at_utc: str = "2026-12-13T00:00:00Z"
    files_count: int = 1
    directories_count: int = 1
    skipped_symlinks: int = 0
    error_code: str | None = None
    details: str = "synthetic"


class ManualEntrypointTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        os.chmod(self.root, 0o700)
        self.config = self.root / "tasks.json"
        self.journal = self.root / "runs.jsonl"
        self.credentials = self.root / "dropbox-credentials.json"
        self.config.write_text(json.dumps(REGISTRY), encoding="utf-8")
        self.credentials.write_text(
            json.dumps({
                "app_key": "test-app-key",
                "app_secret": "test-app-secret",
                "refresh_token": "test-refresh-token",
            }),
            encoding="utf-8",
        )
        os.chmod(self.credentials, 0o600)

    def _argv(self, confirm: bool = False) -> list[str]:
        values = [
            "--config", str(self.config),
            "--task-id", "VPS-DAILY-001",
            "--journal", str(self.journal),
            "--credentials", str(self.credentials),
        ]
        if confirm:
            values.append("--confirm")
        return values

    def _adapters(self, dropbox_threshold_bytes: int = 100000000) -> ProviderAdapters:
        return ProviderAdapters(
            vps=lambda: FakeResult("vps", "vps-temp-convert"),
            dropbox=lambda: FakeResult("dropbox", "dropbox-tempfile-org", threshold_bytes=dropbox_threshold_bytes),
        )

    def test_missing_confirmation_does_not_build_adapters_or_write_journal(self) -> None:
        stderr = io.StringIO()
        with patch("hostvds_monitor.manual_entrypoint.build_production_adapters") as builder:
            with contextlib.redirect_stderr(stderr):
                code = main(self._argv())
        self.assertEqual(code, 2)
        builder.assert_not_called()
        self.assertFalse(self.journal.exists())
        self.assertIn("explicit_confirmation_required", stderr.getvalue())

    def test_confirmed_invocation_builds_fixed_adapters_and_appends(self) -> None:
        stdout = io.StringIO()
        with patch(
            "hostvds_monitor.manual_entrypoint.build_production_adapters",
            return_value=self._adapters(),
        ) as builder:
            with contextlib.redirect_stdout(stdout):
                code = main(self._argv(confirm=True))
        self.assertEqual(code, 0)
        builder.assert_called_once_with(str(self.credentials), dropbox_threshold_bytes=100000000)
        self.assertTrue(self.journal.is_file())
        self.assertIn("Journal: WRITTEN", stdout.getvalue())

    def test_one_run_override_reaches_factory(self) -> None:
        with patch("hostvds_monitor.manual_entrypoint.build_production_adapters", side_effect=lambda path, dropbox_threshold_bytes: self._adapters(dropbox_threshold_bytes)) as builder:
            code = main(self._argv(confirm=True) + ["--dropbox-threshold-bytes", "250000000"])
        self.assertEqual(code, 0)
        builder.assert_called_once_with(str(self.credentials), dropbox_threshold_bytes=250000000)

    def test_duplicate_credentials_option_is_rejected_before_builder(self) -> None:
        argv = self._argv(confirm=True) + ["--credentials", str(self.credentials)]
        stderr = io.StringIO()
        with patch("hostvds_monitor.manual_entrypoint.build_production_adapters") as builder:
            with contextlib.redirect_stderr(stderr):
                code = main(argv)
        self.assertEqual(code, 2)
        builder.assert_not_called()
        self.assertFalse(self.journal.exists())
        self.assertIn("duplicate_option", stderr.getvalue())

    def test_invalid_registry_does_not_build_adapters(self) -> None:
        invalid = dict(REGISTRY)
        invalid["max_active_tasks"] = 4
        self.config.write_text(json.dumps(invalid), encoding="utf-8")
        stderr = io.StringIO()
        with patch("hostvds_monitor.manual_entrypoint.build_production_adapters") as builder:
            with contextlib.redirect_stderr(stderr):
                code = main(self._argv(confirm=True))
        self.assertEqual(code, 2)
        builder.assert_not_called()
        self.assertFalse(self.journal.exists())


if __name__ == "__main__":
    unittest.main()
