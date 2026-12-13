from __future__ import annotations

import json
import os
import tempfile
import unittest
from pathlib import Path

from hostvds_monitor.dropbox_credentials import (
    DropboxCredentialError,
    create_dropbox_sdk_client,
    load_dropbox_credentials,
)


class DropboxCredentialsTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name) / "private"
        self.root.mkdir(mode=0o700)
        os.chmod(self.root, 0o700)
        self.path = self.root / "dropbox-credentials.json"
        self.payload = {
            "app_key": "test-app-key",
            "app_secret": "test-app-secret",
            "refresh_token": "test-refresh-token",
        }
        self.write_payload()

    def write_payload(self, content: str | None = None) -> None:
        raw = content if content is not None else json.dumps(self.payload)
        self.path.write_text(raw, encoding="utf-8")
        os.chmod(self.path, 0o600)

    def assert_code(self, code: str, callback) -> None:
        with self.assertRaises(DropboxCredentialError) as caught:
            callback()
        self.assertEqual(caught.exception.error_code, code)
        self.assertNotIn("test-refresh-token", str(caught.exception))

    def test_loads_credentials_from_private_owned_file(self) -> None:
        credentials = load_dropbox_credentials(self.path)
        self.assertEqual(credentials.app_key, "test-app-key")
        self.assertEqual(credentials.app_secret, "test-app-secret")
        self.assertEqual(credentials.refresh_token, "test-refresh-token")
        self.assertNotIn("test-refresh-token", repr(credentials))

    def test_rejects_group_or_other_permissions(self) -> None:
        os.chmod(self.path, 0o640)
        self.assert_code("credentials_file_unsafe", lambda: load_dropbox_credentials(self.path))

    def test_rejects_owner_executable_mode(self) -> None:
        os.chmod(self.path, 0o700)
        self.assert_code("credentials_file_unsafe", lambda: load_dropbox_credentials(self.path))

    def test_rejects_group_writable_parent(self) -> None:
        os.chmod(self.root, 0o770)
        self.assert_code("credentials_parent_unsafe", lambda: load_dropbox_credentials(self.path))

    def test_rejects_symlink_target(self) -> None:
        link = self.root / "link.json"
        link.symlink_to(self.path)
        self.assert_code("credentials_file_unsafe", lambda: load_dropbox_credentials(link))

    def test_rejects_symlinked_parent(self) -> None:
        alias = Path(self.temp.name) / "alias"
        alias.symlink_to(self.root, target_is_directory=True)
        path = alias / self.path.name
        self.assert_code("credentials_file_unavailable", lambda: load_dropbox_credentials(path))

    def test_rejects_hard_link(self) -> None:
        hard_link = self.root / "second.json"
        os.link(self.path, hard_link)
        self.assert_code("credentials_file_unsafe", lambda: load_dropbox_credentials(self.path))

    def test_rejects_duplicate_json_keys(self) -> None:
        self.write_payload('{"app_key":"one","app_key":"two","app_secret":"s","refresh_token":"t"}')
        self.assert_code("credentials_file_invalid", lambda: load_dropbox_credentials(self.path))

    def test_rejects_missing_or_extra_fields(self) -> None:
        self.write_payload(json.dumps({"app_key": "a", "app_secret": "b"}))
        self.assert_code("credentials_file_invalid", lambda: load_dropbox_credentials(self.path))
        self.write_payload(json.dumps({**self.payload, "unexpected": "value"}))
        self.assert_code("credentials_file_invalid", lambda: load_dropbox_credentials(self.path))

    def test_rejects_empty_or_whitespace_padded_values(self) -> None:
        self.write_payload(json.dumps({**self.payload, "refresh_token": " " + "token"}))
        self.assert_code("credentials_file_invalid", lambda: load_dropbox_credentials(self.path))

    def test_rejects_oversized_file(self) -> None:
        self.path.write_bytes(b" " * (16 * 1024 + 1))
        os.chmod(self.path, 0o600)
        self.assert_code("credentials_file_too_large", lambda: load_dropbox_credentials(self.path))

    def test_rejects_relative_path(self) -> None:
        self.assert_code("credentials_path_invalid", lambda: load_dropbox_credentials("relative.json"))

    def test_client_factory_receives_only_expected_refresh_credentials(self) -> None:
        captured = {}

        def factory(**kwargs):
            captured.update(kwargs)
            return object()

        result = create_dropbox_sdk_client(self.path, client_factory=factory)
        self.assertIsNotNone(result)
        self.assertEqual(
            captured,
            {
                "oauth2_refresh_token": "test-refresh-token",
                "app_key": "test-app-key",
                "app_secret": "test-app-secret",
            },
        )

    def test_constructs_pinned_sdk_client_without_api_request(self) -> None:
        from dropbox import Dropbox

        client = create_dropbox_sdk_client(self.path)
        self.assertIsInstance(client, Dropbox)

    def test_client_factory_failure_is_sanitized(self) -> None:
        def factory(**kwargs):
            raise RuntimeError("sensitive provider detail")

        self.assert_code(
            "dropbox_client_initialization_failed",
            lambda: create_dropbox_sdk_client(self.path, client_factory=factory),
        )

    def test_invalid_file_prevents_client_construction(self) -> None:
        called = False

        def factory(**kwargs):
            nonlocal called
            called = True

        os.chmod(self.path, 0o644)
        self.assert_code(
            "credentials_file_unsafe",
            lambda: create_dropbox_sdk_client(self.path, client_factory=factory),
        )
        self.assertFalse(called)


if __name__ == "__main__":
    unittest.main()
