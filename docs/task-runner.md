# Task coordinator and read-only CLI

## Purpose

`hostvds_monitor.runner.run_task` coordinates the results for one already-validated task. It does not read a registry file, discover provider adapters, access a network, write files, or schedule itself.

`hostvds_monitor.workflow.run_task_with_journal` is a separate, explicitly called library workflow. It runs one task through the coordinator, appends the sanitized result to a caller-selected JSONL file, and returns a deterministic report. It is not called by the CLI.

## Explicit adapter injection

The caller must supply a mapping such as `{"vps": measure_vps_directory}`. If a provider is absent, the coordinator returns `adapter_unavailable` for that target. The coordinator and workflow never silently import or select a production adapter.

The example registry remains disabled. A disabled task returns `skipped` without invoking any adapter; the workflow can still append that skipped result so it is auditable.

## Result behavior

- Each configured target has an independent result.
- Adapter output must be a dataclass matching provider, target ID, and configured threshold.
- Adapter exceptions and invalid outputs become sanitized `adapter_error` failures.
- A non-success result has no numeric total or threshold comparison.
- Overall task status is `success` only when every target succeeds; otherwise it is `failed`.
- `TaskRunResult.to_dict()` returns JSON-serializable in-memory data.

## Journaled workflow

Example library usage (synthetic adapters only in tests):

```python
from hostvds_monitor.workflow import run_task_with_journal

outcome = run_task_with_journal(
    validated_task,
    journal_path="/path/to/trusted/runs.jsonl",
    adapters={"vps": explicitly_selected_adapter},
)
print(outcome.report_text)
print(outcome.journal_status)
```

- The task must already have passed registry validation.
- The caller explicitly supplies the adapter mapping and exact journal path.
- The workflow does not create the journal's parent directory or choose a production adapter.
- The journal helper appends one sanitized JSONL record, applies file mode `0600`, rejects symlinks where supported, and calls `fsync`.
- The report is generated from the same in-memory run record and excludes free-form adapter details.
- If the append fails, the workflow still returns the task result and report with `journal_status="failed"` and `journal_error_code="journal_write_failed"`. This does not mean the run itself failed; it means persistence did not complete.
- The workflow does not retry automatically.

## Read-only CLI

Run from the repository root with Python 3.11+:

```bash
PYTHONPATH=src python -m hostvds_monitor tasks
PYTHONPATH=src python -m hostvds_monitor validate --config config/tasks.example.json
PYTHONPATH=src python -m hostvds_monitor report --input path/to/run-record.json
```

- `tasks` loads and validates the registry, then prints task IDs, names, enabled state, and configured targets.
- `validate` loads and validates the registry and prints a concise result.
- `report` reads an existing JSON run record, validates/sanitizes it through the report module, and prints deterministic text.

These commands do not call `run_task`, load or select adapters, access VPS/Dropbox, write files, append to the journal, schedule work, or perform monitoring. There is deliberately no `run` or `execute` subcommand.

## Current limitations

The Dropbox adapter is not implemented. The example task contains both VPS and Dropbox targets, so a run with only the VPS adapter will report the VPS result and an explicit Dropbox `adapter_unavailable` failure. This is intentional fail-closed behavior.

There is no task-execution CLI, scheduler, alerting, or live integration. GitHub Actions runs synthetic tests only. This coordinator, workflow, CLI, and their tests do not authorize execution on the real VPS.
