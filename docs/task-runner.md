# Task coordinator and execution boundaries

## Purpose

`hostvds_monitor.runner.run_task` coordinates one task that has already passed registry validation. It does not read a registry file, discover adapters, access a network, write files, or schedule itself.

`hostvds_monitor.workflow.run_task_with_journal` is a separate library workflow. The caller supplies the task, an explicit adapter mapping, and an exact journal path. The workflow runs one task, appends the sanitized result, and returns a deterministic report. It does not validate a registry or select production adapters by itself.

## Adapter selection

- The coordinator invokes only adapters explicitly supplied by its caller.
- A missing provider adapter produces `adapter_unavailable`; it is never interpreted as a zero-byte measurement.
- The generic coordinator/workflow do not import production adapters or choose them automatically.
- The separate production composition fixes the approved VPS and Dropbox adapters in code. It is reachable only through the confirmation-gated `hostvds-monitor-manual` entry point after its preflight checks.
- The example registry remains disabled. A disabled task returns `skipped` without invoking an adapter; the workflow may still append that skipped result for auditability.

## Result behavior

- Each configured target has an independent result.
- Adapter output must satisfy the result contract and match the configured provider, target ID, and threshold.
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
- If append fails, the workflow still returns the task result and report with `journal_status="failed"` and `journal_error_code="journal_write_failed"`. This means persistence failed; it does not rewrite the measurement outcome.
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

These commands do not call `run_task`, load or select adapters, access VPS/Dropbox, write files, append to the journal, schedule work, or perform monitoring. There is deliberately no `run` or `execute` subcommand in this read-only CLI.

## Separate one-shot execution command

The package also registers `hostvds-monitor-manual`, a distinct command for one explicitly selected task. It requires explicit `--config`, `--task-id`, `--journal`, and `--credentials` paths plus mandatory `--confirm`. Its production composition validates the full registry and exact task contract, checks the journal path, requires the effective username `dc-agent` and hostname `server-r4ho75`, validates the explicitly supplied credential file, and then constructs only the fixed VPS/Dropbox adapters. The Dropbox SDK client is created lazily when the Dropbox provider runs.

This command is not deployed or authorized for a live run. The example task remains disabled. OAuth consent, real credentials, VPS permission checks, directory provisioning, deployment, a first live run, and scheduling are separate approval gates. Installing or testing the command does not approve any of them.

## Dropbox implementation boundary

The metadata-only Dropbox adapter, SDK normalization, pinned SDK client wrapper, quota calculation, credential loader, and fixed production composition are implemented and covered by synthetic tests. The production provider checks quota before starting folder metadata traversal; failures or incomplete scans do not become zero. The implementation exposes no content download or mutation operation.

Synthetic tests use fake providers/clients and temporary files. They do not use real credentials, contact Dropbox, inspect the live VPS target, or perform live measurements.

## Current limitations and approvals

There is no scheduler, alerting, unattended execution, automatic retry, or live integration configured. GitHub Actions runs repository tests only. Before live use, the exact Dropbox account/folder identity and minimum viable app access type must be confirmed; OAuth consent, credential provisioning, VPS permission checks, deployment, and the first one-shot run each require separate explicit approval.
