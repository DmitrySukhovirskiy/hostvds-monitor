"""Fixed-scope, read-only adapter for the approved VPS directory."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

from .measure import DirectoryMeasurementError, DirectorySize, measure_directory_size

VPS_TARGET = Path("/srv/temp-convert")
VPS_TARGET_ID = "vps-temp-convert"
VPS_THRESHOLD_BYTES = 100_000_000


@dataclass(frozen=True)
class VPSMeasurementResult:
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


def _find_os_error(error: BaseException) -> OSError | None:
    """Find an underlying OSError without exposing its message to callers."""
    seen: set[int] = set()
    current: BaseException | None = error
    while current is not None and id(current) not in seen:
        seen.add(id(current))
        if isinstance(current, OSError):
            return current
        current = current.__cause__ or current.__context__
    return None


def _error_code(error: BaseException) -> tuple[str, str]:
    cause = _find_os_error(error)
    if isinstance(cause, PermissionError):
        return "permission_denied", "The service account cannot read or traverse the approved directory."
    if isinstance(cause, FileNotFoundError):
        return "target_not_found", "The approved directory does not exist or is unavailable."
    if isinstance(cause, NotADirectoryError):
        return "invalid_target", "The approved target is not a directory."
    return "measurement_failed", "The approved directory could not be measured safely."


def measure_vps_directory(
    *,
    measure_fn: Callable[..., DirectorySize] | None = None,
) -> VPSMeasurementResult:
    """Measure only /srv/temp-convert; never accepts a caller-supplied path.

    measure_fn exists for synthetic unit tests. Production callers should
    omit it so the hardened local directory walker is used.
    """
    measured_at = datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")
    measure = measure_fn or measure_directory_size

    try:
        measured = measure(VPS_TARGET, allowed_root=VPS_TARGET.parent)
    except (DirectoryMeasurementError, OSError) as exc:
        error_code, details = _error_code(exc)
        return VPSMeasurementResult(
            provider="vps",
            target_id=VPS_TARGET_ID,
            target_label=str(VPS_TARGET) + "/",
            status="failed",
            measured_at_utc=measured_at,
            total_bytes=None,
            files_count=None,
            directories_count=None,
            skipped_symlinks=None,
            threshold_bytes=VPS_THRESHOLD_BYTES,
            threshold_exceeded=None,
            error_code=error_code,
            details=details,
        )

    return VPSMeasurementResult(
        provider="vps",
        target_id=VPS_TARGET_ID,
        target_label=str(VPS_TARGET) + "/",
        status="success",
        measured_at_utc=measured_at,
        total_bytes=measured.total_bytes,
        files_count=measured.files_count,
        directories_count=measured.directories_count,
        skipped_symlinks=measured.skipped_symlinks,
        threshold_bytes=VPS_THRESHOLD_BYTES,
        threshold_exceeded=measured.total_bytes > VPS_THRESHOLD_BYTES,
        error_code=None,
        details="Measurement completed using the read-only local directory walker.",
    )
