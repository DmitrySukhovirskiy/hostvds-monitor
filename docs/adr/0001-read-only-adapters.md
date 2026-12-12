# ADR-0001: Separate read-only adapters for VPS and Dropbox

- Status: Architecture accepted; VPS adapter source code and synthetic tests separately authorized on 2026-12-13 (UTC+3). Live deployment, live scanning, Dropbox integration, and server changes remain unapproved.
- Date: 2026-12-12 (UTC+3)
- Scope: design only. No live VPS or Dropbox access was performed while preparing this decision.

## Context

The first monitoring task, `VPS-DAILY-001`, must measure two independent locations:

- VPS directory: `/srv/temp-convert/`
- Dropbox folder: `/TempFile.org`

Each location has its own threshold of 100,000,000 bytes. A result from one provider must never be merged into or used as a substitute for the other. The repository contains a local directory measurement primitive and synthetic tests. A fixed-scope VPS source adapter and its synthetic tests are being added; there is still no runner, scheduler, journal, Dropbox adapter, or live integration.

GitHub Actions is restricted to repository tests. It must not connect to the VPS, hold VPS credentials, or run remote administration commands.

## Decision proposed

Keep the adapters separate behind a small common result contract. Run the future task runner on the VPS itself, under a dedicated unprivileged account, rather than opening inbound SSH access or using GitHub Actions as a remote runner.

### 1. VPS adapter

- Execute locally on the VPS; do not SSH from GitHub Actions.
- Reuse the local no-follow directory measurement primitive only after its safety tests and deployment review.
- Target exactly `/srv/temp-convert/`; do not accept arbitrary paths from task input.
- Run as a dedicated unprivileged service account (candidate: existing `dc-agent`), only if a later read-only access check confirms it can read the target.
- If permissions are insufficient, return a permission error. Do not use sudo, change ownership, add groups, set ACLs, or change permissions automatically.
- Never follow symlinks. Count regular-file logical sizes only; document that hard-linked files are counted once per directory entry.
- No shell commands, package installation, service restarts, or remediation actions are part of the adapter.

### 2. Dropbox adapter

- Use the official Dropbox API from the future runner; the existing ChatGPT Dropbox connector is useful for interactive read-only operations but is not itself a library that a Python process in GitHub or on the VPS can call.
- Use folder listing with recursive traversal and cursor pagination, summing file sizes from metadata. Continue until the API explicitly reports that no further page exists.
- Treat missing size metadata, API errors, permission errors, pagination interruption, and unsupported mount entries as an incomplete/failed measurement, never as a successful zero.
- Do not traverse mounted/shared namespace boundaries unless a separate scope decision explicitly includes them. Default: mark the result incomplete if such an entry is encountered.
- Request only Dropbox metadata-read scope (for example, `files.metadata.read`); do not request content-read or write scopes for a size-only check.
- The existing target `/TempFile.org` must be verified to be the intended folder under the authorized account before any live run.
- OAuth app credentials and refresh tokens must never enter Git, Notion, chat, logs, or task JSON. If later approved, store credentials using a protected OS secret mechanism (prefer systemd credentials); otherwise use a root-owned secret file readable only by the service account, mode `0600`, in a directory mode `0700`. Do not create credentials in this design phase.

## Common result contract

Each adapter returns one independent structured result:

- `provider`: `vps` or `dropbox`
- `target_id`: stable configured target ID
- `target_label`: approved path label, without secrets
- `status`: `success`, `failed`, or `incomplete`
- `measured_at_utc`: timestamp
- `total_bytes`: integer only when measurement is complete
- `files_count`: count when available
- `directories_count`: count when available
- `skipped_symlinks`: VPS-only count
- `threshold_bytes`: 100000000
- `threshold_exceeded`: boolean only when status is `success`
- `error_code`: stable non-secret category when not successful
- `details`: short sanitized explanation

A failed or incomplete scan must not produce a green/under-threshold result. Do not substitute zero for unknown size. The threshold comparison is strictly greater than 100,000,000 bytes; equality is not an exceedance.

## Runner and scheduling

- Future preferred location: the VPS, using a local process and a systemd timer, subject to a separate approval.
- The timer must invoke only the fixed approved task; it must not evaluate arbitrary shell or Python supplied through the task registry.
- GitHub Actions remains CI-only.
- No unattended run is enabled by this ADR. Scheduling, journaling, retention, alert delivery, and restart/recovery behavior require their own design and approval.

## Security and failure handling

- Read-only credentials and filesystem permissions only.
- No delete, move, rename, write, or remediation operations.
- Limit Dropbox traversal to the exact approved folder subtree; stop or mark incomplete on mount boundaries.
- Bound pagination and runtime; if the scan cannot complete, report `incomplete`.
- Redact tokens and authorization headers from errors and logs.
- Do not automatically retry permission, scope, invalid-path, or unsupported-entry failures.
- Record each source separately so a failure in one does not hide a successful result from the other.

## Alternatives considered

1. **GitHub Actions over SSH to the VPS:** rejected. It would require inbound SSH access and server credentials in GitHub; it conflicts with the current security boundary.
2. **ChatGPT Dropbox connector for unattended Dropbox scans:** not selected as the runtime design. It can list folders interactively, but a Python process on the VPS cannot invoke this chat connector directly.
3. **Run both checks manually through separate connected tools:** acceptable for one-off diagnostics, but does not provide a dependable daily unattended monitor.

## Explicit non-goals

This ADR does not authorize or implement:

- VPS access, SSH keys, firewall changes, users/groups/ACL changes, packages, or systemd services/timers.
- Dropbox app creation, OAuth authorization, token creation, or live folder traversal.
- Changes to `/srv/temp-convert/` or `/TempFile.org`.
- Automatic scheduling, alerts, task execution, or journal writes.
- Any write/delete/move/rename operation.

## Approval gates before implementation

1. Confirm the VPS service account and its actual read-only access to `/srv/temp-convert/`.
2. Confirm the exact Dropbox folder and choose an approved read-only OAuth setup.
3. Review the adapter interfaces, error contract, and pagination/mount handling.
4. Approve the specific VPS changes required for deployment and scheduling.
5. VPS adapter source and synthetic tests may be implemented in GitHub under the separate approval recorded above. A live read-only test still requires separate explicit approval; no permission remediation is implied.
