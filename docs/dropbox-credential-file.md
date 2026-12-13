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
- The helper is wired only into the separate confirmation-gated `hostvds-monitor-manual` composition. It is not wired into the existing read-only CLI or any timer, and it has not been deployed to the VPS.
- The production Dropbox provider first calls `users_get_space_usage()` and validates the documented individual/team allocation fields. It then calculates `configured_limit_bytes + floor(free_bytes * 0.95)` and performs the complete metadata listing. If quota lookup or validation fails, it returns `quota_unavailable` and does not scan the folder. For team allocation without a per-member cap, usable free space is team remaining space. If a non-zero member cap is configured, member usage is exposed only as a cached value without a freshness timestamp; the provider fails closed with `quota_unavailable` and skips the folder scan. No credential file has been created and no client has contacted Dropbox. The production composition refuses to build adapters unless the local hostname is exactly `server-r4ho75`; this is an accidental-misuse guard, not a cryptographic host identity.
- Selecting a server path/owner, provisioning it, creating an app, granting consent, performing a live metadata request, and deploying the runner remain separate approval gates.

Synthetic tests use temporary private files and fake client factories. They do not read real credentials or make network requests.
