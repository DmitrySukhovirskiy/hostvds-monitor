# Architecture

## 1. Purpose

`hostvds-monitor` is a lightweight, security-first project for monitoring the VPS `server-r4ho75` and tracking a small set of approved recurring tasks. It is intended to reduce dependence on paid browser-automation runs.

This document distinguishes implemented components from planned components. A component is not considered implemented until it has been added, tested, and recorded in the project log.

## 2. Source of truth and state ownership

- **Notion** is the primary source of truth for project decisions, task definitions, operating procedures, and human-readable status.
- **The VPS** is the proposed future location for a local runner and protected secondary operational journal, subject to separate approval.
- **GitHub** stores source code, documentation, tests, and version history. It must not store live server state or secrets.

The planned VPS state directory is `/var/lib/task-state/`, with these subdirectories:

- `current/` — current task registry and current state.
- `history/` — append-only execution history and results.
- `backups/` — protected backups of task-state files.

The existing server-side directory and file permissions are recorded in the project notes. Any future maintenance must preserve root-only access; no changes are authorized by this document.

## 3. Task model

Each task should have a stable ID, a human-readable name, an enabled/disabled state, a frequency, a read/write classification, the checks it performs, and its last known result.

Operational rules:

- No more than **three active tasks** at a time.
- A daily task list is reviewed once per day; execution is not automatically scheduled unless separately approved.
- A task may be run only when it is present in the approved task registry.
- Record success, failure, skipped execution, interruption, and the reason for each outcome.
- Do not silently retry a failed or interrupted operation.
- Changes to task definitions or to the VPS require explicit user approval.

## 4. Execution flow

1. Read the approved task registry.
2. Validate the task ID, enabled state, and permitted operation.
3. Run only the checks explicitly defined for that task.
4. Collect results without changing monitored files or services.
5. Append a structured result to the execution journal.
6. Produce a concise status report: completed, failed, skipped, or interrupted.
7. Reconcile the report with the project record in Notion.

If a run is interrupted, the next run must inspect the last recorded state before continuing. It must not assume that an interrupted step either completed or did not complete.

## 5. Initial monitoring task

Task ID: `VPS-DAILY-001`

Purpose: check the total size of two locations independently:

- VPS: `/srv/temp-convert/`
- Dropbox: `/TempFile.org`

Threshold: `100000000` bytes for each location separately.

This check is read-only. It must report the measured size and whether the individual threshold is exceeded. It must not delete, move, rename, or modify files.

## 6. Repository layout

```text
hostvds-monitor/
├── README.md
├── docs/
│   ├── architecture.md
│   ├── security.md
│   └── adr/
│       └── 0001-read-only-adapters.md
├── config/
│   └── tasks.example.json
├── src/
│   └── hostvds_monitor/
│       ├── __init__.py
│       ├── config.py
│       └── measure.py
├── tests/
│   ├── test_config.py
│   └── test_measure.py
└── .github/
    └── workflows/
        └── tests.yml
```

Only example configuration with placeholder values belongs in Git. Live task state remains on the VPS; project decisions and approved task definitions remain documented in Notion.

## 7. Technology boundaries

- Python: monitoring logic and validation.
- JSON: task definitions and configuration examples.
- JSONL: append-only execution records.
- GitHub: source control and code review.
- GitHub Actions: repository-level automated tests and quality checks only.

GitHub Actions must not execute arbitrary shell commands on the VPS, expose an SSH endpoint, or perform remote administration. Remote execution is out of scope until a separate design, threat review, and explicit approval exist.

## 8. Security requirements

- Never commit passwords, API tokens, SSH private keys, cookies, recovery codes, or live credentials.
- Do not request or print secrets in logs.
- Prefer read-only checks and least privilege.
- Do not modify services, firewall rules, users, certificates, or files without explicit approval.
- Do not automatically delete or move user data.
- Validate task inputs and paths before use; reject paths outside the task's declared scope.
- Keep operational logs free of credentials and other sensitive values.

## 9. Recovery and auditability

Every execution record should include, at minimum:

- task ID;
- start and finish timestamps (UTC);
- outcome: `success`, `failed`, `skipped`, or `interrupted`;
- checks attempted;
- measured values and threshold comparisons, where applicable;
- a short error or skip reason, if relevant.

The journal is append-only during normal operation. Corrections should be recorded as new entries rather than silently rewriting past outcomes. Backups must remain inside the protected state directory.

## 10. Adapter design proposal

The proposed separation of VPS and Dropbox read-only adapters, common result contract, permission model, Dropbox metadata-only OAuth scope, pagination handling, mount-boundary policy, and approval gates are documented in `docs/adr/0001-read-only-adapters.md`.

Key proposal:

- VPS measurement should run locally on the VPS under a dedicated unprivileged account, not through GitHub Actions or inbound SSH.
- Dropbox measurement should use the Dropbox API metadata listing with read-only scope and cursor pagination.
- The two measurements remain independent. Failed or incomplete scans must never be reported as zero or as below threshold.
- A future systemd timer on the VPS is only a proposal; no scheduler is enabled.

## 11. Implementation status

Implemented and CI-validated on PR workflow run 12 (25 unit tests passed):

- Example task registry in `config/tasks.example.json`; the sample task is disabled by default.
- Strict JSON registry validation in `src/hostvds_monitor/config.py`. It checks required/unknown fields, types, unique IDs, the active-task limit, read-only operation flags, and exact approved provider/path pairs.
- Local read-only directory measurement in `src/hostvds_monitor/measure.py`. It uses directory file descriptors and no-follow opens, rejects paths outside the resolved allowed root, skips symlinks, and sums regular-file logical sizes only.
- Synthetic unit tests in `tests/test_config.py` and `tests/test_measure.py`.
- GitHub Actions workflow `.github/workflows/tests.yml`, restricted to repository tests with `contents: read`. The latest test run completed successfully with 18 tests.
- Adapter architecture decision record: design proposal; VPS source adapter and synthetic tests are being implemented in a separate branch. No live integration.

Not implemented:

- Actual measurement of VPS or Dropbox directories.
- Dropbox app authorization, API token storage, or cloud traversal.
- VPS adapter deployment or permissions review.
- Task execution, scheduling, JSONL operational journal, or live state synchronization.
- Any VPS connection, SSH integration, or remote command execution.

The directory measurement function is a local primitive only; it is not wired into the task registry or any remote adapter. Implement and test one small read-only capability at a time. Update this document and the Notion project record when an approved design decision changes.
