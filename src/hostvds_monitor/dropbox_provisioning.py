"""Interactive, one-time Dropbox OAuth provisioning for the protected runner.

This command is intentionally separate from both monitoring CLIs. It must be
run from a trusted interactive root shell to create a dc-agent-owned credential
file in the root-managed configuration directory. It never prints secrets,
accepts secrets in command-line arguments, or performs monitoring API calls.
"""
from __future__ import annotations

import base64
import getpass
import json
import os
import pwd
import stat
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, Callable

_CREDENTIAL_PATH = Path("/etc/hostvds-monitor/dropbox-credentials.json")
_RUNNER_USERNAME = "dc-agent"
_AUTHORIZATION_ENDPOINT = "https://www.dropbox.com/oauth2/authorize"
_TOKEN_ENDPOINT = "https://api.dropbox.com/oauth2/token"
_REQUIRED_SCOPES = ("account_info.read", "files.metadata.read")
_MAX_RESPONSE_BYTES = 64 * 1024
_MAX_CREDENTIAL_BYTES = 16 * 1024
_HTTP_TIMEOUT_SECONDS = 30


class _NoRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Do not forward OAuth Basic credentials through an HTTP redirect."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _open_token_request(request: urllib.request.Request, *, timeout: int):
    opener = urllib.request.build_opener(_NoRedirectHandler())
    return opener.open(request, timeout=timeout)


class DropboxProvisioningError(RuntimeError):
    """Stable provisioning error that never retains secret values."""


def _authorization_url(app_key: str) -> str:
    """Build the no-redirect, offline authorization URL."""
    query = urllib.parse.urlencode(
        {
            "client_id": app_key,
            "response_type": "code",
            "token_access_type": "offline",
            "scope": " ".join(_REQUIRED_SCOPES),
        }
    )
    return f"{_AUTHORIZATION_ENDPOINT}?{query}"


def _exchange_authorization_code(
    app_key: str,
    app_secret: str,
    authorization_code: str,
    *,
    urlopen: Callable[..., Any] | None = None,
) -> str:
    """Exchange one authorization code and return only its refresh token."""
    if any(
        not isinstance(value, str)
        or not value
        or value != value.strip()
        or len(value) > 8192
        for value in (app_key, app_secret, authorization_code)
    ):
        raise DropboxProvisioningError("oauth_input_invalid")

    basic = base64.b64encode(f"{app_key}:{app_secret}".encode("utf-8")).decode("ascii")
    body = urllib.parse.urlencode(
        {"grant_type": "authorization_code", "code": authorization_code}
    ).encode("ascii")
    request = urllib.request.Request(
        _TOKEN_ENDPOINT,
        data=body,
        headers={
            "Authorization": f"Basic {basic}",
            "Content-Type": "application/x-www-form-urlencoded",
            "Accept": "application/json",
        },
        method="POST",
    )
    try:
        transport = urlopen or _open_token_request
        with transport(request, timeout=_HTTP_TIMEOUT_SECONDS) as response:
            status = getattr(response, "status", None)
            if status != 200:
                raise DropboxProvisioningError("oauth_exchange_failed")
            raw = response.read(_MAX_RESPONSE_BYTES + 1)
        if len(raw) > _MAX_RESPONSE_BYTES:
            raise DropboxProvisioningError("oauth_response_invalid")
        payload = json.loads(raw.decode("utf-8"))
    except DropboxProvisioningError:
        raise
    except (urllib.error.URLError, urllib.error.HTTPError, TimeoutError, OSError):
        raise DropboxProvisioningError("oauth_exchange_failed") from None
    except (UnicodeError, json.JSONDecodeError, RecursionError, ValueError, TypeError):
        raise DropboxProvisioningError("oauth_response_invalid") from None

    if not isinstance(payload, dict):
        raise DropboxProvisioningError("oauth_response_invalid")
    refresh_token = payload.get("refresh_token")
    if (
        not isinstance(refresh_token, str)
        or not refresh_token
        or refresh_token != refresh_token.strip()
        or len(refresh_token) > 8192
    ):
        raise DropboxProvisioningError("oauth_refresh_token_missing")
    return refresh_token


def _open_parent_directory(path: Path, runner_gid: int) -> int:
    """Open the configured parent without following any path-component symlink."""
    if not path.is_absolute() or path.name in ("", ".", "..") or ".." in path.parts:
        raise DropboxProvisioningError("credentials_path_invalid")
    if not all(hasattr(os, name) for name in ("O_NOFOLLOW", "O_DIRECTORY")):
        raise DropboxProvisioningError("credentials_platform_unsupported")
    supported_dir_fd = getattr(os, "supports_dir_fd", set())
    if os.open not in supported_dir_fd or os.stat not in supported_dir_fd:
        raise DropboxProvisioningError("credentials_platform_unsupported")

    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    flags |= getattr(os, "O_CLOEXEC", 0)
    try:
        fd = os.open(path.anchor, flags)
    except OSError:
        raise DropboxProvisioningError("credentials_parent_unavailable") from None
    try:
        for component in path.parent.parts[1:]:
            next_fd = os.open(component, flags, dir_fd=fd)
            os.close(fd)
            fd = next_fd
        info = os.fstat(fd)
        mode = stat.S_IMODE(info.st_mode)
        if (
            not stat.S_ISDIR(info.st_mode)
            or info.st_uid not in (0, os.geteuid())
            or info.st_gid != runner_gid
            or mode != 0o750
        ):
            raise DropboxProvisioningError("credentials_parent_unsafe")
        return fd
    except DropboxProvisioningError:
        os.close(fd)
        raise
    except OSError:
        os.close(fd)
        raise DropboxProvisioningError("credentials_parent_unavailable") from None


def _check_destination(path: Path, runner_gid: int) -> None:
    parent_fd = _open_parent_directory(path, runner_gid)
    try:
        try:
            os.stat(path.name, dir_fd=parent_fd, follow_symlinks=False)
        except FileNotFoundError:
            return
        except OSError:
            raise DropboxProvisioningError("credentials_destination_unavailable") from None
        raise DropboxProvisioningError("credentials_file_already_exists")
    finally:
        os.close(parent_fd)


def _write_credentials(
    app_key: str,
    app_secret: str,
    refresh_token: str,
    *,
    path: Path = _CREDENTIAL_PATH,
    runner: Any | None = None,
) -> None:
    """Create the credential file once, with exact owner/mode and no overwrite."""
    if runner is None:
        try:
            runner = pwd.getpwnam(_RUNNER_USERNAME)
        except KeyError:
            raise DropboxProvisioningError("runner_account_unavailable") from None
    if runner.pw_uid == 0:
        raise DropboxProvisioningError("runner_account_invalid")
    if not all(
        isinstance(value, str) and value and value == value.strip()
        for value in (app_key, app_secret, refresh_token)
    ):
        raise DropboxProvisioningError("credentials_input_invalid")

    parent_fd = _open_parent_directory(path, runner.pw_gid)
    fd = None
    created = False
    payload = bytearray()
    try:
        try:
            fd = os.open(
                path.name,
                os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW
                | getattr(os, "O_CLOEXEC", 0),
                0o600,
                dir_fd=parent_fd,
            )
            created = True
        except FileExistsError:
            raise DropboxProvisioningError("credentials_file_already_exists") from None
        except OSError:
            raise DropboxProvisioningError("credentials_file_create_failed") from None

        payload.extend(
            json.dumps(
                {
                    "app_key": app_key,
                    "app_secret": app_secret,
                    "refresh_token": refresh_token,
                },
                ensure_ascii=True,
                separators=(",", ":"),
            ).encode("utf-8")
        )
        if len(payload) > _MAX_CREDENTIAL_BYTES:
            raise DropboxProvisioningError("credentials_input_invalid")

        # Root performs provisioning; the long-lived runner receives read-only
        # ownership of this file. The protected parent remains root-managed.
        os.fchown(fd, runner.pw_uid, runner.pw_gid)
        os.fchmod(fd, 0o600)
        view = memoryview(payload)
        while view:
            written = os.write(fd, view)
            if written <= 0:
                raise DropboxProvisioningError("credentials_file_write_failed")
            view = view[written:]
        os.fsync(fd)

        info = os.fstat(fd)
        if (
            not stat.S_ISREG(info.st_mode)
            or info.st_nlink != 1
            or info.st_uid != runner.pw_uid
            or info.st_gid != runner.pw_gid
            or stat.S_IMODE(info.st_mode) != 0o600
        ):
            raise DropboxProvisioningError("credentials_file_verification_failed")
        os.fsync(parent_fd)
    except DropboxProvisioningError:
        if created:
            try:
                os.unlink(path.name, dir_fd=parent_fd)
                os.fsync(parent_fd)
            except OSError:
                pass
        raise
    except OSError:
        if created:
            try:
                os.unlink(path.name, dir_fd=parent_fd)
                os.fsync(parent_fd)
            except OSError:
                pass
        raise DropboxProvisioningError("credentials_file_write_failed") from None
    finally:
        for index in range(len(payload)):
            payload[index] = 0
        if fd is not None:
            os.close(fd)
        os.close(parent_fd)


def main(
    argv: list[str] | None = None,
    *,
    input_fn: Callable[[str], str] = input,
    secret_input: Callable[[str], str] = getpass.getpass,
    urlopen: Callable[..., Any] | None = None,
    output: Callable[[str], Any] = print,
    error_output: Callable[[str], Any] = lambda message: print(message, file=sys.stderr),
    stdin_is_tty: bool | None = None,
    stdout_is_tty: bool | None = None,
) -> int:
    """Run the interactive provisioning flow; no arguments or secret flags exist."""
    args = list(sys.argv[1:] if argv is None else argv)
    if args:
        error_output("Error: arguments_not_supported")
        return 2
    if os.geteuid() != 0:
        error_output("Error: provisioning_requires_root")
        return 2
    if stdin_is_tty is None:
        stdin_is_tty = sys.stdin.isatty()
    if stdout_is_tty is None:
        stdout_is_tty = sys.stdout.isatty()
    if not stdin_is_tty or not stdout_is_tty:
        error_output("Error: interactive_terminal_required")
        return 2

    try:
        runner = pwd.getpwnam(_RUNNER_USERNAME)
        if runner.pw_uid == 0:
            raise DropboxProvisioningError("runner_account_invalid")
        _check_destination(_CREDENTIAL_PATH, runner.pw_gid)
        app_key = input_fn("Dropbox App key: ")
        app_secret = secret_input("Dropbox App secret (input hidden): ")
        if (
            not isinstance(app_key, str)
            or not app_key
            or app_key != app_key.strip()
            or not isinstance(app_secret, str)
            or not app_secret
            or app_secret != app_secret.strip()
        ):
            raise DropboxProvisioningError("oauth_input_invalid")

        output(
            "Before continuing, independently verify the approved Dropbox "
            "account, the exact /TempFile.org folder identity and location, "
            "and the approved Dropbox app access type. Do not assume a personal "
            "account, App Folder, or Full Dropbox access."
        )
        approval = input_fn(
            "Type exactly 'CONFIRM DROPBOX ACCOUNT, FOLDER AND ACCESS TYPE' "
            "only if all three details are verified and approved: "
        )
        if approval != "CONFIRM DROPBOX ACCOUNT, FOLDER AND ACCESS TYPE":
            raise DropboxProvisioningError("dropbox_scope_not_confirmed")

        url = _authorization_url(app_key)
        output("Open this Dropbox authorization URL in your browser:")
        output(url)
        output(
            "The requested OAuth scopes are read-only metadata and account info. "
            "Review the Dropbox consent screen and stop if the app identity, "
            "account, or access scope differs from the separately approved setup."
        )
        authorization_code = secret_input("Dropbox authorization code (input hidden): ")
        refresh_token = _exchange_authorization_code(
            app_key, app_secret, authorization_code, urlopen=urlopen
        )
        _write_credentials(
            app_key, app_secret, refresh_token, path=_CREDENTIAL_PATH, runner=runner
        )
        output(
            "Credentials saved and verified: "
            f"{_CREDENTIAL_PATH} (owner {_RUNNER_USERNAME}, mode 0600)."
        )
        output("No folder scan or monitoring run was performed.")
        return 0
    except DropboxProvisioningError as exc:
        error_output(f"Error: {exc}")
        return 2
    except (KeyError, OSError):
        error_output("Error: provisioning_preflight_failed")
        return 2
    except Exception:
        # Never display unexpected exceptions: HTTP/client failures may contain
        # sensitive values. The user receives only a stable generic error.
        error_output("Error: provisioning_failed")
        return 2
