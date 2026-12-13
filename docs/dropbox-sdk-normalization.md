# Dropbox SDK normalization and integration status

## Current implementation

The dependency-free `dropbox_sdk.py` module normalizes SDK-shaped metadata and exceptions into the provider-neutral Dropbox contract. The pinned official SDK integration is implemented separately in `dropbox_sdk_client.py`; the runtime dependency is exactly `dropbox==12.2.5`.

The SDK adapter exposes only the read-only operations required by the monitor: account quota lookup and fixed-path metadata listing/pagination. It does not expose content download or mutation operations. The production composition creates the SDK client lazily from an explicitly supplied private credential file.

## Metadata normalization

- `FileMetadata`, `FolderMetadata`, and `DeletedMetadata` shapes are converted into the existing provider-neutral `DropboxEntry` contract.
- File sizes must be non-negative integers; booleans and numeric strings are rejected.
- Folder metadata carrying a `sharing_info.shared_folder_id` is marked as a mount boundary so the existing adapter fails closed.
- Unknown entry types and malformed pages are rejected as `invalid_response`; they are never silently counted as an empty folder.
- Cursor and `has_more` are validated before constructing a `DropboxPage`.

## Error normalization

The mapper inspects exception class names, numeric HTTP status codes, and a narrow set of tagged-union predicates. It maps common authorization, permission, not-found, rate-limit, cursor-reset, and provider-unavailable cases to stable codes. It never copies exception messages or raw API payloads into the monitoring result.

Unrecognized errors map to `api_unavailable`. The caller can wrap the result with `as_dropbox_api_error` and pass that sanitized exception through the existing Dropbox client contract.

## Tests and safety

CI tests use local fake SDK-shaped classes, generated models from the pinned SDK, and synthetic exceptions. They do not create an authenticated Dropbox client, perform OAuth, use real credentials, contact Dropbox, read or download file contents, or access the VPS.

## Remaining approval gates

The SDK integration and its synthetic compatibility tests do not establish live account permissions or access-type suitability. Before app creation or OAuth consent, independently confirm the authenticated Dropbox account and the exact identity/location of `/TempFile.org`. Then determine the narrowest viable Dropbox App access type. Do not assume App Folder or Full Dropbox: OAuth scopes do not reduce the broader access granted by the selected app access type.

If the existing folder requires Full Dropbox access, explain and separately approve that residual access risk before app creation or authorization. OAuth consent, credential provisioning, VPS permission checks, deployment, and a first live read-only run remain separate approval gates.
