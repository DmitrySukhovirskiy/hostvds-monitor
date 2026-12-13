"""Append-only JSONL persistence for sanitized task-run results.

The caller chooses a trusted journal location. This module never creates parent
directories, follows a journal symlink, truncates an existing file, or stores
free-form adapter details. Parent directories are opened component-by-component
with no-follow semantics; the final file is opened relative to that directory
descriptor to avoid path-component substitution during the append.
"""
from __future__ import annotations

import fcntl
import json
import os
import re
import stat
from datetime import datetime
from pathlib import Path
from typing import Any, Mapping

_RUN_KEYS = {"task_id", "status", "started_at_utc", "finished_at_utc", "target_results"}
_TARGET_KEYS = {
    "provider", "target_id", "target_label", "status", "measured_at_utc",
    "total_bytes", "files_count", "directories_count", "skipped_symlinks",
    "threshold_bytes", "threshold_exceeded", "error_code",
}
_STATUSES = {"success", "failed", "skipped", "interrupted"}
_TARGET_STATUSES = {"success", "failed", "incomplete", "skipped"}


_UTC_TIMESTAMP_PATTERN = re.compile(
    r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(?:\\.[0-9]{1,6})?Z"
)


def _valid_timestamp(value: Any) -> bool:
    if not isinstance(value, str) or _UTC_TIMESTAMP_PATTERN.fullmatch(value) is None:
        return False
    try:
        datetime.fromisoformat(value[:-1] + "+00:00")
        return True
    except ValueError:
        return False


def sanitize_run_record(record: Mapping[str, Any]) -> dict[str, Any]:
    """Validate a run and retain only the documented, non-free-form fields."""
    if not isinstance(record, Mapping) or set(record) != _RUN_KEYS:
        raise ValueError("run record has an invalid shape")
    if not isinstance(record["task_id"], str) or not record["task_id"] or len(record["task_id"]) > 128:
        raise ValueError("invalid task_id")
    if not isinstance(record["status"], str) or record["status"] not in _STATUSES:
        raise ValueError("invalid run status")
    if not _valid_timestamp(record["started_at_utc"]) or not _valid_timestamp(record["finished_at_utc"]):
        raise ValueError("timestamps must be ISO-8601 UTC strings ending in Z")
    targets = record["target_results"]
    if not isinstance(targets, (list, tuple)):
        raise ValueError("target_results must be a list")
    clean_targets = []
    for target in targets:
        if not isinstance(target, Mapping):
            raise ValueError("target result must be an object")
        clean = {key: target.get(key) for key in _TARGET_KEYS if key in target}
        if not isinstance(clean.get("status"), str) or clean["status"] not in _TARGET_STATUSES:
            raise ValueError("invalid target status")
        for key in ("provider", "target_id", "target_label", "error_code"):
            value = clean.get(key)
            if value is not None and (not isinstance(value, str) or len(value) > 256):
                raise ValueError(f"invalid {key}")
        for key in ("total_bytes", "files_count", "directories_count", "skipped_symlinks", "threshold_bytes"):
            value = clean.get(key)
            if value is not None and (type(value) is not int or value < 0):
                raise ValueError(f"invalid {key}")
        if clean.get("threshold_exceeded") is not None and type(clean["threshold_exceeded"]) is not bool:
            raise ValueError("invalid threshold_exceeded")
        if clean["status"] != "success":
            clean["total_bytes"] = None
            clean["threshold_exceeded"] = None
        measured_at = clean.get("measured_at_utc")
        if measured_at is not None and not _valid_timestamp(measured_at):
            raise ValueError("invalid measured_at_utc")
        if clean["status"] == "success":
            if not isinstance(clean.get("provider"), str) or not clean["provider"]:
                raise ValueError("successful target requires provider")
            if not isinstance(clean.get("target_id"), str) or not clean["target_id"]:
                raise ValueError("successful target requires target_id")
            if not _valid_timestamp(measured_at):
                raise ValueError("successful target requires a valid UTC measured_at_utc")
            for key in ("total_bytes", "files_count", "directories_count", "skipped_symlinks"):
                value = clean.get(key)
                if type(value) is not int or value < 0:
                    raise ValueError(f"successful target requires non-negative integer {key}")
            threshold = clean.get("threshold_bytes")
            if type(threshold) is not int or threshold <= 0:
                raise ValueError("successful target requires a positive integer threshold_bytes")
            exceeded = clean.get("threshold_exceeded")
            if type(exceeded) is not bool:
                raise ValueError("successful target requires boolean threshold_exceeded")
            if exceeded is not (clean["total_bytes"] > threshold):
                raise ValueError("successful target threshold_exceeded is inconsistent")
            if clean.get("error_code") is not None:
                raise ValueError("successful target cannot have an error_code")
        clean_targets.append(clean)

    if record["status"] == "success":
        if not clean_targets or any(target["status"] != "success" for target in clean_targets):
            raise ValueError("successful run requires at least one successful result for every target")

    return {
        "task_id": record["task_id"],
        "status": record["status"],
        "started_at_utc": record["started_at_utc"],
        "finished_at_utc": record["finished_at_utc"],
        "target_results": clean_targets,
    }


def _journal_path(path_value: str | os.PathLike[str]) -> Path:
    path = Path(path_value)
    if not path.is_absolute():
        raise ValueError("journal_path_must_be_absolute")
    if ".." in path.parts or path.name in ("", ".", ".."):
        raise ValueError("journal_path_invalid")
    if not hasattr(os, "O_NOFOLLOW") or not hasattr(os, "O_DIRECTORY"):
        raise OSError("secure_journal_open_unsupported")
    if os.open not in getattr(os, "supports_dir_fd", set()) or os.stat not in getattr(os, "supports_dir_fd", set()):
        raise OSError("secure_journal_open_unsupported")
    return path


def _open_parent_directory(path: Path) -> int:
    """Open every parent component without following any symlink."""
    directory_flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    directory_flags |= getattr(os, "O_CLOEXEC", 0)
    fd = os.open(path.anchor, directory_flags)
    try:
        for component in path.parent.parts[1:]:
            next_fd = os.open(component, directory_flags, dir_fd=fd)
            os.close(fd)
            fd = next_fd
        info = os.fstat(fd)
        if not stat.S_ISDIR(info.st_mode):
            raise ValueError("journal_parent_not_directory")
        if info.st_uid != os.geteuid() or info.st_mode & 0o022:
            raise ValueError("journal_parent_not_private")
        return fd
    except Exception:
        os.close(fd)
        raise


def _validate_journal_stat(info: os.stat_result) -> None:
    if not stat.S_ISREG(info.st_mode):
        raise ValueError("journal_target_not_regular")
    if info.st_nlink != 1:
        raise ValueError("journal_hardlink_rejected")
    if info.st_uid != os.geteuid():
        raise ValueError("journal_owner_mismatch")


def _validate_journal_file(fd: int) -> None:
    _validate_journal_stat(os.fstat(fd))


def validate_journal_path(journal_path: str | os.PathLike[str]) -> Path:
    """Validate an explicit absolute journal path without creating anything.

    All ancestor components must be real directories, not symlinks. The
    immediate parent must belong to the effective user and not be group/other
    writable. An existing journal must be an owned, single-link regular file.
    """
    path = _journal_path(journal_path)
    parent_fd = _open_parent_directory(path)
    try:
        try:
            info = os.stat(path.name, dir_fd=parent_fd, follow_symlinks=False)
        except FileNotFoundError:
            return path
        _validate_journal_stat(info)
        flags = os.O_WRONLY | os.O_APPEND | os.O_NOFOLLOW | os.O_NONBLOCK
        flags |= getattr(os, "O_CLOEXEC", 0)
        fd = os.open(path.name, flags, dir_fd=parent_fd)
        try:
            _validate_journal_file(fd)
        finally:
            os.close(fd)
    finally:
        os.close(parent_fd)
    return path


def append_run_record(journal_path: str | os.PathLike[str], record: Mapping[str, Any]) -> None:
    """Append one sanitized JSON object as a single JSONL line; never overwrite."""
    clean = sanitize_run_record(record)
    line = (json.dumps(clean, ensure_ascii=False, separators=(",", ":"), allow_nan=False) + "\n").encode("utf-8")
    if len(line) > 65536:
        raise ValueError("journal record exceeds 64 KiB")

    path = _journal_path(journal_path)
    parent_fd = _open_parent_directory(path)
    fd = None
    try:
        try:
            info = os.stat(path.name, dir_fd=parent_fd, follow_symlinks=False)
        except FileNotFoundError:
            info = None
        if info is not None:
            _validate_journal_stat(info)
        flags = os.O_WRONLY | os.O_APPEND | os.O_CREAT | os.O_NOFOLLOW | os.O_NONBLOCK
        flags |= getattr(os, "O_CLOEXEC", 0)
        fd = os.open(path.name, flags, 0o600, dir_fd=parent_fd)
        _validate_journal_file(fd)
        os.fchmod(fd, 0o600)
        # Serialize cooperating writers so a short write can be completed
        # without another process interleaving bytes into the same JSONL line.
        fcntl.flock(fd, fcntl.LOCK_EX)
        original_size = os.fstat(fd).st_size
        view = memoryview(line)
        try:
            while view:
                written = os.write(fd, view)
                if written <= 0:
                    raise OSError("journal append made no progress")
                view = view[written:]
            os.fsync(fd)
        except BaseException as append_error:
            # Best-effort rollback keeps a failed append from leaving a
            # truncated JSON fragment at the end of the journal. If rollback
            # itself fails, preserve the original append error and make the
            # uncertain journal state explicit to the caller.
            try:
                os.ftruncate(fd, original_size)
                os.fsync(fd)
            except OSError as rollback_error:
                append_error.add_note(
                    "journal rollback failed; contents may be inconsistent "
                    f"(rollback error: {rollback_error!r})"
                )
            raise
        finally:
            fcntl.flock(fd, fcntl.LOCK_UN)
    finally:
        if fd is not None:
            os.close(fd)
        os.close(parent_fd)
