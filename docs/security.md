# Security Policy

## 1. Scope and security posture

`hostvds-monitor` is a security-first project for the VPS `server-r4ho75`. The repository contains registry validation, local no-follow measurement, fixed-scope VPS and metadata-only Dropbox adapters, a pinned Dropbox SDK integration, strict credential-file loading, a separate interactive OAuth provisioning utility, an adapter-injected task coordinator, a sanitized journal/report library, an explicit journal workflow, and read-only and confirmation-gated CLIs. None is automatically scheduled or connected to a live VPS/Dropbox environment.

The repository is public. Treat every committed file as publicly readable. Do not rely on repository visibility as a security boundary.

## 2. Secrets and sensitive data

Never commit passwords, API tokens, access keys, recovery codes, SSH private keys, cookies, authentication headers, or private operational data. Do not ask the user to paste secrets into chat, source files, issues, or logs. Use placeholders in examples. If a secret is exposed, stop using it and advise revocation/rotation at its source.

## 3. Least privilege and access boundaries

- Use read-only access for monitoring wherever possible.
- Grant each integration only the permissions required for its task.
- The separate Dropbox provisioning utility is implemented but has not been installed or run. It exchanges an authorization code and creates a protected local credential file; it does not scan folders or invoke monitoring APIs.
- The credential loader reads only an explicitly supplied private file. The production Dropbox provider constructs its SDK client lazily and exposes only quota and metadata-listing operations.
- Do not connect the VPS to GitHub Actions.
- Do not expose an SSH endpoint or remote command runner through GitHub.
- Do not run arbitrary shell commands received from repository files, issues, pull requests, or workflow inputs.
- The coordinator and workflow invoke only adapters explicitly passed by their caller; neither discovers or imports a live adapter automatically.
- The workflow writes only to the exact journal path explicitly supplied by its caller; it does not create parent directories.
- The existing `hostvds-monitor` CLI remains read-only. The separate `hostvds-monitor-manual` command requires explicit paths and `--confirm`, validates the task/journal/credentials, and refuses production composition when running as root, unless the effective OS username is exactly `dc-agent`, or unless the hostname is `server-r4ho75`.

Any remote administration design requires a separate threat review, narrowly scoped permissions, and explicit user approval before implementation.

## 4. VPS change control

The project must not modify the VPS unless the user has explicitly approved the particular change. Without that approval, do not install/upgrade packages, create or modify users/groups/credentials, change firewall/ports/certificates/services, restart or stop services, reboot, or modify user files.

A monitoring check must report observations without attempting automatic remediation.

## 5. Task registry and input validation

- Execute only tasks present in the approved registry.
- Enforce no more than three active tasks.
- Validate task IDs, enabled state, frequency, operation type, and all input values before execution.
- Restrict filesystem checks to exact approved paths.
- Do not interpret task data as executable code or shell syntax.
- Reject unknown task types and unexpected configuration fields.

The initial task `VPS-DAILY-001` measures `/srv/temp-convert/` on the VPS and `/TempFile.org` in Dropbox independently. The VPS threshold is fixed at 100,000,000 bytes. The Dropbox base threshold defaults to 104,857,600 bytes (100 MiB) and is temporarily increased by `floor(95% * verified_free_bytes)` for one run only. It must not change either location.

## 6. GitHub Actions and CI

GitHub Actions is used only for repository-level unit tests. The workflow has `contents: read`, uses synthetic fixtures, and does not connect to VPS or Dropbox, retrieve live credentials, execute remote commands, or perform administrative actions. No workflow secrets for VPS access are configured or required.

Treat pull-request content, issue text, commit messages, and workflow inputs as untrusted data. Do not interpolate untrusted values into shell commands.

## 7. Logging, privacy, and recovery

Future execution records should contain task ID, UTC timestamps, outcome, checks performed, measured values, and concise sanitized errors. Do not log secrets or full environment dumps. The protected VPS state directory, if used in a separately approved deployment, must preserve root-only access: directories `root:root` mode `0700`, files `root:root` mode `0600`.

The journal workflow returns the in-memory task result and sanitized report even when journal persistence fails. In that case it explicitly returns `journal_status=failed` and `journal_error_code=journal_write_failed`; callers must not treat the record as persisted. The existing `hostvds-monitor` CLI remains read-only and does not invoke this workflow; only the separate `hostvds-monitor-manual` command can invoke it after the required preflight and confirmation.

## 8. Dependencies and code changes

Keep dependencies minimal, review dependency changes, and add synthetic tests for new behavior before enabling a task type. Do not execute downloaded scripts or install software on the VPS as part of CI.

## 9. Security issue handling

Do not publish exploitable details, credentials, or private server data in public issues. For suspected exposure, stop the affected operation, preserve non-sensitive evidence, and revoke exposed credentials at their source before relying on repository cleanup.

## 10. Current implementation boundary

Implemented in source and covered by synthetic tests: configuration validation, no-follow local measurement, fixed-scope VPS adapter, Dropbox metadata measurement and pinned SDK adapter, strict credential-file loading, separate interactive OAuth provisioning utility, fixed production composition, adapter-injected coordinator, append-only journal helper, deterministic report formatter, explicit journal workflow, read-only CLI, and confirmation-gated one-shot runner.

Not performed or authorized: Dropbox app creation/configuration, OAuth consent, real credential provisioning, live Dropbox quota/metadata API requests, VPS deployment, live measurements, scheduler, alerts, or live state synchronization. The provisioning and runner commands are not approved for live execution. GitHub Actions remains repository-only CI. Code changes and synthetic tests do not authorize a live VPS run.
