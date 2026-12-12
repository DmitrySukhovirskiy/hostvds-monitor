# Security Policy

## 1. Scope and security posture

`hostvds-monitor` is a security-first monitoring project for the VPS `server-r4ho75`. The current Python component validates configuration only; it does not execute monitoring tasks. This document defines requirements for source code, task configuration, logs, automation, and any future integration with the VPS.

The repository is public. Treat every committed file as publicly readable. Do not rely on repository visibility as a security boundary.

## 2. Secrets and sensitive data

Never commit or publish:

- Passwords, API tokens, access keys, or recovery codes.
- SSH private keys or private key material of any kind.
- Browser cookies, session exports, or authentication headers.
- Live VPS configuration containing credentials or private network details that are not intended for publication.
- Personal data or operational logs containing secrets.

Use placeholders in examples, such as `REPLACE_WITH_VALUE`, and make clear that they are not real credentials.

Do not ask the user to paste secrets into chat, source files, issues, or logs. Do not print secret values in diagnostic output. If a secret is accidentally exposed, stop using it and advise the user to revoke or rotate it through the relevant provider; remove the exposed value from the repository history where appropriate.

## 3. Least privilege and access boundaries

- Use read-only access for monitoring wherever possible.
- Grant each integration only the permissions required for its specific task.
- Do not create or install SSH keys, access tokens, or service credentials as part of the initial implementation.
- Do not connect the VPS to GitHub Actions.
- Do not expose an SSH endpoint or remote command runner through GitHub.
- Do not run arbitrary shell commands received from repository files, issues, pull requests, or workflow inputs.

Any future remote administration design requires a separate threat review, a narrowly scoped permission model, and explicit user approval before implementation.

## 4. VPS change control

The project must not modify the VPS unless the user has explicitly approved the particular change.

Without that approval, do not:

- Install, remove, or upgrade packages.
- Create or modify users, groups, SSH settings, or credentials.
- Change firewall rules, listening ports, certificates, or service configuration.
- Restart or stop services, or reboot the server.
- Delete, move, rename, or modify user files.

A monitoring check must report observations without attempting automatic remediation.

## 5. Task registry and input validation

- Execute only tasks present in the approved task registry.
- Enforce the limit of no more than three active tasks.
- Validate task IDs, enabled state, frequency, operation type, and all input values before execution.
- Restrict filesystem checks to the exact paths declared for that task.
- Resolve and validate paths before traversal; reject path traversal and paths outside the declared scope.
- Do not interpret task data as executable code or shell syntax.
- Reject unknown task types and unexpected configuration fields rather than guessing their meaning.

The initial task `VPS-DAILY-001` is intended to measure the sizes of `/srv/temp-convert/` on the VPS and `/TempFile.org` in Dropbox independently. Its threshold is 100,000,000 bytes per location. It must not change either location.

The current validator accepts only the explicitly approved provider/path pairs and rejects unknown fields. This is input validation, not proof that the eventual filesystem or cloud-storage adapter is safe; those adapters require separate design and tests.

## 6. GitHub Actions and CI

GitHub Actions is currently used only for repository-level unit tests:

- The workflow has `contents: read` permission.
- It runs tests against synthetic fixtures.
- It does not connect to the VPS or Dropbox.
- It does not retrieve live credentials, execute remote commands, or perform administrative actions.
- No workflow secrets for VPS access are configured or required.

Treat pull-request content, issue text, commit messages, and workflow inputs as untrusted data. Do not interpolate untrusted values into shell commands.

## 7. Logging, privacy, and recovery

Execution records should contain only the information needed for auditability:

- Task ID and UTC start/finish timestamps.
- Outcome: `success`, `failed`, `skipped`, or `interrupted`.
- Checks performed and measured values relevant to the task.
- A concise error or skip reason, with secrets and sensitive values redacted.

Do not log passwords, tokens, private keys, cookies, or full environment dumps.

On the VPS, preserve the protected state directory permissions: directories owned by `root:root` with mode `0700`, and state/journal files owned by `root:root` with mode `0600`. Keep backups within the protected state directory.

Normal execution history is append-only. Record corrections as new entries rather than silently rewriting past results.

## 8. Dependencies and code changes

- Keep dependencies minimal and use maintained packages from trusted sources.
- Pin or constrain dependency versions when the project reaches a reproducible build stage.
- Review dependency changes before merging.
- Do not execute downloaded scripts or install software on the VPS as part of CI.
- Add tests for path validation, malformed configuration, task limits, and failure handling before enabling any new task type.

## 9. Security issue handling

Do not publish exploitable details, credentials, or private server data in public issues. For a suspected exposure, stop the affected operation, preserve relevant non-sensitive evidence, and notify the repository owner privately. Revoke exposed credentials at their source before relying on repository cleanup.

## 10. Current implementation boundary

The current implementation is limited to parsing and validating the task registry, with synthetic unit tests executed by repository-only GitHub Actions. It does not measure live directories, access VPS/Dropbox, schedule tasks, or change any files or services. Any expansion of privileges or scope must be documented and approved before implementation.
