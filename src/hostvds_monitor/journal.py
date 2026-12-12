"""Append-only JSONL persistence for sanitized task-run results.

The caller chooses a trusted journal location. This module never creates parent
directories, follows a journal symlink, truncates an existing file, or stores
free-form adapter details.
"""
from __future__ import annotations

import json
import os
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


def _valid_timestamp(value: Any) -> bool:
    if not isinstance(value, str) or not value:
        return False
    try:
        datetime.fromisoformat(value.replace("Z", "+00:00"))
        return value.endswith("Z")
    except ValueError:
        return False


def sanitize_run_record(record: Mapping[str, Any]) -> dict[str, Any]:
    """Validate a run and retain only the documented, non-free-form fields."""
    if not isinstance(record, Mapping) or set(record) != _RUN_KEYS:
        raise ValueError("run record has an invalid shape")
    if not isinstance(record["task_id"], str) or not record["task_id"] or len(record["task_id"]) > 128:
        raise ValueError("invalid task_id")
    if record["status"] not in _STATUSES:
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
        if clean.get("status") not in _TARGET_STATUSES:
            raise ValueError("invalid target status")
        for key in ("provider", "target_id", "target_label", "error_code"):
            value = clean.get(key)
            if value is not None and (not isinstance(value, str) or len(value) > 256):
                raise ValueError(f"invalid {key}")
        for key in ("total_bytes", "files_count", "directories_count", "skipped_symlinks", "threshold_bytes"):
            value = clean.get(key)
            if value is not None and (type(value) is not int or value < 0):
                raise ValueError(f"invalid {key}")
        if clean.get("threshold_exceeded") not in (True, False, None):
            raise ValueError("invalid threshold_exceeded")
        if clean["status"] != "success":
            clean["total_bytes"] = None
            clean["threshold_exceeded"] = None
        measured_at = clean.get("measured_at_utc")
        if measured_at is not None and not _valid_timestamp(measured_at):
            raise ValueError("invalid measured_at_utc")
        clean_targets.append(clean)
    return {
        "task_id": record["task_id"],
        "status": record["status"],
        "started_at_utc": record["started_at_utc"],
        "finished_at_utc": record["finished_at_utc"],
        "target_results": clean_targets,
    }


def append_run_record(journal_path: str | os.PathLike[str], record: Mapping[str, Any]) -> None:
    """Append one sanitized JSON object as a single JSONL line; never overwrite."""
    clean = sanitize_run_record(record)
    line = (json.dumps(clean, ensure_ascii=False, separators=(",", ":"), allow_nan=False) + "\n").encode("utf-8")
    if len(line) > 65536:
        raise ValueError("journal record exceeds 64 KiB")
    path = Path(journal_path)
    flags = os.O_WRONLY | os.O_APPEND | os.O_CREAT
    flags |= getattr(os, "O_NOFOLLOW", 0)
    fd = os.open(path, flags, 0o600)
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise ValueError("journal target must be a regular file")
        os.fchmod(fd, 0o600)
        written = os.write(fd, line)
        if written != len(line):
            raise OSError("incomplete journal append")
        os.fsync(fd)
    finally:
        os.close(fd)
