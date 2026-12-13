"""Secure, explicit loading of Dropbox app credentials and SDK client creation.

No credentials are read at import time. Callers must provide an absolute file
path; this module never creates files, changes permissions, performs OAuth, or
makes Dropbox API requests.
"""
from __future__ import annotations

import json
import os
import stat
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable


_MAX_CREDENTIAL_FILE_BYTES = 16 * 1024
_REQUIRED_KEYS = frozenset({"app_key", "app_secret", "refresh_token"})


class DropboxCredentialError(ValueError):
    """Stable credential error that never retains secret values or OS details."""

    def __init__(self, error_code: str) -> None:
        self.error_code = error_code
        super().__init__(error_code)


@dataclass(frozen=True, repr=False)
class DropboxCredentials:
    """Sensitive credentials; repr intentionally omits all field values."""

    app_key: str
    app_secret: str
    refresh_token: str


def _credential_path(value: str | os.PathLike[str]) -> Path:
    try:
        path = Path(value)
    except (TypeError, ValueError):
        raise DropboxCredentialError("credentials_path_invalid") from None
    if (
        not path.is_absolute()
        or path.name in ("", ".", "..")
        or ".." in path.parts
        or not hasattr(os, "O_NOFOLLOW")
        or not hasattr(os, "O_DIRECTORY")
        or os.open not in getattr(os, "supports_dir_fd", set())
        or os.stat not in getattr(os, "supports_dir_fd", set())
    ):
        raise DropboxCredentialError("credentials_path_invalid")
    return path


def _open_parent(path: Path) -> int:
    """Open every ancestor without following symlinks."""
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    flags |= getattr(os, "O_CLOEXEC", 0)
    fd = os.open(path.anchor, flags)
    try:
        for component in path.parent.parts[1:]:
            next_fd = os.open(component, flags, dir_fd=fd)
            os.close(fd)
            fd = next_fd
        info = os.fstat(fd)
        if not stat.S_ISDIR(info.st_mode):
            raise DropboxCredentialError("credentials_parent_invalid")
        # A root-owned, non-writable parent is suitable for a service-owned
        # credential file. A non-root parent must belong to the runner.
        if info.st_mode & 0o022 or info.st_uid not in (0, os.geteuid()):
            raise DropboxCredentialError("credentials_parent_unsafe")
        return fd
    except Exception:
        os.close(fd)
        raise


def _read_private_file(path: Path) -> bytes:
    parent_fd = _open_parent(path)
    fd = None
    try:
        try:
            before = os.stat(path.name, dir_fd=parent_fd, follow_symlinks=False)
        except OSError:
            raise DropboxCredentialError("credentials_file_unavailable") from None
        _validate_file_stat(before)
        flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
        flags |= getattr(os, "O_CLOEXEC", 0)
        try:
            fd = os.open(path.name, flags, dir_fd=parent_fd)
        except OSError:
            raise DropboxCredentialError("credentials_file_unavailable") from None
        info = os.fstat(fd)
        _validate_file_stat(info)
        if info.st_size > _MAX_CREDENTIAL_FILE_BYTES:
            raise DropboxCredentialError("credentials_file_too_large")

        chunks: list[bytes] = []
        total = 0
        while True:
            chunk = os.read(fd, min(4096, _MAX_CREDENTIAL_FILE_BYTES + 1 - total))
            if not chunk:
                break
            chunks.append(chunk)
            total += len(chunk)
            if total > _MAX_CREDENTIAL_FILE_BYTES:
                raise DropboxCredentialError("credentials_file_too_large")
        return b"".join(chunks)
    finally:
        if fd is not None:
            os.close(fd)
        os.close(parent_fd)


def _validate_file_stat(info: os.stat_result) -> None:
    if (
        not stat.S_ISREG(info.st_mode)
        or info.st_nlink != 1
        or info.st_uid != os.geteuid()
        or stat.S_IMODE(info.st_mode) not in (0o400, 0o600)
    ):
        raise DropboxCredentialError("credentials_file_unsafe")


def _reject_duplicate_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate key")
        result[key] = value
    return result


def load_dropbox_credentials(
    credentials_path: str | os.PathLike[str],
) -> DropboxCredentials:
    """Read one private JSON credential file without following symlinks.

    The file must be owned by the effective user, mode 0600 or stricter, a
    single-link regular file, and no larger than 16 KiB. Parent components
    must be real directories; the immediate parent cannot be group/other
    writable and must be owned by root or the effective user.
    """
    path = _credential_path(credentials_path)
    try:
        raw = _read_private_file(path)
        payload = json.loads(raw.decode("utf-8"), object_pairs_hook=_reject_duplicate_keys)
    except DropboxCredentialError:
        raise
    except OSError:
        raise DropboxCredentialError("credentials_file_unavailable") from None
    except (UnicodeError, json.JSONDecodeError, RecursionError, ValueError):
        raise DropboxCredentialError("credentials_file_invalid") from None
    if not isinstance(payload, dict) or set(payload) != _REQUIRED_KEYS:
        raise DropboxCredentialError("credentials_file_invalid")
    values = [payload[key] for key in ("app_key", "app_secret", "refresh_token")]
    if any(not isinstance(value, str) or not value or value != value.strip() for value in values):
        raise DropboxCredentialError("credentials_file_invalid")
    if any(len(value) > 8192 for value in values):
        raise DropboxCredentialError("credentials_file_invalid")
    return DropboxCredentials(
        app_key=payload["app_key"],
        app_secret=payload["app_secret"],
        refresh_token=payload["refresh_token"],
    )


def create_dropbox_sdk_client(
    credentials_path: str | os.PathLike[str],
    *,
    client_factory: Callable[..., Any] | None = None,
) -> Any:
    """Construct an SDK client from explicit credentials; performs no API call.

    client_factory is provided for synthetic tests and controlled composition.
    Production callers may omit it to use the official Dropbox SDK class.
    """
    credentials = load_dropbox_credentials(credentials_path)
    if client_factory is None:
        try:
            from dropbox import Dropbox
        except ImportError:
            raise DropboxCredentialError("dropbox_sdk_unavailable") from None
        client_factory = Dropbox
    try:
        return client_factory(
            oauth2_refresh_token=credentials.refresh_token,
            app_key=credentials.app_key,
            app_secret=credentials.app_secret,
        )
    except Exception:
        raise DropboxCredentialError("dropbox_client_initialization_failed") from None
