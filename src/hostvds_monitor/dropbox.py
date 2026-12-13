"""Read-only Dropbox metadata adapter contract and cursor traversal.

The adapter consumes a deliberately small client/page interface. This module
performs no OAuth, network setup, downloads, or filesystem writes.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Protocol, Sequence


DROPBOX_TARGET_ID = "dropbox-tempfile-org"
DROPBOX_TARGET_PATH = "/TempFile.org"
_MAX_PAGINATION_PAGES = 10_000

_ERROR_CODES = {
    "permission_denied",
    "target_not_found",
    "authorization_expired",
    "rate_limited",
    "api_unavailable",
    "cursor_invalid",
    "pagination_limit_exceeded",
    "concurrent_change",
    "unsupported_mount",
    "invalid_response",
    "quota_unavailable",
}


@dataclass(frozen=True)
class DropboxEntry:
    """Normalized metadata for one entry returned by list_folder."""

    name: str
    kind: str  # "file", "folder", or "deleted"
    size: int | None = None
    is_mount: bool = False
    path_lower: str | None = None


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


def _failed(code: str, details: str, threshold_bytes: int) -> DropboxMeasurementResult:
    return DropboxMeasurementResult(
        provider="dropbox",
        target_id=DROPBOX_TARGET_ID,
        target_label=DROPBOX_TARGET_PATH,
        status="incomplete" if code in {
            "rate_limited", "api_unavailable", "cursor_invalid",
            "pagination_limit_exceeded", "concurrent_change",
        } else "failed",
        measured_at_utc=_now_utc(),
        total_bytes=None,
        files_count=None,
        directories_count=None,
        skipped_symlinks=None,
        threshold_bytes=threshold_bytes,
        threshold_exceeded=None,
        error_code=code,
        details=details,
    )


def failed_dropbox_measurement(
    error_code: str, *, threshold_bytes: int, details: str
) -> DropboxMeasurementResult:
    """Build a sanitized failure without scanning the target folder."""
    return _failed(error_code, details, threshold_bytes)


def _valid_target_path(path_lower: str | None) -> bool:
    return (
        isinstance(path_lower, str)
        and path_lower.startswith(DROPBOX_TARGET_PATH.lower() + "/")
    )


def _valid_page(page: object) -> bool:
    return (
        isinstance(page, DropboxPage)
        and isinstance(page.entries, (list, tuple))
        and isinstance(page.cursor, str)
        and bool(page.cursor)
        and type(page.has_more) is bool
    )


def measure_dropbox_folder(
    client: DropboxClient, *, threshold_bytes: int
) -> DropboxMeasurementResult:
    """Measure /TempFile.org using metadata and every cursor page.

    Dropbox folder cursors can surface changes after the cursor was issued.
    Since this monitor does not maintain a complete path-indexed mirror, it
    fails closed on deleted or repeated paths and performs a final cursor
    check. The caller supplies the effective per-run threshold; it is never
    persisted.
    """
    if type(threshold_bytes) is not int or threshold_bytes <= 0:
        raise ValueError("threshold_bytes must be a positive integer")
    try:
        page = client.list_folder(DROPBOX_TARGET_PATH, recursive=True)
        total_bytes = 0
        files_count = 0
        directories_count = 0
        seen_paths: set[str] = set()
        seen_cursors: set[str] = set()
        pages_processed = 0

        while True:
            pages_processed += 1
            if not _valid_page(page):
                return _failed(
                    "invalid_response",
                    "Dropbox returned an invalid metadata page.",
                    threshold_bytes,
                )

            for entry in page.entries:
                if not isinstance(entry, DropboxEntry) or not _valid_target_path(entry.path_lower):
                    return _failed(
                        "invalid_response",
                        "Dropbox returned an invalid or out-of-scope metadata path.",
                        threshold_bytes,
                    )
                if entry.path_lower in seen_paths:
                    return _failed(
                        "concurrent_change",
                        "Dropbox folder changed during pagination; retry the measurement.",
                        threshold_bytes,
                    )
                seen_paths.add(entry.path_lower)

                if entry.kind == "deleted":
                    return _failed(
                        "concurrent_change",
                        "Dropbox reported a deletion during pagination; retry the measurement.",
                        threshold_bytes,
                    )
                if entry.is_mount:
                    return _failed(
                        "unsupported_mount",
                        "The target contains a mounted or shared-folder boundary.",
                        threshold_bytes,
                    )
                if entry.kind == "folder":
                    directories_count += 1
                    continue
                if entry.kind != "file" or type(entry.size) is not int or entry.size < 0:
                    return _failed(
                        "invalid_response",
                        "Dropbox returned invalid file metadata.",
                        threshold_bytes,
                    )
                total_bytes += entry.size
                files_count += 1

            if page.has_more is False:
                break
            if pages_processed >= _MAX_PAGINATION_PAGES:
                return _failed(
                    "pagination_limit_exceeded",
                    "Dropbox pagination exceeded the configured safety limit.",
                    threshold_bytes,
                )
            if page.cursor in seen_cursors:
                return _failed(
                    "cursor_invalid",
                    "Dropbox pagination returned a repeated cursor.",
                    threshold_bytes,
                )
            seen_cursors.add(page.cursor)
            page = client.list_folder_continue(page.cursor)

        # The final cursor must advance beyond every cursor already used.
        # A repeated terminal cursor cannot safely delimit the completed scan.
        if page.cursor in seen_cursors:
            return _failed(
                "cursor_invalid",
                "Dropbox pagination returned a repeated terminal cursor.",
                threshold_bytes,
            )

        # The final cursor is also a change pointer. Check that no additions,
        # updates, or deletions appeared after the last enumerated page.
        verification_page = client.list_folder_continue(page.cursor)
        if not _valid_page(verification_page):
            return _failed(
                "invalid_response",
                "Dropbox returned an invalid final cursor verification page.",
                threshold_bytes,
            )
        if verification_page.entries or verification_page.has_more:
            return _failed(
                "concurrent_change",
                "Dropbox folder changed while the measurement was finishing; retry the measurement.",
                threshold_bytes,
            )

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
            threshold_bytes=threshold_bytes,
            threshold_exceeded=total_bytes > threshold_bytes,
            error_code=None,
            details="Metadata-only recursive listing completed with a stable final cursor.",
        )
    except DropboxAPIError as exc:
        return _failed(exc.error_code, "Dropbox metadata listing did not complete.", threshold_bytes)
    except Exception:
        return _failed("api_unavailable", "Dropbox metadata listing did not complete.", threshold_bytes)
