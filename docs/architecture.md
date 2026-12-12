# Architecture

## 1. Purpose

`hostvds-monitor` is a lightweight, security-first project for monitoring the VPS `server-r4ho75` and tracking a small set of approved recurring tasks. This document distinguishes implemented components from planned components.

## 2. Source of truth and state ownership

- **Notion** is the primary source of truth for project decisions, task definitions, operating procedures, and human-readable status.
- **The VPS** is the proposed future location for a local runner and protected secondary operational journal, subject to separate approval.
- **GitHub** stores source code, documentation, tests, and version history. It must not store live server state or secrets.

The planned VPS state directory is `/var/lib/task-state/`, with `current/`, `history/`, and `backups/`. The existing server-side directory and file permissions are recorded in Notion. No changes are authorized by this document.

## 3. Task model

Each task has a stable ID, name, enabled/disabled state, frequency, read/write classification, checks, and targets.

- No more than **three active tasks**.
- A daily task list is reviewed once per day; execution is not automatically scheduled.
- A task may run only when present in the approved registry and explicitly enabled.
- Record success, failure, skipped execution, and interruption.
- Do not silently retry a failed or interrupted operation.
- Changes to task definitions or to the VPS require explicit user approval.

## 4. Execution flow

The implemented coordinator accepts one already-validated task and a mapping of explicitly injected provider adapters. It does not discover adapters or load files itself.

1. Validate the registry before calling the coordinator.
2. Skip a disabled task without invoking any adapter.
3. For each configured target, call only the adapter explicitly supplied for that provider.
4. If an adapter is absent, report `adapter_unavailable`; do not infer a zero-size result.
5. Verify the adapter result matches the configured provider, target ID, and threshold.
6. Keep target results independent. The task is successful only when every target succeeds.
7. Return a JSON-serializable run result. Persistent journaling and Notion reconciliation are not yet implemented.

An adapter exception is converted to a sanitized `adapter_error`. Non-success adapter results never retain a numeric size or threshold comparison.

## 5. Initial monitoring task

Task ID: `VPS-DAILY-001`

Purpose: check the total size of two locations independently:

- VPS: `/srv/temp-convert/`
- Dropbox: `/TempFile.org`

Threshold: `100000000` bytes for each location separately. The check is read-only and report-only. It must not delete, move, rename, or modify files.

The example registry remains disabled by default. The Dropbox adapter is not implemented, so a run without an explicitly supplied Dropbox adapter reports a failed target rather than a false success.

## 6. Repository layout

The repository contains:
- `config/tasks.example.json` — disabled example registry.
- `src/hostvds_monitor/config.py` — strict registry validation.
- `src/hostvds_monitor/measure.py` — local no-follow directory measurement.
- `src/hostvds_monitor/vps.py` — fixed-scope VPS adapter.
- `src/hostvds_monitor/runner.py` — adapter-injected task coordinator.
- `tests/` — synthetic unit tests.

## 7. Technology boundaries

- Python: validation, measurement, and result coordination.
- JSON: task definitions and configuration examples.
- JSONL: planned append-only execution records; not implemented.
- GitHub: source control and code review.
- GitHub Actions: repository tests and quality checks only.

GitHub Actions must not execute commands on the VPS, expose an SSH endpoint, or perform remote administration. The coordinator is not wired to a CLI, schedule, or live environment.

## 8. Security requirements

- Never commit passwords, API tokens, SSH private keys, cookies, or live credentials.
- Do not request or print secrets in logs.
- Prefer read-only checks and least privilege.
- Do not modify services, firewall rules, users, certificates, or files without explicit approval.
- Do not automatically delete or move user data.
- Validate task inputs and paths before use; reject paths outside the task's declared scope.
- Keep operational logs free of credentials and sensitive values.

## 9. Recovery and auditability

Every future execution record should include task ID, UTC start/finish timestamps, outcome, checks attempted, measured values and threshold comparisons, and a sanitized error or skip reason. The journal is append-only during normal operation. Persistence, backups, retention, and recovery are not implemented by the current coordinator.

## 10. Adapter design

The separate VPS and Dropbox adapter design, common result contract, permission model, Dropbox metadata-only OAuth scope, pagination handling, mount-boundary policy, and approval gates are documented in `docs/adr/0001-read-only-adapters.md`.

- VPS measurement is intended to run locally under a dedicated unprivileged account, not through GitHub Actions or inbound SSH.
- Dropbox measurement is intended to use read-only metadata listing with cursor pagination.
- The two measurements remain independent. Failed or incomplete scans must never be reported as zero or below threshold.
- A future systemd timer is only a proposal; no scheduler is enabled.

## 11. Implementation status

Implemented in source and covered by synthetic tests:
- Strict registry validation with a maximum of three active tasks and exact approved provider/path pairs.
- Local no-follow directory measurement.
- Fixed-scope VPS adapter for `/srv/temp-convert/`.
- Adapter-injected task coordinator with disabled-task handling, explicit adapter selection, target-contract checks, sanitized failures, and JSON-serializable results.
- GitHub Actions unit-test workflow with `contents: read` only.

Not implemented:
- Dropbox adapter or Dropbox authorization.
- Live VPS or Dropbox measurements.
- Deployment, local VPS runner, CLI, scheduling, or JSONL journal.
- Alerts, retention, or live state synchronization.

The current CI does not connect to VPS or Dropbox. No live execution or server-side change is authorized by this implementation.
