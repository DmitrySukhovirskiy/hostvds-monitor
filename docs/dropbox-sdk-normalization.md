# Dropbox adapter contract — SDK normalization stage

## Scope

This stage adds a dependency-free normalization boundary for Dropbox SDK-shaped metadata and errors. It does not import the Dropbox SDK, create a client, perform OAuth, store credentials, make network calls, download content, or access VPS/Dropbox.

## Metadata normalization

- FileMetadata, FolderMetadata, and DeletedMetadata shapes are converted into the existing provider-neutral DropboxEntry contract.
- File sizes must be non-negative integers; booleans and numeric strings are rejected.
- Folder metadata carrying a sharing_info.shared_folder_id is marked as a mount boundary so the existing adapter fails closed.
- Unknown entry types and malformed pages are rejected as invalid_response; they are never silently counted as an empty folder.
- Cursor and has_more are validated before constructing a DropboxPage.

## Error normalization

The mapper inspects only exception class names, numeric HTTP status codes, and a narrow set of tagged-union predicates. It maps common authorization, permission, not-found, rate-limit, cursor-reset, and provider-unavailable cases to stable codes. It never copies exception messages or raw API payloads into the monitoring result.

Unrecognized errors map to api_unavailable. The caller can wrap the result with as_dropbox_api_error and pass that sanitized exception through the existing Dropbox client contract.

## Tests and safety

Tests use local fake SDK-shaped classes and synthetic exceptions only. No Dropbox package, OAuth, token, external service, or live API is involved. No CLI, runner, scheduler, VPS, or Dropbox integration is added.

## Future approval gates

A separate implementation and review must decide the exact supported Dropbox SDK version and verify its generated model/error shapes against pinned SDK fixtures. Only after that can a dedicated client wrapper be considered. Creating an app, granting OAuth access, storing credentials, identifying the real folder/account, or performing any live Dropbox call requires separate explicit approval.
