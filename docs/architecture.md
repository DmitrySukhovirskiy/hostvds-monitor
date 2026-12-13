# Architecture

## 1. Purpose

`hostvds-monitor` is a lightweight, security-first project for monitoring the VPS `server-r4ho75` and tracking a small set of approved recurring tasks. This document distinguishes implemented components from planned components.

## 2. Source of truth and state ownership

- **Notion** is the primary source of truth for project decisions, task definitions, operating procedures, and human-readable status.
- **The VPS** is the proposed future location for a local runner and protected secondary operational journal, subject to separate approval.
- **GitHub** stores source code, documentation, tests, and version history. It must not store live server state or secrets.

The existing VPS state directory is `/var/lib/task-state/`, with `current/`, `history/`, and `backups/`, and is protected separately with root-only access. Do not repurpose or relax it for the runner. A proposed separate runner layout is documented in `docs/vps-deployment-runbook.md`; no changes are authorized by this document.

## 3. Task model

Each task has a stable ID, name, enabled/disabled state, frequency, read/write classification, checks, and targets.

- No more than **three active tasks**.
- A daily task list is reviewed once per day; execution is not automatically scheduled.
- A task may run only when present in the approved registry and explicitly enabled.
- Record success, failure, skipped execution, and interruption.
- Do not silently retry a failed or interrupted operation.
- Changes to task definitions or to the VPS require explicit user approval.

## 4. Execution flow

The implemented composition layer validates the complete registry, selects one exact task, and passes it to the coordinator with an explicitly injected provider map. The coordinator does not discover adapters or load files itself.

1. Validate the registry before calling the coordinator.
2. Skip a disabled task without invoking any adapter.
3. For each configured target, call only the adapter explicitly supplied for that provider.
4. If an adapter is absent, report `adapter_unavailable`; do not infer a zero-size result.
5. Verify the adapter result matches the configured provider, target ID, and threshold.
6. Keep target results independent. The task is successful only when every target succeeds.
7. Return a JSON-serializable run result.
8. The optional library workflow can accept that result, append its sanitized form to a caller-selected journal, and render the deterministic report. A journal failure is reported separately and does not rewrite the measurement outcome.

The coordinator itself remains free of persistence and reporting side effects. The existing read-only CLI does not call the workflow. The separate `hostvds-monitor-manual` entry point invokes the confirmation-gated runner for one task only; it is not scheduled. Its optional `--dropbox-threshold-bytes` override applies only to that invocation and the Dropbox target.

An adapter exception is converted to a sanitized `adapter_error`. Non-success adapter results never retain a numeric size or threshold comparison.

## 5. Initial monitoring task

Task ID: `VPS-DAILY-001`

Purpose: check the total size of two locations independently:

- VPS: `/srv/temp-convert/`
- Dropbox: `/TempFile.org`

The VPS threshold remains fixed at `100000000` bytes. The Dropbox `/TempFile.org` base threshold is independently configurable in the task registry (default `104857600` bytes = 100 MiB); `--dropbox-threshold-bytes` may override that base for one manual invocation only. Before scanning, production composition calls `users_get_space_usage()` and calculates `base + floor(95% * verified_free_bytes)`. Team accounts without a per-member cap use team free space. If a per-member cap exists, the API exposes member usage only as a cached field without a freshness timestamp; the provider fails closed and skips the folder scan. If quota lookup or validation fails, the folder scan is skipped. The override is applied to an in-memory copy and is never persisted. The check is read-only and report-only; it must not delete, move, rename, or modify files.

The example registry remains disabled by default. The metadata-only Dropbox measurement, SDK adapter, strict credential-file loader, SDK client-construction helper, and fixed production composition are implemented and covered by synthetic tests. The manual command validates credentials and constructs the client only after explicit confirmation and preflight; the actual Dropbox API request occurs only when the Dropbox provider runs. No OAuth consent or live Dropbox access has been performed or authorized.

## 6. Repository layout

The repository contains:
- `config/tasks.example.json` — disabled example registry.
- `src/hostvds_monitor/config.py` — strict registry validation.
- `src/hostvds_monitor/cli.py` and `__main__.py` — read-only CLI entry point.
- `src/hostvds_monitor/measure.py` — local no-follow directory measurement.
- `src/hostvds_monitor/vps.py` — fixed-scope VPS adapter.
- `src/hostvds_monitor/dropbox.py` — metadata-only Dropbox folder measurement, pagination, and caller-supplied per-run threshold.
- `src/hostvds_monitor/dropbox_sdk.py` — normalization of SDK-shaped metadata and sanitized errors.
- `src/hostvds_monitor/dropbox_sdk_client.py` — fixed-path adapter around an explicitly injected SDK-shaped client.
- `src/hostvds_monitor/runner.py` — adapter-injected task coordinator.
- `src/hostvds_monitor/composition.py` — complete-registry validation and exact one-task composition.
- `src/hostvds_monitor/manual_runner.py` — confirmation-gated one-shot runner orchestration.
- `src/hostvds_monitor/manual_entrypoint.py` — separate `hostvds-monitor-manual` console entry point; the existing read-only CLI is unchanged.
- `src/hostvds_monitor/production.py` — fixed production adapter composition, `dc-agent` effective-username and hostname guards, credential preflight, and lazy Dropbox client lifecycle.
- `src/hostvds_monitor/dropbox_credentials.py` — no-follow private credential-file loader and Dropbox SDK client constructor.
- `src/hostvds_monitor/workflow.py` — explicit journal-and-report workflow.
- `src/hostvds_monitor/journal.py` — append-only JSONL serialization and sanitized persistence helper.
- `src/hostvds_monitor/report.py` — deterministic plain-text report formatter.
- `docs/journal-and-reports.md` — journal/report behavior and boundaries.
- `docs/vps-deployment-runbook.md` — proposed deployment paths, owners/modes, and approval sequence; not applied to the server.
- `tests/` — synthetic unit tests, including workflow and CLI tests.

## 7. CLI boundary

The existing `hostvds-monitor` CLI exposes only three read-only subcommands:

- `tasks` loads a registry and lists task metadata and targets.
- `validate` loads and validates a registry.
- `report` reads an existing run-record JSON file and prints a sanitized deterministic report.

The existing read-only CLI does not import/select adapters, call `run_task` or the journal workflow, perform measurements, connect to VPS/Dropbox, write files, append to the journal, or schedule tasks. There is deliberately no task-execution subcommand in that CLI. The separate `hostvds-monitor-manual` command requires explicit `--config`, `--task-id`, `--journal`, `--credentials`, and `--confirm`; it refuses to compose production adapters when running as root, unless the effective OS username is exactly `dc-agent`, or unless the hostname is exactly `server-r4ho75`. The example registry is disabled by default. This command is not deployed or authorized for a live run.

## 8. Technology boundaries

- Python: validation, measurement, result coordination, journal serialization, report formatting, read-only CLI, and separate confirmation-gated one-shot runner.
- JSON: task definitions and configuration examples.
- JSONL: append-only execution records. The library append function is now called by the explicit workflow, but is not wired into the coordinator or CLI.
- GitHub: source control and code review.
- GitHub Actions: repository tests and quality checks only.

GitHub Actions must not execute commands on the VPS, expose an SSH endpoint, or perform remote administration. The workflow is a callable library API only; it is not wired to a schedule or live environment.

## 9. Security requirements

- Never commit passwords, API tokens, SSH private keys, cookies, or live credentials.
- Do not request or print secrets in logs.
- Prefer read-only checks and least privilege.
- Do not modify services, firewall rules, users, certificates, or files without explicit approval.
- Do not automatically delete or move user data.
- Validate task inputs and paths before use; reject paths outside the task's declared scope.
- Keep operational logs free of credentials and sensitive values.

## 10. Recovery and auditability

The journal module validates run records, removes unknown/free-form fields, and appends one JSON object per line. It uses append-only file opening, rejects symbolic-link targets where `O_NOFOLLOW` is supported, checks that the target is a regular file, applies mode `0600`, and calls `fsync`. Parent directories are not created by the module.

The report module formats validated records deterministically. It reports target outcomes independently, omits numeric measurements for non-success targets, excludes free-form adapter details, and escapes control characters in task IDs, labels, and error codes.

The explicit workflow combines these library functions after one caller-requested run. It requires a caller-selected journal path and explicit adapter mapping; it does not create parent directories or choose production adapters. If persistence fails, it returns the task result and report with `journal_status=failed` and a sanitized `journal_write_failed` code.

Backup, retention, recovery procedures, and live persistence on the VPS are not implemented.

## 11. Adapter design

The separate VPS and Dropbox adapter design, common result contract, permission model, Dropbox metadata-only OAuth scope, pagination handling, mount-boundary policy, and approval gates are documented in `docs/adr/0001-read-only-adapters.md`.

- VPS measurement is intended to run locally under a dedicated unprivileged account, not through GitHub Actions or inbound SSH.
- Dropbox measurement is intended to use read-only metadata listing with cursor pagination.
- The two measurements remain independent. Failed or incomplete scans must never be reported as zero or below threshold.
- A future systemd timer is only a proposal; no scheduler is enabled.

## 12. Implementation status

Implemented in source and covered by synthetic tests:
- Strict registry validation with a maximum of three active tasks and exact approved provider/path pairs.
- Local no-follow directory measurement.
- Fixed-scope VPS adapter for `/srv/temp-convert/`.
- Adapter-injected task coordinator with disabled-task handling, explicit adapter selection, target-contract checks, sanitized failures, and JSON-serializable results.
- Append-only JSONL journal helper with record sanitization and file safety checks.
- Deterministic plain-text report formatter with control-character escaping.
- Explicit library workflow integrating one task result, append-only journaling, and report formatting.
- Read-only CLI for task listing, registry validation, and rendering an existing run record.
- Strict Dropbox credential-file loading with no-follow path traversal, owner/mode/link-count/size checks, duplicate-key rejection, and sanitized errors.
- Pinned Dropbox SDK runtime dependency and SDK client-construction helper.
- Fixed production adapter composition; Dropbox client construction is lazy and the client is closed after its scan when supported.
- Separate `hostvds-monitor-manual` one-shot command with mandatory confirmation, explicit inputs, exact task preflight, and `dc-agent` identity plus hostname guards.
- GitHub Actions unit-test workflow with `contents: read` only.

Not implemented:
- Dropbox app creation, OAuth consent, real credential provisioning, and live Dropbox API access.
- Live VPS or Dropbox measurements, actual VPS permission verification, and deployment.
- Provisioned journal directory, service identity configuration, systemd service/timer, or scheduling.
- Alerts, retention, or live state synchronization.

The current CI does not connect to VPS or Dropbox. The manual runner is code-only and is not deployed. No live execution, credential provisioning, or server-side change is authorized by this implementation.
