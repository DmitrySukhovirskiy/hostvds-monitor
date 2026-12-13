from __future__ import annotations

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from hostvds_monitor.dropbox_credentials import DropboxCredentialError
from hostvds_monitor.dropbox_sdk_client import DropboxSDKClientAdapter
from hostvds_monitor.production import build_production_adapters


class FakeClient:
    def __init__(self) -> None:
        self.closed = False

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
            adapters = build_production_adapters(self.credentials)
            factory.assert_not_called()
            self.assertIs(adapters.vps(), vps_result)
            self.assertFalse(client.closed)
            self.assertIs(adapters.dropbox(), dropbox_result)
            factory.assert_called_once_with(self.credentials)
            self.assertIsInstance(measure.call_args.args[0], DropboxSDKClientAdapter)
            self.assertTrue(client.closed)

    def test_client_is_closed_when_measurement_raises(self) -> None:
        client = FakeClient()
        with (
            patch("hostvds_monitor.production.socket.gethostname", return_value="server-r4ho75"),
            patch("hostvds_monitor.production.create_dropbox_sdk_client", return_value=client),
            patch("hostvds_monitor.production.measure_dropbox_folder", side_effect=RuntimeError("synthetic")),
        ):
            adapters = build_production_adapters(self.credentials)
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
                build_production_adapters(self.credentials)
        factory.assert_not_called()

    def test_root_execution_is_rejected_before_hostname_or_credentials(self) -> None:
        with (
            patch("hostvds_monitor.production.os.geteuid", return_value=0),
            patch("hostvds_monitor.production.socket.gethostname") as hostname,
            patch("hostvds_monitor.production.load_dropbox_credentials") as loader,
        ):
            with self.assertRaisesRegex(RuntimeError, "root_execution_forbidden"):
                build_production_adapters(self.credentials)
        hostname.assert_not_called()
        loader.assert_not_called()

    def test_wrong_host_is_rejected_before_credentials_are_read(self) -> None:
        with (
            patch("hostvds_monitor.production.socket.gethostname", return_value="not-the-vps"),
            patch("hostvds_monitor.production.load_dropbox_credentials") as loader,
        ):
            with self.assertRaisesRegex(RuntimeError, "unsupported_execution_host"):
                build_production_adapters(self.credentials)
        loader.assert_not_called()


if __name__ == "__main__":
    unittest.main()
