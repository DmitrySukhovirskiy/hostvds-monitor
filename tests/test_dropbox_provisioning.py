from __future__ import annotations

import json
import os
import tempfile
import unittest
import urllib.parse
import urllib.request
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from hostvds_monitor.dropbox_credentials import load_dropbox_credentials
from hostvds_monitor.dropbox_provisioning import (
    DropboxProvisioningError,
    _NoRedirectHandler,
    _authorization_url,
    _exchange_authorization_code,
    _write_credentials,
    main,
)


class FakeResponse:
    def __init__(self, payload: dict, status: int = 200) -> None:
        self.body = json.dumps(payload).encode("utf-8")
        self.status = status

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return None

    def read(self, size: int = -1) -> bytes:
        return self.body if size < 0 else self.body[:size]


class DropboxProvisioningTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.parent = Path(self.temp.name) / "config"
        self.parent.mkdir(mode=0o750)
        os.chmod(self.parent, 0o750)
        self.path = self.parent / "dropbox-credentials.json"
        self.runner = SimpleNamespace(pw_uid=os.geteuid(), pw_gid=os.getegid())

    def test_authorization_url_requests_offline_access_and_only_read_scopes(self) -> None:
        parsed = urllib.parse.urlparse(_authorization_url("public-app-key"))
        query = urllib.parse.parse_qs(parsed.query)
        self.assertEqual(parsed.scheme, "https")
        self.assertEqual(parsed.netloc, "www.dropbox.com")
        self.assertEqual(query["client_id"], ["public-app-key"])
        self.assertEqual(query["response_type"], ["code"])
        self.assertEqual(query["token_access_type"], ["offline"])
        self.assertEqual(
            set(query["scope"][0].split()),
            {"account_info.read", "files.metadata.read"},
        )
        self.assertNotIn("redirect_uri", query)

    def test_oauth_token_request_rejects_redirects(self) -> None:
        request = urllib.request.Request("https://api.dropbox.com/oauth2/token")
        handler = _NoRedirectHandler()
        self.assertIsNone(
            handler.redirect_request(
                request, None, 302, "Found", {}, "https://attacker.invalid/token"
            )
        )

    def test_code_exchange_uses_basic_auth_and_returns_only_refresh_token(self) -> None:
        captured = {}

        def fake_urlopen(request, timeout):
            captured["url"] = request.full_url
            captured["authorization"] = request.get_header("Authorization")
            captured["body"] = urllib.parse.parse_qs(request.data.decode("ascii"))
            captured["timeout"] = timeout
            return FakeResponse(
                {
                    "access_token": "synthetic-access-token",
                    "refresh_token": "synthetic-refresh-token",
                    "token_type": "bearer",
                }
            )

        result = _exchange_authorization_code(
            "app-key", "app-secret", "one-time-code", urlopen=fake_urlopen
        )
        self.assertEqual(result, "synthetic-refresh-token")
        self.assertEqual(captured["url"], "https://api.dropbox.com/oauth2/token")
        self.assertTrue(captured["authorization"].startswith("Basic "))
        self.assertEqual(
            captured["body"],
            {"grant_type": ["authorization_code"], "code": ["one-time-code"]},
        )
        self.assertEqual(captured["timeout"], 30)
        self.assertNotIn("synthetic-access-token", repr(captured))

    def test_code_exchange_sanitizes_provider_errors(self) -> None:
        def fake_urlopen(request, timeout):
            raise OSError("synthetic-secret-and-token-must-not-leak")

        with self.assertRaises(DropboxProvisioningError) as caught:
            _exchange_authorization_code(
                "app-key", "app-secret", "one-time-code", urlopen=fake_urlopen
            )
        self.assertEqual(str(caught.exception), "oauth_exchange_failed")
        self.assertNotIn("synthetic-secret", str(caught.exception))

    def test_code_exchange_rejects_missing_refresh_token(self) -> None:
        with self.assertRaisesRegex(DropboxProvisioningError, "oauth_refresh_token_missing"):
            _exchange_authorization_code(
                "app-key",
                "app-secret",
                "one-time-code",
                urlopen=lambda request, timeout: FakeResponse({"access_token": "only-access"}),
            )

    def test_writes_private_runner_owned_file_and_loader_accepts_it(self) -> None:
        _write_credentials(
            "synthetic-app-key",
            "synthetic-app-secret",
            "synthetic-refresh-token",
            path=self.path,
            runner=self.runner,
        )
        info = self.path.stat()
        self.assertEqual(info.st_uid, self.runner.pw_uid)
        self.assertEqual(info.st_gid, self.runner.pw_gid)
        self.assertEqual(info.st_mode & 0o777, 0o600)
        self.assertEqual(info.st_nlink, 1)
        credentials = load_dropbox_credentials(self.path)
        self.assertEqual(credentials.app_key, "synthetic-app-key")
        self.assertEqual(credentials.app_secret, "synthetic-app-secret")
        self.assertEqual(credentials.refresh_token, "synthetic-refresh-token")

    def test_refuses_to_overwrite_existing_credentials(self) -> None:
        self.path.write_text("existing", encoding="utf-8")
        with self.assertRaisesRegex(DropboxProvisioningError, "credentials_file_already_exists"):
            _write_credentials(
                "app-key", "app-secret", "refresh-token", path=self.path, runner=self.runner
            )
        self.assertEqual(self.path.read_text(encoding="utf-8"), "existing")

    def test_rejects_unsafe_parent_directory(self) -> None:
        os.chmod(self.parent, 0o770)
        with self.assertRaisesRegex(DropboxProvisioningError, "credentials_parent_unsafe"):
            _write_credentials(
                "app-key", "app-secret", "refresh-token", path=self.path, runner=self.runner
            )
        self.assertFalse(self.path.exists())

    def test_rejects_root_runner_account(self) -> None:
        root_runner = SimpleNamespace(pw_uid=0, pw_gid=self.runner.pw_gid)
        with self.assertRaisesRegex(DropboxProvisioningError, "runner_account_invalid"):
            _write_credentials(
                "app-key", "app-secret", "refresh-token", path=self.path, runner=root_runner
            )
        self.assertFalse(self.path.exists())

    def test_rejects_whitespace_padded_secrets(self) -> None:
        with self.assertRaisesRegex(DropboxProvisioningError, "credentials_input_invalid"):
            _write_credentials(
                "app-key", " app-secret", "refresh-token", path=self.path, runner=self.runner
            )
        self.assertFalse(self.path.exists())

    def test_cli_rejects_non_root_before_prompting(self) -> None:
        prompt = unittest.mock.Mock()
        errors = []
        with patch("hostvds_monitor.dropbox_provisioning.os.geteuid", return_value=1000):
            result = main(
                argv=[],
                input_fn=prompt,
                secret_input=prompt,
                error_output=errors.append,
                stdin_is_tty=True,
                stdout_is_tty=True,
            )
        self.assertEqual(result, 2)
        prompt.assert_not_called()
        self.assertEqual(errors, ["Error: provisioning_requires_root"])

    def test_cli_requires_interactive_terminal_before_prompting(self) -> None:
        prompt = unittest.mock.Mock()
        errors = []
        with patch("hostvds_monitor.dropbox_provisioning.os.geteuid", return_value=0):
            result = main(
                argv=[],
                input_fn=prompt,
                secret_input=prompt,
                error_output=errors.append,
                stdin_is_tty=False,
                stdout_is_tty=False,
            )
        self.assertEqual(result, 2)
        prompt.assert_not_called()
        self.assertEqual(errors, ["Error: interactive_terminal_required"])


if __name__ == "__main__":
    unittest.main()
