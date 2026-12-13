"""Strict validation for the approved example task registry.

This module validates configuration only. It does not execute tasks or access
VPS, Dropbox, the network, or the local filesystem beyond reading a JSON file.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any


class ConfigError(ValueError):
    """Raised when a task registry violates the project's safety contract."""


_TOP_LEVEL_KEYS = {"schema_version", "max_active_tasks", "execution_mode", "tasks"}
_TASK_KEYS = {
    "task_id", "name", "enabled", "frequency", "operation", "check_type",
    "targets", "on_threshold_exceeded", "allow_delete", "allow_move",
    "allow_modify",
}
_TARGET_KEYS = {"target_id", "provider", "path", "threshold_bytes"}
_ALLOWED_TARGETS = {
    ("vps", "/srv/temp-convert/"),
    ("dropbox", "/TempFile.org"),
}


def _reject_duplicate_json_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    """Build one JSON object while rejecting ambiguous repeated member names."""
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ConfigError("duplicate JSON object key")
        result[key] = value
    return result


def _require_exact_keys(value: dict[str, Any], expected: set[str], where: str) -> None:
    missing = expected - value.keys()
    unknown = value.keys() - expected
    if missing or unknown:
        details = []
        if missing:
            details.append(f"missing keys: {', '.join(sorted(missing))}")
        if unknown:
            details.append(f"unknown keys: {', '.join(sorted(unknown))}")
        raise ConfigError(f"{where}: " + "; ".join(details))


def validate_task_registry(data: Any) -> dict[str, Any]:
    """Validate a registry and return the original mapping unchanged.

    Only the explicitly approved initial task and its two target locations are
    accepted. Unknown fields and target paths fail closed.
    """
    if not isinstance(data, dict):
        raise ConfigError("registry must be a JSON object")
    _require_exact_keys(data, _TOP_LEVEL_KEYS, "registry")

    if type(data["schema_version"]) is not int or data["schema_version"] != 1:
        raise ConfigError("schema_version must be integer 1")
    limit = data["max_active_tasks"]
    if type(limit) is not int or not 1 <= limit <= 3:
        raise ConfigError("max_active_tasks must be an integer from 1 to 3")
    if data["execution_mode"] != "manual_review_required":
        raise ConfigError("execution_mode must be 'manual_review_required'")
    tasks = data["tasks"]
    if not isinstance(tasks, list):
        raise ConfigError("tasks must be an array")

    seen_task_ids: set[str] = set()
    active_count = 0
    for index, task in enumerate(tasks):
        where = f"tasks[{index}]"
        if not isinstance(task, dict):
            raise ConfigError(f"{where} must be an object")
        _require_exact_keys(task, _TASK_KEYS, where)

        task_id = task["task_id"]
        if not isinstance(task_id, str) or not task_id.strip():
            raise ConfigError(f"{where}.task_id must be a non-empty string")
        if task_id in seen_task_ids:
            raise ConfigError(f"duplicate task_id: {task_id}")
        seen_task_ids.add(task_id)
        if not isinstance(task["name"], str) or not task["name"].strip():
            raise ConfigError(f"{where}.name must be a non-empty string")
        if type(task["enabled"]) is not bool:
            raise ConfigError(f"{where}.enabled must be a boolean")
        active_count += int(task["enabled"])

        if task["frequency"] != "daily":
            raise ConfigError(f"{where}.frequency must be 'daily'")
        if task["operation"] != "read_only":
            raise ConfigError(f"{where}.operation must be 'read_only'")
        if task["check_type"] != "directory_size":
            raise ConfigError(f"{where}.check_type must be 'directory_size'")
        if task["on_threshold_exceeded"] != "report_only":
            raise ConfigError(f"{where}.on_threshold_exceeded must be 'report_only'")
        for flag in ("allow_delete", "allow_move", "allow_modify"):
            if type(task[flag]) is not bool or task[flag] is not False:
                raise ConfigError(f"{where}.{flag} must be false")

        targets = task["targets"]
        if not isinstance(targets, list) or not targets:
            raise ConfigError(f"{where}.targets must be a non-empty array")
        seen_target_ids: set[str] = set()
        seen_target_locations: set[tuple[str, str]] = set()
        for target_index, target in enumerate(targets):
            target_where = f"{where}.targets[{target_index}]"
            if not isinstance(target, dict):
                raise ConfigError(f"{target_where} must be an object")
            _require_exact_keys(target, _TARGET_KEYS, target_where)
            target_id = target["target_id"]
            if not isinstance(target_id, str) or not target_id.strip():
                raise ConfigError(f"{target_where}.target_id must be a non-empty string")
            if target_id in seen_target_ids:
                raise ConfigError(f"duplicate target_id in {where}: {target_id}")
            seen_target_ids.add(target_id)

            provider, path = target["provider"], target["path"]
            if not isinstance(provider, str) or not isinstance(path, str):
                raise ConfigError(f"{target_where}.provider and path must be strings")
            location = (provider, path)
            if location not in _ALLOWED_TARGETS:
                raise ConfigError(f"{target_where}: provider/path pair is not approved")
            if location in seen_target_locations:
                raise ConfigError(f"{target_where}: duplicate provider/path target")
            seen_target_locations.add(location)

            threshold = target["threshold_bytes"]
            if type(threshold) is not int or threshold <= 0:
                raise ConfigError(f"{target_where}.threshold_bytes must be a positive integer")

    if active_count > limit:
        raise ConfigError(f"active task count {active_count} exceeds configured limit {limit}")
    return data


def load_task_registry(path: str | Path) -> dict[str, Any]:
    """Read and validate a UTF-8 JSON registry from the supplied local path."""
    try:
        with Path(path).open("r", encoding="utf-8") as handle:
            data = json.load(handle, object_pairs_hook=_reject_duplicate_json_keys)
    except ConfigError:
        raise
    except RecursionError as exc:
        raise ConfigError("JSON registry nesting exceeds the parser limit") from exc
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise ConfigError(f"cannot read valid UTF-8 JSON registry: {exc}") from exc
    return validate_task_registry(data)
