"""Manual, adapter-injected task coordinator.

This module never discovers adapters, reads configuration files, accesses the
network, or performs monitoring by itself. A caller must explicitly supply
provider adapters. Missing adapters are reported as failures, never as zero.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, is_dataclass
from datetime import datetime, timezone
from typing import Any, Callable, Mapping


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


@dataclass(frozen=True)
class TaskRunResult:
    task_id: str
    status: str
    started_at_utc: str
    finished_at_utc: str
    target_results: tuple[dict[str, Any], ...]

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-serializable representation of this run."""
        return asdict(self)


def _failed_target(target: Mapping[str, Any], code: str, details: str) -> dict[str, Any]:
    return {
        "provider": target.get("provider"),
        "target_id": target.get("target_id"),
        "target_label": target.get("path"),
        "status": "failed",
        "measured_at_utc": _utc_now(),
        "total_bytes": None,
        "files_count": None,
        "directories_count": None,
        "skipped_symlinks": None,
        "threshold_bytes": target.get("threshold_bytes"),
        "threshold_exceeded": None,
        "error_code": code,
        "details": details,
    }


def run_task(
    task: Mapping[str, Any],
    *,
    adapters: Mapping[str, Callable[[], Any]] | None = None,
) -> TaskRunResult:
    """Coordinate one already-validated task using explicitly injected adapters.

    The caller is responsible for validating the complete registry first.
    Disabled tasks are skipped without invoking adapters. The function does
    not import or select a production adapter; no adapter is called unless it
    is explicitly supplied by the caller.
    """
    started = _utc_now()
    task_id = str(task.get("task_id", "unknown"))

    if task.get("enabled") is not True:
        return TaskRunResult(task_id, "skipped", started, _utc_now(), ())

    if task.get("operation") != "read_only" or task.get("check_type") != "directory_size":
        return TaskRunResult(task_id, "failed", started, _utc_now(), ())

    targets = task.get("targets")
    if not isinstance(targets, list) or not targets:
        return TaskRunResult(task_id, "failed", started, _utc_now(), ())

    configured_adapters = adapters or {}
    results: list[dict[str, Any]] = []

    for target in targets:
        if not isinstance(target, Mapping):
            results.append({
                "status": "failed",
                "error_code": "invalid_target",
                "details": "A configured target is not a valid object.",
                "total_bytes": None,
                "threshold_exceeded": None,
            })
            continue

        provider = target.get("provider")
        adapter = configured_adapters.get(provider) if isinstance(provider, str) else None
        if adapter is None:
            results.append(_failed_target(
                target,
                "adapter_unavailable",
                "No adapter was explicitly supplied for this provider.",
            ))
            continue

        try:
            measured = adapter()
            if not is_dataclass(measured):
                raise TypeError("adapter result must be a dataclass")
            item = asdict(measured)
            if (
                item.get("provider") != provider
                or item.get("target_id") != target.get("target_id")
                or item.get("threshold_bytes") != target.get("threshold_bytes")
                or item.get("status") not in {"success", "failed", "incomplete"}
            ):
                raise ValueError("adapter result does not match the approved target contract")
            if item.get("status") != "success":
                item["total_bytes"] = None
                item["threshold_exceeded"] = None
            results.append(item)
        except Exception:
            results.append(_failed_target(
                target,
                "adapter_error",
                "The provider adapter failed or returned an invalid result.",
            ))

    status = "success" if results and all(item.get("status") == "success" for item in results) else "failed"
    return TaskRunResult(task_id, status, started, _utc_now(), tuple(results))
