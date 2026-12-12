# Dropbox SDK client adapter boundary

## Purpose

`src/hostvds_monitor/dropbox_sdk_client.py` adapts an explicitly injected,
SDK-shaped client object to the existing `DropboxClient` protocol. It does
not import the Dropbox SDK, instantiate `dropbox.Dropbox`, read environment
variables, accept credentials, start OAuth, or create a network connection.

The only exposed operations are metadata listing and cursor continuation.
There are no download, upload, delete, move, share, or account-discovery
methods.

## Pinned SDK method surface

The compatibility target is the test-only dependency `dropbox==12.2.5`.
The wrapper uses the generated client methods:

- `files_list_folder(path, recursive=True, include_mounted_folders=True)`
- `files_list_folder_continue(cursor)`

The initial path is fixed to `/TempFile.org`; callers cannot select another
path or disable recursive traversal. Mounted folders are explicitly included
in the metadata response so the normalizer can identify shared-folder
boundaries. The existing measurement adapter then fails closed on a mount.

Each SDK response is normalized through `normalize_sdk_page`. SDK exceptions
are converted to stable `DropboxAPIError` codes through
`as_dropbox_api_error`; provider response bodies and raw exception text are
not copied into the contract error.

## Tests

`tests/test_dropbox_sdk_client.py` uses an in-memory fake exposing only the
two SDK method names. It verifies fixed path/recursive arguments, explicit
mount inclusion, cursor pagination, integration with the existing
metadata-only measurement, sanitized HTTP failures, incomplete pagination,
and fail-closed shared-folder handling.

The generated SDK model and exception compatibility tests continue to run
against the exact test pin. CI is the only environment that installs the
Dropbox SDK dependency.

## Explicit non-goals and approval gates

This is an adapter boundary, not a production connection. It is not wired into
the task runner, CLI, scheduler, or deployment. No real Dropbox client is
created or passed to it in this change. OAuth app creation, consent, token
handling/storage, a real SDK client factory, any live Dropbox API request,
and any VPS access or measurement require separate explicit approval.
