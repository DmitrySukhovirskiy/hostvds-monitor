from __future__ import annotations

import json
import os
import tempfile
import unittest
from types import SimpleNamespace
from pathlib import Path
from unittest.mock import patch

from hostvds_monitor.dropbox_credentials import DropboxCredentialError
from hostvds_monitor.dropbox_sdk_client import DropboxSDKClientAdapter
from hostvds_monitor.production import build_production_adapters


class FakeClient:
    def __init__(self) -> None:
        self.closed = False

    def users_get_space_usage(self):
        return SimpleNamespace(
            used=100,
            allocation=SimpleNamespace(
                tag="individual",
                get_individual=lambda: SimpleNamespace(allocated=1100),
            ),
        )

    def close(self) -> None:
        self.closed = True


class ProductionCompositionTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name) / "private"
        self.root.mkdir(mode=0o700)
        os.chmod(self.root, 0o700)
        self.credentials = self.root / "dropbox.json"
        self.credentials.write_text(
            json.dumps({
                "app_key": "test-app-key",
                "app_secret": "test-app-secret",
                "refresh_token": "test-refresh-token",
            }),
            encoding="utf-8",
        )
        os.chmod(self.credentials, 0o600)
        # Preserve the real file owner UID while mapping it to the approved
        # synthetic account name for the production identity check.
        self._actual_euid = os.geteuid()
        self._euid_patch = patch(
            "hostvds_monitor.production.os.geteuid", return_value=self._actual_euid
        )
        self._pw_patch = patch(
            "hostvds_monitor.production.pwd.getpwuid",
            return_value=SimpleNamespace(pw_name="dc-agent"),
        )
        self._euid_patch.start()
        self._pw_patch.start()
        self.addCleanup(self._pw_patch.stop)
        self.addCleanup(self._euid_patch.stop)

    def test_composition_validates_credentials_but_creates_client_lazily(self) -> None:
        client = FakeClient()
        vps_result = object()
        dropbox_result = object()
        with (
            patch("hostvds_monitor.production.socket.gethostname", return_value="server-r4ho75"),
            patch("hostvds_monitor.production.create_dropbox_sdk_client", return_value=client) as factory,
            patch("hostvds_monitor.production.measure_vps_directory", return_value=vps_result),
            patch("hostvds_monitor.production.measure_dropbox_folder", return_value=dropbox_result) as measure,
        ):
            adapters = build_production_adapters(self.credentials, dropbox_threshold_bytes=200)
            factory.assert_not_called()
            self.assertIs(adapters.vps(), vps_result)
            self.assertFalse(client.closed)
            self.assertIs(adapters.dropbox(), dropbox_result)
            factory.assert_called_once_with(self.credentials)
            self.assertIsInstance(measure.call_args.args[0], DropboxSDKClientAdapter)
            self.assertEqual(measure.call_args.kwargs["threshold_bytes"], 1150)
            self.assertTrue(client.closed)


    def test_quota_failure_skips_folder_scan_and_returns_no_measurement(self) -> None:
        client = FakeClient()
        with (
            patch("hostvds_monitor.production.socket.gethostname", return_value="server-r4ho75"),
            patch("hostvds_monitor.production.create_dropbox_sdk_client", return_value=client),
            patch.object(DropboxSDKClientAdapter, "get_space_usage", side_effect=RuntimeError("synthetic quota failure")),
            patch("hostvds_monitor.production.measure_dropbox_folder") as measure,
        ):
            adapters = build_production_adapters(self.credentials, dropbox_threshold_bytes=1000)
            result = adapters.dropbox()
        measure.assert_not_called()
        self.assertEqual(result.status, "failed")
        self.assertEqual(result.error_code, "quota_unavailable")
        self.assertIsNone(result.total_bytes)
        self.assertIsNone(result.threshold_exceeded)
        self.assertEqual(result.threshold_bytes, 1000)
        self.assertTrue(client.closed)

    def test_client_is_closed_when_measurement_raises(self) -> None:
        client = FakeClient()
        with (
            patch("hostvds_monitor.production.socket.gethostname", return_value="server-r4ho75"),
            patch("hostvds_monitor.production.create_dropbox_sdk_client", return_value=client),
            patch("hostvds_monitor.production.measure_dropbox_folder", side_effect=RuntimeError("synthetic")),
        ):
            adapters = build_production_adapters(self.credentials, dropbox_threshold_bytes=200)
            with self.assertRaises(RuntimeError):
                adapters.dropbox()
        self.assertTrue(client.closed)

    def test_invalid_credentials_fail_during_composition(self) -> None:
        os.chmod(self.credentials, 0o644)
        with (
            patch("hostvds_monitor.production.socket.gethostname", return_value="server-r4ho75"),
            patch("hostvds_monitor.production.create_dropbox_sdk_client") as factory,
        ):
            with self.assertRaises(DropboxCredentialError):
                build_production_adapters(self.credentials, dropbox_threshold_bytes=200)
        factory.assert_not_called()

    def test_root_execution_is_rejected_before_hostname_or_credentials(self) -> None:
        with (
            patch("hostvds_monitor.production.os.geteuid", return_value=0),
            patch("hostvds_monitor.production.socket.gethostname") as hostname,
            patch("hostvds_monitor.production.load_dropbox_credentials") as loader,
        ):
            with self.assertRaisesRegex(RuntimeError, "root_execution_forbidden"):
                build_production_adapters(self.credentials, dropbox_threshold_bytes=200)
        hostname.assert_not_called()
        loader.assert_not_called()

    def test_wrong_runner_identity_is_rejected_before_hostname_or_credentials(self) -> None:
        with (
            patch(
                "hostvds_monitor.production.pwd.getpwuid",
                return_value=SimpleNamespace(pw_name="another-user"),
            ),
            patch("hostvds_monitor.production.socket.gethostname") as hostname,
            patch("hostvds_monitor.production.load_dropbox_credentials") as loader,
        ):
            with self.assertRaisesRegex(RuntimeError, "unsupported_runner_identity"):
                build_production_adapters(self.credentials, dropbox_threshold_bytes=200)
        hostname.assert_not_called()
        loader.assert_not_called()

    def test_unknown_effective_uid_is_rejected_before_hostname_or_credentials(self) -> None:
        with (
            patch("hostvds_monitor.production.pwd.getpwuid", side_effect=KeyError(1000)),
            patch("hostvds_monitor.production.socket.gethostname") as hostname,
            patch("hostvds_monitor.production.load_dropbox_credentials") as loader,
        ):
            with self.assertRaisesRegex(RuntimeError, "unsupported_runner_identity"):
                build_production_adapters(self.credentials, dropbox_threshold_bytes=200)
        hostname.assert_not_called()
        loader.assert_not_called()

    def test_wrong_host_is_rejected_before_credentials_are_read(self) -> None:
        with (
            patch("hostvds_monitor.production.socket.gethostname", return_value="not-the-vps"),
            patch("hostvds_monitor.production.load_dropbox_credentials") as loader,
        ):
            with self.assertRaisesRegex(RuntimeError, "unsupported_execution_host"):
                build_production_adapters(self.credentials, dropbox_threshold_bytes=200)
        loader.assert_not_called()


if __name__ == "__main__":
    unittest.main()
