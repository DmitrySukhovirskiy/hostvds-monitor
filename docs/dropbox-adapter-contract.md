# Dropbox metadata adapter and integration contract

## Scope and implementation status

This document describes the provider-neutral Dropbox metadata measurement contract and how it is connected to the pinned SDK and the confirmation-gated production composition.

Implemented in code and covered by synthetic tests:

- Provider-neutral `DropboxPage` and `DropboxEntry` records and recursive cursor-pagination measurement.
- SDK model and error normalization.
- A fixed-path adapter around an explicitly injected SDK-shaped client.
- A pinned official Dropbox Python SDK dependency (`dropbox==12.2.5`) and a narrow SDK client wrapper.
- Strict quota-response validation and one-run threshold calculation.
- A private credential-file loader and SDK client-construction helper.
- A fixed production Dropbox provider, composed only by the separate confirmation-gated manual runner.

Not performed or authorized: Dropbox app creation/configuration, OAuth consent, real credential provisioning, live Dropbox API requests, VPS deployment, live measurements, or scheduling. Synthetic CI does not establish live account permissions or access-type suitability.

## Client boundary

The provider-neutral measurement adapter accepts a client implementing only:

- `list_folder(path, recursive=True)`
- `list_folder_continue(cursor)`

The client returns normalized `DropboxPage` and `DropboxEntry` records. The separate SDK client adapter translates the pinned SDK response models into these records and exposes only the narrow read-only operations required by the measurement layer. The SDK client itself is created by the production composition from an explicitly supplied credential file; it is not created by the provider-neutral adapter.

The adapter always requests the fixed `/TempFile.org` target recursively. The caller supplies a positive integer `threshold_bytes`; the adapter does not hard-code a threshold. The production composition obtains quota first and derives the effective threshold from the configured base plus `floor(95% * verified_free_bytes)`. Task JSON cannot override the folder path. Deleted entries fail closed as `concurrent_change`; folders contribute no bytes; file sizes must be non-negative integers. Mounted/shared-folder boundaries fail closed as unsupported.

## Pagination and completeness

Every cursor page is consumed until `has_more` is false. The SDK request explicitly includes deleted entries. Dropbox cursors are change pointers, not immutable snapshot tokens, so the adapter requires a valid `path_lower` for every entry, rejects repeated paths and deleted entries as `concurrent_change`, and performs a final continuation request to detect changes after the last page.

If a change or pagination failure is detected, the result is incomplete/failed with no total and no threshold comparison. The adapter does not retry automatically. An empty folder is a valid successful zero-byte result only when the initial complete page and final cursor verification are both empty and complete.

## Quota and threshold

Quota lookup is a prerequisite performed by the production provider before folder traversal. If `users_get_space_usage()` is unavailable or its allocation response is malformed, the scan is skipped and the target reports `quota_unavailable`.

- Individual accounts use `allocated - used`.
- Uncapped team accounts use team `allocated - used`.
- If a team member cap is configured, member usage is available only as a cached field without a freshness timestamp; the provider fails closed rather than using potentially stale member usage to increase the threshold.

The effective threshold is the configured Dropbox base threshold plus `floor(95% * verified_free_bytes)` for that invocation only. The optional CLI override changes only the base threshold in memory for one invocation. The VPS threshold is not changed. The threshold is report-only; it does not enforce an upload quota or prevent other clients from adding files.

## Stable error mapping and privacy

The adapter uses sanitized categories including `permission_denied`, `target_not_found`, `authorization_expired`, `rate_limited`, `api_unavailable`, `cursor_invalid`, `concurrent_change`, `unsupported_mount`, `invalid_response`, and `quota_unavailable`.

No raw exception text, API response body, filename, token, or account identifier is returned in `details`. Any failure or incomplete result has `total_bytes=null` and `threshold_exceeded=null`.

## Security and non-goals

- No content-download operation exists in the monitoring client protocol.
- No write, delete, move, share, or link-management operation exists.
- OAuth token exchange is isolated in the separate provisioning utility; it is not part of the metadata adapter or monitoring provider.
- The provisioning utility performs only the OAuth authorization-code exchange and credential-file creation. It does not call quota or file metadata endpoints.
- The monitoring production provider reads the explicit credential file, creates the SDK client lazily, calls quota before listing, and closes the client after the operation when supported.
- Tests use fake in-memory pages, fake SDK clients, synthetic exceptions, and temporary files. They do not read real credentials or contact Dropbox/VPS.

## Remaining approval gates

Before production use, confirm the authenticated Dropbox account and the exact identity/location of `/TempFile.org`. Then determine the narrowest viable Dropbox App access type. Do not assume App Folder or Full Dropbox: OAuth scopes do not reduce the broader access granted by the selected app access type. If the existing folder requires Full Dropbox access, explain and separately approve that residual access risk before app creation or OAuth consent.

Credential path/ownership, OAuth consent, VPS permission checks, directory provisioning, deployment, a first live read-only run, and any scheduler remain separate approvals. The existence of code and successful synthetic CI does not authorize any of these actions.
