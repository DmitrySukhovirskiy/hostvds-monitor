# ADR-0001: Separate read-only adapters for VPS and Dropbox

- Status: Initial adapter architecture accepted; subsequent runner and quota details are extended by ADR-0002. Fixed-scope VPS adapter, metadata-only Dropbox measurement/SDK normalization/injected-client adapter, adapter-injected coordinator, and confirmation-gated production composition are implemented with synthetic tests. OAuth consent, live scanning, deployment, scheduling, and server changes remain unapproved.
- Date: 2026-12-12 (UTC+3)
- Scope: code and design only. No live VPS or Dropbox access is performed by repository CI.

## Context

The first monitoring task, `VPS-DAILY-001`, measures two independent locations: VPS `/srv/temp-convert/` and Dropbox `/TempFile.org`. The VPS threshold is fixed at 100,000,000 bytes. The Dropbox base threshold defaults to 104,857,600 bytes (100 MiB) and receives a one-run increase of `floor(95% * verified_free_bytes)`. A result from one provider must never substitute for the other.

The repository contains a local no-follow measurement primitive, a fixed-scope VPS adapter, metadata-only Dropbox measurement and an SDK-shaped client adapter, and an adapter-injected coordinator. A separate confirmation-gated one-shot production composition and CLI have since been added, but no OAuth consent, live integration, deployment, scheduler, or live persistent journal has been configured.

GitHub Actions is restricted to repository tests. It must not connect to the VPS, hold VPS credentials, or run remote administration commands.

## Decision

Keep provider adapters separate behind a common result contract. The coordinator accepts adapters explicitly from its caller; it does not discover or invoke a provider by itself. A future production runner is intended to run locally on the VPS under a dedicated unprivileged account, subject to separate review and approval.

### 1. VPS adapter

- Execute locally on the VPS only after separate deployment approval; do not SSH from GitHub Actions.
- Target exactly `/srv/temp-convert/`; do not accept arbitrary paths from task input.
- Reuse the local no-follow walker; symlinks are not traversed.
- Run as a dedicated unprivileged account only after a read-only access check confirms permission.
- If permissions are insufficient, return a permission error. Do not use sudo, change ownership/groups/ACLs/modes, or retry under another identity.
- No shell commands, package installation, service restarts, or remediation actions are part of the adapter.

### 2. Dropbox adapter

The repository now implements the measurement contract, SDK response/error normalization, and a fixed-path adapter around an explicitly injected SDK-shaped client. Synthetic tests use in-memory fakes and generated models from the pinned SDK; one credential-loader test also constructs a local SDK client object with placeholder credentials to verify the pinned constructor. No real credentials are used and no API request or Dropbox network connection is made.

- Use the official Dropbox API from the confirmation-gated runner with `files.metadata.read` for folder metadata and `account_info.read` for the read-only quota lookup.
- Use recursive folder listing and cursor pagination.
- Treat missing size metadata, API errors, permission errors, pagination interruption, and unsupported mount entries as failed/incomplete, never as successful zero.
- Do not cross mounted/shared namespace boundaries unless separately approved.
- Verify `/TempFile.org` is the intended folder under the authorized account before a live run.
- Keep OAuth credentials outside Git, Notion, chat, logs, and task JSON.

## Common result contract

Each target result is independent and contains provider, target ID and label, status, UTC timestamp, total bytes only on complete success, counts where available, threshold, threshold comparison only on success, a stable error category, and sanitized details.

A failed or incomplete scan must not produce a green/under-threshold result. Do not substitute zero for unknown size. Threshold comparison is strictly greater than the applicable configured/effective threshold; equality is not an exceedance.

## Coordinator behavior

- Disabled tasks are skipped without calling an adapter.
- Only adapters explicitly supplied by the caller can be invoked.
- A missing adapter produces `adapter_unavailable`.
- Adapter results must match configured provider, target ID, and threshold.
- Exceptions and invalid adapter results produce sanitized `adapter_error`.
- A task is successful only when all configured target measurements succeed.
- Results are returned in memory as JSON-serializable data. No persistent journal is written.

The coordinator is not wired to a CLI, schedule, or live environment.

## Runner and scheduling

- Future preferred location: the VPS, using a local process and systemd timer, subject to separate approval.
- GitHub Actions remains CI-only.
- No unattended run is enabled. Scheduling, journaling, retention, alert delivery, and restart/recovery behavior require their own design and approval.

## Explicit non-goals

This ADR does not authorize or implement VPS access, SSH keys, firewall changes, users/groups/ACL changes, packages, systemd services/timers, Dropbox app/OAuth setup, live folder traversal, changes to monitored folders, scheduling, alerts, or any write/delete/move/rename operation.

## Approval gates

1. Confirm the VPS service account and its actual read-only access to `/srv/temp-convert/`.
2. Confirm the exact Dropbox folder and choose a read-only OAuth setup.
3. Review adapter interfaces, error contract, and pagination/mount handling.
4. Approve any specific VPS deployment and scheduling changes separately.
5. A live read-only test still requires separate explicit approval; no permission remediation is implied.
