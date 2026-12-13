# Journal path security

- Status: local implementation and synthetic tests; no live runner approval.
- Scope: secure local path validation and append-only JSONL persistence only. Other project components and their separate approval gates are documented elsewhere.

## Accepted path contract

The manual runner accepts only an explicit absolute journal path. The path must not contain a parent-directory (`..`) component. The parent directory must already exist; the runner and journal module never create it.

Every component of the parent path is opened separately from the filesystem root with directory-only and no-follow flags. A symbolic link anywhere in the parent chain is rejected. The immediate parent directory must be owned by the effective user and must not be group- or other-writable.

If the journal already exists, it must be an owned, single-link regular file. Symlinks, directories, devices, FIFOs, hard-linked files, and files owned by another user are rejected. A newly created journal is created with mode 0600; an existing accepted journal is reset to 0600 before append.

## Race-resistant append

Validation uses directory file descriptors rather than checking path strings and then reopening through the path. The append operation independently reopens the parent chain with no-follow semantics and opens the final filename relative to the verified parent directory descriptor. The final file descriptor is checked with fstat before writing. This prevents a symlinked ancestor or final-component symlink from being followed during the append.

The preflight validation and append are intentionally separate: the append repeats the security checks and is authoritative. If the path changes between preflight and append, the append fails closed rather than following a changed symlink path.

Platforms without O_NOFOLLOW, O_DIRECTORY, or dir_fd support fail closed. No fallback to ordinary path-based open is permitted.

## Non-goals and remaining approval gates

- This journal subsystem does not provision a server-side journal directory or alter filesystem ownership/permissions.
- The proposed runner journal location is a separate `/var/lib/hostvds-monitor/` directory, not the existing root-only `/var/lib/task-state/` tree. See `docs/vps-deployment-runbook.md`; the proposal has not been applied.
- The journal subsystem does not create, import, or invoke VPS/Dropbox adapters. The separate monitoring application contains those adapters, but they are outside this document's scope.
- This module does not provision credentials, perform OAuth/network access, run measurements, schedule work, retry, or deploy software.
- `--confirm` remains an execution acknowledgement only; it is not authorization for a live run or for provisioning a journal location.

Before any future live execution, the operator must separately approve the execution host/identity and exact journal directory. The directory must exist and satisfy the ownership and permission policy above.
