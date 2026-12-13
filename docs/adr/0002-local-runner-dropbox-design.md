# ADR-0002: Local runner and read-only Dropbox integration

- Status: Design baseline retained. Dropbox metadata measurement, SDK normalization, injected-client adapter, fixed task composition, strict credential loading, a production adapter composition, and a separate confirmation-gated one-shot command are implemented with synthetic tests. OAuth app setup/consent, real credentials, live access, deployment, and scheduling remain unapproved/unimplemented.
- Date: 2026-12-13 (UTC+3)
- Scope: architecture and threat model only. No credentials, Dropbox app, VPS connection, deployment, live scan, or scheduler is created by this ADR.

## 1. Context and current baseline

The repository currently has:

- Strict task-registry validation with at most three active tasks and exact approved provider/path pairs.
- A no-follow local directory measurement primitive and a fixed-scope VPS adapter for `/srv/temp-convert/`.
- A metadata-only Dropbox folder measurement contract, SDK model/error normalizer, fixed-path adapter, strict private credential-file loader, and SDK client-construction helper. Synthetic tests use fake clients/factories and generated models from the pinned SDK; no credential is read from a real file and no API request is made.
- A fixed task composition layer that validates the registry and supplies only the two approved provider keys.
- A confirmation-gated manual-runner library function plus a separate `hostvds-monitor-manual` console entry point. The entry point builds only the fixed VPS and Dropbox adapters; the existing `hostvds-monitor` CLI remains read-only.
- An adapter-injected coordinator that never discovers adapters automatically.
- `run_task_with_journal`, which accepts one already-validated task, explicit adapters, and an exact journal path; it produces a report and appends a sanitized JSONL record.
- A read-only CLI. It has no task execution command.
- Synthetic tests only. GitHub Actions has no VPS or Dropbox credentials and must remain repository-only CI.

The first approved task remains `VPS-DAILY-001`: independently measure VPS `/srv/temp-convert/` and Dropbox `/TempFile.org`. The VPS threshold is fixed at 100,000,000 bytes. The Dropbox base threshold defaults to 104,857,600 bytes (100 MiB) and is temporarily increased for one run by `floor(95% * verified_free_bytes)`. Both targets must succeed for the overall task to be successful.

## 2. Decision principles

1. Keep all provider access local to the VPS runner process. GitHub Actions must never connect to the VPS or Dropbox.
2. Start with an explicitly invoked, one-shot manual runner. No timer, daemon, automatic retry, remediation, or unattended execution in the first implementation.
3. Preserve the existing read-only CLI. The separate one-shot execution entry point must remain explicit and confirmation-gated; its installation does not approve deployment or live execution.
4. Validate the entire registry before any adapter is called. Run only one named, enabled task from that validated registry.
5. Supply adapters explicitly from a fixed application composition root. Never import a module, resolve a class, or execute a command based on task JSON.
6. Keep VPS and Dropbox results independent. Missing, denied, interrupted, or partial scans are failures/incomplete results, never zero.
7. No write, delete, move, rename, download, upload, sharing change, or remediation API is part of monitoring.
8. Do not change the existing VPS users, groups, ACLs, firewall, services, packages, certificates, or protected state directory as an implicit part of implementation.

## 3. Local runner lifecycle

The implemented one-shot runner follows this sequence:

1. Load a registry from a fixed, administrator-selected local path and validate it with the existing strict validator.
2. Require an explicit task ID argument. Reject unknown, disabled, or ambiguous task IDs. Do not run every enabled task implicitly.
3. Re-check the task contract and enforce the existing maximum of three active tasks.
4. Require the exact approved task contract and explicit journal path. The journal parent must already exist and pass the secure path checks.
5. Require hostname `server-r4ho75` and validate the explicit Dropbox credential file before invoking providers. Task data cannot select Python modules, executable paths, shell commands, credentials, or arbitrary filesystem paths.
6. Construct the exact approved adapter map in code and run the existing workflow for that single task.
7. Print the sanitized report and a separate persistence status. Exit non-zero if any target fails/is incomplete or if journal persistence fails; never disguise a journal failure as a successful audit.
8. Close API clients and release resources. Do not retry automatically.
9. Require a human to inspect the report. Threshold exceedance is report-only and must not trigger cleanup.

The first version should be a manually invoked one-shot process. Scheduling is a separate future decision and is not included in this design approval.

## 4. VPS adapter and operating identity

- The VPS adapter runs locally on the VPS; it must not use SSH, shell subprocesses, or remote command execution.
- It measures only the fixed path `/srv/temp-convert/` with the existing no-follow walker. Task input cannot override the path.
- The approved dedicated unprivileged service identity is `dc-agent`. Production composition resolves the effective UID through the OS account database and rejects any username other than `dc-agent`; deployment must still verify that the account and group exist and that the account has the separately approved read access.
- Before deployment, perform a read-only permission check as that exact identity. If it cannot traverse/read the approved directory, return `permission_denied`. Do not use sudo, broaden permissions, change ownership/groups/ACLs, or fall back to root.
- The runner must not modify the monitored directory or its contents.
- The existing `/var/lib/task-state/` directory is root-owned with mode 0700 and its files are root-owned with mode 0600. Do not relax or repurpose these protections.
- The journal path must be designed separately. Preferred option for a least-privilege runner is a dedicated state directory provisioned for the runner identity with restrictive ownership/modes (for example, a new `/var/lib/hostvds-monitor/` directory owned by the runner, mode 0700, journal file mode 0600). Creating it is a separate server change requiring explicit approval. Do not write to the existing root-only `/var/lib/task-state/` directory as an unprivileged account and do not silently change its permissions. See `docs/vps-deployment-runbook.md` for the proposed layout; it is not applied.
- No deployment, user/group change, package installation, systemd unit, or directory provisioning is authorized by this document.

## 5. Dropbox adapter contract

### API behavior

- Use the official Dropbox API through a maintained SDK or a small, isolated API client. Pin and review any new dependency before adoption.
- Use metadata listing only. Request `files.metadata.read` for `/TempFile.org` metadata and `account_info.read` for the read-only `users/get_space_usage` quota lookup. Do not request `files.content.read`, write, sharing, or team-management scopes. The app access type must still be separately evaluated; OAuth scopes do not narrow the broader App Folder versus Full Dropbox access model.
- Do not download file contents. For each file entry, use its server-reported byte size. Folder entries contribute no bytes.
- Resolve the configured `/TempFile.org` folder explicitly before traversal. Confirm the authenticated Dropbox account and the exact folder identity during setup; a same-named folder elsewhere is not interchangeable.
- Traverse recursively with Dropbox `list_folder` and consume every `list_folder/continue` cursor until `has_more` is false. Request deleted entries and include path identity. Dropbox cursors can surface changes after issuance; repeated paths, deleted entries, or changes detected by a final continuation check produce `incomplete` with no total. Do not report a complete total until pagination and final cursor verification both complete without detected changes.
- Detect cursor/API failures, rate limits, expired or revoked authorization, permission errors, missing folder, and unsupported namespace/mount entries. Return a stable sanitized error category and no total for incomplete scans.
- Do not cross shared-folder or mounted-folder boundaries in the first version. If the target contains such an entry, report an explicit unsupported/incomplete result rather than silently omitting it or traversing outside the agreed folder.
- Do not follow deleted entries. Do not use download, upload, delete, move, copy, create-folder, sharing, or link-management endpoints.
- If the API does not provide enough metadata to calculate a trustworthy total, fail closed. Never substitute zero. For quota calculation, individual accounts use `allocated - used`; uncapped team accounts use team `allocated - used`. If a team member cap is configured, `user_within_team_space_used_cached` has no freshness timestamp in this response, so the provider fails closed with `quota_unavailable` rather than using a potentially stale value to raise the threshold.

### Dropbox authorization and account boundary

Dropbox App Folder access cannot automatically be assumed to expose an existing account-root folder named `/TempFile.org`. Before creating an app or authorizing it, confirm whether the intended folder is in the user's personal Dropbox root, a shared folder, or an app folder.

If access to the existing root-level folder requires a Full Dropbox app, constrain API OAuth scopes to metadata-read only, document the broader app access type as a residual risk, and obtain explicit approval. Do not move or copy user files to make an App Folder design work. Prefer a narrower supported shared-folder authorization if it can meet the exact target requirement without crossing namespace boundaries.

OAuth authorization must be performed by the user through Dropbox's official consent flow. Store the resulting refresh credential only on the VPS in a dedicated protected credential location accessible to the runner identity; never place it in Git, Notion, task JSON, chat, shell history, reports, or logs. Do not create the app, request consent, or store credentials as part of this design stage.

## 6. Common measurement semantics

For each target independently, return:

- provider and stable target ID;
- approved target label;
- status (`success`, `failed`, or `incomplete`);
- UTC measurement timestamp;
- total bytes and threshold comparison only after a complete successful scan;
- counts where meaningful;
- a stable sanitized error code for failure/incomplete states.

The threshold remains strictly greater than 100,000,000 bytes; exactly 100,000,000 bytes is not an exceedance. A failed/incomplete scan has `total_bytes=null` and `threshold_exceeded=null`. Do not leak raw API responses, paths outside the approved label, account identifiers, access tokens, or exception messages into reports or the journal.

## 7. Journal, reports, and recovery

- Reuse the current workflow and append-only JSONL helper after reviewing their contracts against the runner's chosen journal directory.
- Keep task outcome and journal persistence outcome separate. If the append fails, report `journal_status=failed`; do not claim the run was durably recorded.
- Do not automatically retry a measurement after an uncertain interruption; a human should decide whether a new run is appropriate.
- Backup, retention, rotation, and recovery policy require a separate design. Never truncate or overwrite the append-only journal.
- Do not put OAuth tokens, API response bodies, filenames, or unnecessary personal metadata into the journal.

## 8. Implementation sequence and current status

The following code-only stages are implemented and covered by synthetic tests:

1. Dropbox result contract and stable error mapping using SDK-shaped models and fake objects.
2. Recursive metadata pagination and byte aggregation, including incomplete-page handling, cursor safeguards, rate-limit/error mapping, and fail-closed mounted-folder handling. No content-download operation is exposed.
3. Fixed task composition for the approved VPS and Dropbox target contracts, with explicit provider injection and no dynamic imports or task-controlled code paths.
4. A confirmation-gated manual-runner library function with exact task/target/threshold preflight and exit codes, plus the separate `hostvds-monitor-manual` console entry point. The production composition is fixed to the approved VPS and Dropbox providers; it rejects root execution, requires the effective OS username `dc-agent`, rejects unexpected hostnames, validates the explicit credential file, and creates the Dropbox SDK client lazily. The existing CLI remains read-only.
5. A strict Dropbox credential-file loader and SDK client-construction helper. The loader requires an explicit absolute path, checks path components without following symlinks, validates file ownership/mode/link count/size, rejects duplicate JSON keys, and sanitizes errors. The official SDK is pinned as a runtime dependency. The helper is wired only into the confirmation-gated production composition; no real credentials have been provisioned.
6. Synthetic tests cover adapter normalization, fake-client pagination, independent provider results, confirmation/preflight failures, journal persistence, report behavior, and credential-file safety. They do not prove live provider compatibility or live filesystem permissions.

Remaining stages require separate reviewed work:

7. Confirm Dropbox folder identity and verify that the authenticated account's quota is the quota charged for `/TempFile.org`. Confirm app access type and the required read-only scopes, then request separate approval before OAuth consent, provisioning a credential file, VPS permission checks, deployment, or live scan.

Do not combine these steps into one large change. Do not enable scheduling in these implementation PRs.

## 9. Approval gates before any live operation

The following are distinct approvals; approval of this ADR is not approval of any of them:

- Confirm the exact Dropbox account and folder identity for `/TempFile.org`.
- Approve the Dropbox app access type and metadata-only OAuth scopes after explaining residual access.
- Approve the credential storage location and user authorization flow.
- Approve a read-only permission check for the chosen VPS service identity against `/srv/temp-convert/`.
- Approve creation of a dedicated runner state directory and any service identity changes, if needed.
- Approve installation/deployment of code or dependencies on the VPS.
- Approve a first live read-only run for the named task.
- Approve any scheduler/timer separately, including timezone, frequency, overlap prevention, logging, and failure notification policy.

Until each relevant gate is explicitly approved, remain in GitHub-only design and synthetic testing.

## 10. Explicit non-goals

This ADR does not authorize or implement: VPS/Dropbox connections, OAuth app creation or consent, credential storage, SSH setup, server package installation, users/groups/ACL changes, state-directory creation or permission changes, systemd services/timers, live folder traversal, monitoring execution, alerts, or any data mutation.


## 11. Credential loader implementation boundary

The new `dropbox_credentials.py` module accepts an explicit credential path and constructs a Dropbox SDK client from the three required values (`app_key`, `app_secret`, `refresh_token`). The JSON file must be owned by the effective runner user, have mode `0600` or `0400`, be a single-link regular file, and reside in a non-writable real parent directory. Path components are opened without following symlinks; duplicate JSON keys and unknown/missing fields are rejected. The loader does not create files, change permissions, or select a default path. The SDK client helper constructs the client but does not make an API request. This module is used only by the separate confirmation-gated one-shot production composition; it is not wired into the existing read-only CLI or any timer. OAuth app setup, consent, real credential provisioning, network access, and live measurements remain unapproved.


## 12. One-shot command and production composition boundary

The separate `hostvds-monitor-manual` console command requires explicit `--config`, `--task-id`, `--journal`, `--credentials`, and `--confirm` arguments. It delegates to the existing confirmation-gated runner only after parsing; the runner validates the registry, exact approved task/targets/thresholds, and journal path before calling the adapter factory. The production composition rejects effective UID 0, resolves the effective UID through the OS account database and requires username `dc-agent`, requires the hostname to equal `server-r4ho75`, then validates the credential file before returning adapters. The hostname check is an accidental-misuse guard, not a cryptographic identity check. The Dropbox SDK client is created lazily only when the Dropbox provider runs and is closed after the scan when the SDK exposes a close method. The VPS provider remains fixed to `/srv/temp-convert/` and performs no shell/SSH/sudo operations. The existing `hostvds-monitor` CLI remains read-only. This code is not deployed; the example registry is disabled by default; no real credentials or journal path are provisioned; no live run or schedule is authorized.


## 13. Deployment plan boundary

`docs/vps-deployment-runbook.md` records a proposed directory/ownership layout and a staged deployment sequence. It is not an installation script and does not authorize creating `/etc/hostvds-monitor/`, `/var/lib/hostvds-monitor/`, a service unit, or a timer. The existing root-only `/var/lib/task-state/` remains unchanged. The `dc-agent` account is the approved runner identity and is enforced by username in production code. Its existence, group, and read permissions on `/srv/temp-convert/` must still be verified separately on the VPS; do not assume those permissions. Any permission check, package install, credential provisioning, deployment, and first live run requires its own explicit approval.
