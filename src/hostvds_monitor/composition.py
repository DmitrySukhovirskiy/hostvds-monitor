"""Fixed, dependency-injected composition for one selected monitoring task.

This module deliberately does not import provider implementations, construct
clients, read files, inspect environment variables, or access the network.
Both provider callables and the journal path must be supplied by the caller.
The tests supply in-memory fakes and a temporary journal path.
"""
from __future__ import annotations

from dataclasses import dataclass
from os import PathLike
from typing import Any, Callable, Mapping

from .config import ConfigError, validate_task_registry
from .workflow import TaskRunWorkflowResult, run_task_with_journal


class TaskSelectionError(ValueError):
    """Raised when the requested task ID is absent from the validated registry."""


@dataclass(frozen=True)
class ProviderAdapters:
    """The two explicitly injected providers for the approved initial task."""

    vps: Callable[[], Any]
    dropbox: Callable[[], Any]

    def as_mapping(self) -> dict[str, Callable[[], Any]]:
        """Return the fixed provider map; task data cannot add providers."""
        if not callable(self.vps) or not callable(self.dropbox):
            raise TypeError("both provider adapters must be explicitly callable")
        return {"vps": self.vps, "dropbox": self.dropbox}


def run_selected_task_with_journal(
    registry: dict[str, Any],
    task_id: str,
    *,
    adapters: ProviderAdapters,
    journal_path: str | PathLike[str],
) -> TaskRunWorkflowResult:
    """Validate the complete registry, then run only the explicitly named task.

    No adapter is called until full registry validation and exact task
    selection have succeeded. Disabled tasks are passed to the existing
    workflow, which records them as skipped without invoking providers.

    This is a library composition function, not a CLI or scheduler entry point.
    It has no production adapter defaults: callers must inject both providers
    and choose the exact journal path.
    """
    validated = validate_task_registry(registry)
    if not isinstance(task_id, str) or not task_id.strip():
        raise TaskSelectionError("task_id must be a non-empty string")

    selected = next(
        (task for task in validated["tasks"] if task["task_id"] == task_id),
        None,
    )
    if selected is None:
        raise TaskSelectionError("the requested task_id is not present in the registry")

    adapter_map = adapters.as_mapping()
    return run_task_with_journal(
        selected,
        journal_path=journal_path,
        adapters=adapter_map,
    )
