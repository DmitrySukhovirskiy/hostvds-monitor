# Task coordinator and read-only CLI

## Purpose

`hostvds_monitor.runner.run_task` coordinates the results for one already-validated task. It does not read a registry file, discover provider adapters, access a network, write files, or schedule itself.

## Explicit adapter injection

The caller must supply a mapping such as `{"vps": measure_vps_directory}`. If a provider is absent, the coordinator returns `adapter_unavailable` for that target. The coordinator never silently imports a production adapter.

The example registry remains disabled. A disabled task returns `skipped` without invoking any adapter.

## Result behavior

- Each configured target has an independent result.
- Adapter output must be a dataclass matching provider, target ID, and configured threshold.
- Adapter exceptions and invalid outputs become sanitized `adapter_error` failures.
- A non-success result has no numeric total or threshold comparison.
- Overall task status is `success` only when every configured target succeeds; otherwise it is `failed`.
- `TaskRunResult.to_dict()` returns JSON-serializable in-memory data.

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

## Journal and report helpers

The repository also provides two separate library modules:

- `hostvds_monitor.journal.append_run_record(path, record)` validates and sanitizes a run record, then appends it as one JSONL line. It does not create parent directories; the caller must choose an existing trusted directory.
- `hostvds_monitor.report.format_run_report(record)` returns a deterministic plain-text report from a validated, sanitized record. Control characters in untrusted labels and identifiers are escaped.

Neither helper is called by `run_task` or the CLI today. The coordinator does not persist results or emit reports automatically.

## Current limitations

The Dropbox adapter is not implemented. The example task contains both VPS and Dropbox targets, so a run with only the VPS adapter will report the VPS result and an explicit Dropbox `adapter_unavailable` failure. This is intentional fail-closed behavior.

There is no task-execution CLI, end-to-end journal integration, scheduler, alerting, or live integration. GitHub Actions runs synthetic tests only. This coordinator, CLI, and their tests do not authorize execution on the real VPS.
