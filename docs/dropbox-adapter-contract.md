# Dropbox adapter contract — implementation stage 1

## Scope

This stage implements only a provider-neutral metadata result contract and a cursor-pagination loop over an injected client interface. It does not include an SDK, OAuth, credentials, network client, CLI command, runner composition, VPS integration, or live Dropbox access.

## Client boundary

The adapter accepts a client implementing only:

- `list_folder(path, recursive=True)`
- `list_folder_continue(cursor)`

The client returns normalized `DropboxPage` and `DropboxEntry` records. A future SDK wrapper must translate provider responses into these records and must not expose raw API payloads to the monitoring layer.

The adapter always requests the fixed `/TempFile.org` target recursively. The task registry cannot override the path. Deleted entries are ignored; folders contribute no bytes; file sizes must be non-negative integers. Mounted/shared-folder boundaries fail closed as unsupported.

## Pagination and completeness

Every cursor page is consumed until `has_more` is false. If a continuation fails, the result is `incomplete` with no total and no threshold comparison. The adapter does not retry automatically. An empty folder is a valid successful zero-byte result only when the initial complete page says `has_more=false`.

## Stable error mapping

The adapter uses sanitized categories: `permission_denied`, `target_not_found`, `authorization_expired`, `rate_limited`, `api_unavailable`, `cursor_invalid`, `unsupported_mount`, and `invalid_response`.

No raw exception text, API response body, filename, token, or account identifier is returned in `details`. Any failure or incomplete result has `total_bytes=null` and `threshold_exceeded=null`.

## Safety

- No content-download operation exists in the client protocol.
- No write, delete, move, share, or link-management operation exists.
- No automatic retry, credential storage, OAuth flow, or network setup is implemented.
- Tests use only fake in-memory pages and injected exceptions.
- No VPS, Dropbox, or other live service is contacted.

## Next stages

Before production use, implement and review a dedicated Dropbox SDK wrapper, confirm account and folder identity, select the narrowest viable app access model, obtain explicit OAuth approval, and keep credentials outside source control and logs. These are separate approval gates and are not part of this PR.
