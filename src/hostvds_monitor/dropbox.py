"""Read-only Dropbox metadata adapter contract and cursor traversal.

The adapter consumes a deliberately small client/page interface. A future
SDK wrapper may translate Dropbox SDK objects into these immutable records.
This module performs no OAuth, network setup, downloads, or filesystem writes.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Protocol, Sequence


DROPBOX_TARGET_ID = "dropbox-tempfile-org"
DROPBOX_TARGET_PATH = "/TempFile.org"
DROPBOX_THRESHOLD_BYTES = 100_000_000
_MAX_PAGINATION_PAGES = 10_000

_ERROR_CODES = {
    "permission_denied",
    "target_not_found",
    "authorization_expired",
    "rate_limited",
    "api_unavailable",
    "cursor_invalid",
    "pagination_limit_exceeded",
    "unsupported_mount",
    "invalid_response",
}


@dataclass(frozen=True)
class DropboxEntry:
    """Normalized metadata for one entry returned by list_folder."""

    name: str
    kind: str  # "file", "folder", or "deleted"
    size: int | None = None
    is_mount: bool = False


@dataclass(frozen=True)
class DropboxPage:
    """One complete page from list_folder or list_folder/continue."""

    entries: Sequence[DropboxEntry]
    cursor: str
    has_more: bool


class DropboxClient(Protocol):
    """Minimal read-only client surface required by the adapter."""

    def list_folder(self, path: str, *, recursive: bool) -> DropboxPage:
        ...

    def list_folder_continue(self, cursor: str) -> DropboxPage:
        ...


class DropboxAPIError(Exception):
    """Sanitized, stable provider error category; never stores API payloads."""

    def __init__(self, error_code: str):
        if error_code not in _ERROR_CODES:
            error_code = "api_unavailable"
        self.error_code = error_code
        super().__init__(error_code)


@dataclass(frozen=True)
class DropboxMeasurementResult:
    provider: str
    target_id: str
    target_label: str
    status: str
    measured_at_utc: str
    total_bytes: int | None
    files_count: int | None
    directories_count: int | None
    skipped_symlinks: int | None
    threshold_bytes: int
    threshold_exceeded: bool | None
    error_code: str | None
    details: str


def _now_utc() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def _failed(code: str, details: str) -> DropboxMeasurementResult:
    return DropboxMeasurementResult(
        provider="dropbox",
        target_id=DROPBOX_TARGET_ID,
        target_label=DROPBOX_TARGET_PATH,
        status="incomplete" if code in {"rate_limited", "api_unavailable", "cursor_invalid", "pagination_limit_exceeded"} else "failed",
        measured_at_utc=_now_utc(),
        total_bytes=None,
        files_count=None,
        directories_count=None,
        skipped_symlinks=None,
        threshold_bytes=DROPBOX_THRESHOLD_BYTES,
        threshold_exceeded=None,
        error_code=code,
        details=details,
    )


def measure_dropbox_folder(client: DropboxClient) -> DropboxMeasurementResult:
    """Measure only /TempFile.org using metadata and every cursor page.

    The client is injected by the caller. The method never downloads content,
    follows mounts, retries requests, or exposes raw provider exceptions.
    """
    try:
        page = client.list_folder(DROPBOX_TARGET_PATH, recursive=True)
        total_bytes = 0
        files_count = 0
        directories_count = 0
        seen_cursors = set()
        pages_processed = 0

        while True:
            pages_processed += 1
            if not isinstance(page, DropboxPage) or not isinstance(page.entries, (list, tuple)):
                return _failed("invalid_response", "Dropbox returned an invalid metadata page.")

            for entry in page.entries:
                if not isinstance(entry, DropboxEntry):
                    return _failed("invalid_response", "Dropbox returned an invalid metadata entry.")
                if entry.kind == "deleted":
                    continue
                if entry.is_mount:
                    return _failed("unsupported_mount", "The target contains a mounted or shared-folder boundary.")
                if entry.kind == "folder":
                    directories_count += 1
                    continue
                if entry.kind != "file" or type(entry.size) is not int or entry.size < 0:
                    return _failed("invalid_response", "Dropbox returned invalid file metadata.")
                total_bytes += entry.size
                files_count += 1

            if page.has_more is False:
                break
            if pages_processed >= _MAX_PAGINATION_PAGES:
                return _failed("pagination_limit_exceeded", "Dropbox pagination exceeded the configured safety limit.")
            if page.has_more is not True or not isinstance(page.cursor, str) or not page.cursor:
                return _failed("invalid_response", "Dropbox pagination metadata is incomplete.")
            if page.cursor in seen_cursors:
                return _failed("cursor_invalid", "Dropbox pagination returned a repeated cursor.")
            seen_cursors.add(page.cursor)
            page = client.list_folder_continue(page.cursor)

        return DropboxMeasurementResult(
            provider="dropbox",
            target_id=DROPBOX_TARGET_ID,
            target_label=DROPBOX_TARGET_PATH,
            status="success",
            measured_at_utc=_now_utc(),
            total_bytes=total_bytes,
            files_count=files_count,
            directories_count=directories_count,
            skipped_symlinks=0,
            threshold_bytes=DROPBOX_THRESHOLD_BYTES,
            threshold_exceeded=total_bytes > DROPBOX_THRESHOLD_BYTES,
            error_code=None,
            details="Metadata-only recursive listing completed.",
        )
    except DropboxAPIError as exc:
        return _failed(exc.error_code, "Dropbox metadata listing did not complete.")
    except Exception:
        return _failed("api_unavailable", "Dropbox metadata listing did not complete.")
