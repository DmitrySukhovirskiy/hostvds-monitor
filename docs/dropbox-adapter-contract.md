# Dropbox adapter contract — implementation stage 1

## Scope

This stage implements only a provider-neutral metadata result contract and a cursor-pagination loop over an injected client interface. It does not include an SDK, OAuth, credentials, network client, CLI command, runner composition, VPS integration, or live Dropbox access.

## Client boundary

The adapter accepts a client implementing only:

- `list_folder(path, recursive=True)`
- `list_folder_continue(cursor)`

The client returns normalized `DropboxPage` and `DropboxEntry` records. A future SDK wrapper must translate provider responses into these records and must not expose raw API payloads to the monitoring layer.

The adapter always requests the fixed `/TempFile.org` target recursively. The caller supplies a positive integer `threshold_bytes`; the adapter does not hard-code a threshold. The production composition derives this effective threshold from the configured base plus 95% of verified free Dropbox account space. The task registry cannot override the path. Deleted entries fail closed as `concurrent_change`; folders contribute no bytes; file sizes must be non-negative integers. Mounted/shared-folder boundaries fail closed as unsupported.

## Pagination and completeness

Every cursor page is consumed until `has_more` is false. The SDK request explicitly includes deleted entries. Dropbox cursors are also change pointers, not immutable snapshot tokens, so the adapter requires a valid `path_lower` for every entry, rejects repeated paths and deleted entries as `concurrent_change`, and performs one final continuation request to detect changes after the last page. If a change is detected, the result is `incomplete` with no total and no threshold comparison; retry is left to a later operator invocation. The adapter does not retry automatically. An empty folder is a valid successful zero-byte result only when the initial complete page and final cursor verification are both empty and complete.

## Stable error mapping

The adapter uses sanitized categories: `permission_denied`, `target_not_found`, `authorization_expired`, `rate_limited`, `api_unavailable`, `cursor_invalid`, `concurrent_change`, `unsupported_mount`, and `invalid_response`.

No raw exception text, API response body, filename, token, or account identifier is returned in `details`. Any failure or incomplete result has `total_bytes=null` and `threshold_exceeded=null`. Account quota lookup is a separate prerequisite: if `users/get_space_usage` is unavailable or its allocation response is malformed, the Dropbox scan is skipped and the target reports `quota_unavailable`; no temporary increase is applied. Individual accounts use `allocated - used`; uncapped team accounts use team `allocated - used`. If a team member cap is configured, the member usage field is cached and has no freshness timestamp in this response, so the provider fails closed rather than using potentially stale member usage to increase the threshold. The threshold is a report/alert threshold only; it does not enforce an upload quota or prevent other clients from adding files.

## Safety

- No content-download operation exists in the client protocol.
- No write, delete, move, share, or link-management operation exists.
- No automatic retry, credential storage, OAuth flow, or network setup is implemented.
- Tests use only fake in-memory pages and injected exceptions.
- No VPS, Dropbox, or other live service is contacted.

## Next stages

Before production use, implement and review a dedicated Dropbox SDK wrapper, confirm account and folder identity, select the narrowest viable app access model, obtain explicit OAuth approval, and keep credentials outside source control and logs. These are separate approval gates and are not part of this PR.
