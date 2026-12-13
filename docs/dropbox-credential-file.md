# Dropbox credential file contract

- Status: secure local loader and SDK client-construction helper implemented; no credentials or live connection configured.
- Scope: code and synthetic tests only. No OAuth consent, Dropbox app, VPS file, network request, or measurement.

## Credential file

The loader accepts only an explicitly supplied absolute path. There is no default path, environment-variable fallback, task-registry override, or automatic credential discovery.

The UTF-8 JSON object must contain exactly these three non-empty string keys:

- `app_key`
- `app_secret`
- `refresh_token`

Duplicate JSON keys, unknown/missing fields, whitespace-padded values, invalid UTF-8, excessive nesting, and files larger than 16 KiB are rejected. The loader never prints or includes secret values in its stable error codes. The credentials dataclass suppresses values from its representation.

## Filesystem checks

Before parsing, the loader opens each path component as a directory with no-follow semantics. It fails closed if the platform cannot provide the required flags and descriptor-relative operations.

The immediate parent must be a real directory, owned by root or the effective runner user, and not group/other writable. The credential file must be:

- a regular file, not a symlink, device, FIFO, or directory;
- owned by the effective user running the process;
- a single-link file;
- mode `0600` or `0400` (no group/other access or executable bits);
- no larger than 16 KiB.

The loader does not create directories/files, change permissions, or repair an unsafe file. Deployment must choose the exact path and provision it separately. The intended service model is a credential file owned by the dedicated runner identity, with a protected parent directory that the runner can traverse.

## Client construction

`create_dropbox_sdk_client()` reads the explicit credential file and constructs the official SDK client with its refresh token, app key, and app secret. It does not initiate an API request or OAuth flow by itself. A caller-supplied factory is available for synthetic tests; production code may omit it and use the pinned SDK.

The Dropbox SDK is now a pinned runtime dependency (`dropbox==12.2.5`), not merely a test dependency. The existing read-only measurement adapter remains restricted to metadata listing for `/TempFile.org`; it does not expose content download or mutation methods.

## Scope and approval boundaries

- Configure the Dropbox app for the narrowest applicable access type and exactly the required read scopes: `files.metadata.read` for `/TempFile.org` metadata and `account_info.read` for `users/get_space_usage`. The latter is required to calculate verified free account quota and the one-run threshold. Do not request content-write scopes. Whether App Folder or Full Dropbox access can reach the existing `/TempFile.org` location must be confirmed before app creation or authorization; Full Dropbox access is a residual-risk decision, not an assumed default.
- The user must complete the official Dropbox consent flow. Never paste the refresh token, app secret, or app key into chat, Git, Notion, task JSON, shell history, reports, or logs.
- `create_dropbox_sdk_client()` is used by the production Dropbox provider, which is available only through the separate confirmation-gated `hostvds-monitor-manual` composition. The standalone `hostvds-monitor-provision-dropbox` command described below only provisions the local credential file; it is not wired into the read-only CLI, the manual monitoring execution path, or any timer. Neither command has been deployed to the VPS.
- The production Dropbox provider first calls `users_get_space_usage()` and validates the documented individual/team allocation fields. It then calculates `configured_limit_bytes + floor(free_bytes * 0.95)` and performs the complete metadata listing. If quota lookup or validation fails, it returns `quota_unavailable` and does not scan the folder. For team allocation without a per-member cap, usable free space is team remaining space. If a non-zero member cap is configured, member usage is exposed only as a cached value without a freshness timestamp; the provider fails closed with `quota_unavailable` and skips the folder scan. No credential file has been created and no client has contacted Dropbox. The production composition refuses to build adapters unless the local hostname is exactly `server-r4ho75`; this is an accidental-misuse guard, not a cryptographic host identity.
- Selecting a server path/owner, provisioning it, creating an app, granting consent, performing a live metadata request, and deploying the runner remain separate approval gates.

Synthetic tests use temporary private files and fake client factories. They do not read real credentials or make network requests.


## Interactive provisioning helper (code-only implementation)

The separate `hostvds-monitor-provision-dropbox` command is implemented for a
future, explicitly approved provisioning session. It is not part of either
monitoring CLI and has not been installed or executed on the VPS.

- Run only from a trusted interactive root terminal after the proposed
  `/etc/hostvds-monitor/` directory exists with owner `root:dc-agent` and
  mode `0750`. Root is used only to create the protected file and assign its
  owner; the monitoring runner remains the unprivileged `dc-agent` account.
- The helper refuses non-root execution, non-interactive terminals, missing
  runner accounts, unsafe parent directories, and an existing destination.
  It does not create directories, overwrite credentials, or change parent
  directory permissions.
- It prompts for the public App Key, hides App Secret input, prints a Dropbox
  authorization URL for the user to open, then hides the one-time authorization
  code input. No secret or code is accepted in command-line arguments.
- The authorization request asks for offline access and exactly
  `account_info.read` plus `files.metadata.read`; no redirect URI is used.
  HTTP redirects are rejected during token exchange so the Basic-auth header
  cannot be forwarded to another endpoint. The helper exchanges the code only
  at Dropbox's OAuth token endpoint. It
  does not call Dropbox account, quota, or file metadata APIs.
- The refresh token is never printed. The helper creates the destination with
  exclusive/no-follow semantics, verifies a single-link regular file owned by
  `dc-agent:dc-agent` with mode `0600`, and refuses to replace an existing
  file. The protected parent remains root-managed. Error output is reduced to
  stable codes and does not include provider response bodies or exception text.
- The existing credential loader remains responsible for validating the file
  again when the monitoring runner is later invoked.

This command's code and synthetic tests do not authorize running it, granting
OAuth consent, generating/using the App Secret, creating the credential file,
or making a live monitoring request. Each remains a separate approval gate.
