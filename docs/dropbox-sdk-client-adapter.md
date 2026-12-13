# Dropbox SDK client adapter boundary

## Purpose

`src/hostvds_monitor/dropbox_sdk_client.py` adapts an explicitly injected,
SDK-shaped client object to the monitoring layer's narrow read-only protocol.
The adapter itself does not import the Dropbox SDK, instantiate
`dropbox.Dropbox`, read environment variables, accept credentials, start OAuth,
or create a network connection. Client construction belongs to the separate
production composition in `production.py`.

The adapter exposes only three operations:

- `users_get_space_usage()` for account quota lookup;
- `files_list_folder()` for metadata listing;
- `files_list_folder_continue()` for metadata pagination.

Quota lookup requires OAuth scope `account_info.read`; listing requires
`files.metadata.read`. There are no download, upload, delete, move, share, or
account-discovery methods.

## Pinned SDK method surface

The compatibility target is the pinned runtime dependency `dropbox==12.2.5`.
The wrapper uses the generated client methods:

- `users_get_space_usage()` — read-only account quota lookup; no arguments;
- `files_list_folder(path, recursive=True, include_mounted_folders=True, include_deleted=True)`;
- `files_list_folder_continue(cursor)`.

The initial path is fixed to `/TempFile.org`; callers cannot select another
path or disable recursive traversal. Mounted folders and deleted entries are
explicitly included in the metadata response. This lets the normalizer detect
namespace boundaries and lets the measurement layer fail closed on deletions
or concurrent changes instead of silently reporting a stale total.

Each metadata response is normalized through `normalize_sdk_page`. SDK
exceptions are converted to stable `DropboxAPIError` codes through
`as_dropbox_api_error`; provider response bodies and raw exception text are
not copied into contract errors. Quota responses are validated separately by
`dropbox_quota.py`; unknown or malformed allocation variants fail closed.

Individual accounts use `IndividualSpaceAllocation.allocated - SpaceUsage.used`.
Team accounts without a per-member cap use `TeamSpaceAllocation.allocated -
TeamSpaceAllocation.used`. If `user_within_team_space_allocated` is non-zero,
Dropbox exposes member usage only in `user_within_team_space_used_cached`. The
API describes this as an accurate cached calculation but supplies no freshness
timestamp in the response. The monitor therefore fails closed with
`quota_unavailable` and skips the folder scan rather than using a potentially
stale value to increase the threshold.

## Production composition

The separate confirmation-gated `hostvds-monitor-manual` path uses
`production.py` to validate the explicit credential file and construct the
official SDK client lazily when the Dropbox provider is invoked. It first
calls `users_get_space_usage()`, derives the one-run threshold from the
configured base plus 95% of verified free quota, and only then starts the
metadata listing. If quota lookup or validation fails, it reports
`quota_unavailable` and skips the folder scan. The client is closed after
the provider operation when the SDK exposes `close()`.

This composition is code-complete but has not been authorized or used for a
live Dropbox connection. No real credentials, OAuth consent, app permissions,
or VPS deployment have been configured. The existing `hostvds-monitor`
read-only CLI does not use this production composition; no scheduler is wired
to it.

## Tests

`tests/test_dropbox_sdk_client.py` uses an in-memory fake exposing the three
SDK method names and pinned generated SDK model objects. It verifies the
fixed recursive path, explicit mount/deleted-entry inclusion, path normalization,
quota method exposure, cursor pagination and final cursor verification,
sanitized HTTP failures, incomplete pagination, and fail-closed shared-folder
handling. Separate production tests use fake client
factories to verify lazy construction, quota-before-scan ordering, failure
short-circuiting, and client cleanup.

CI installs the exact pinned SDK dependency and runs the synthetic test suite.
Tests do not create an authenticated Dropbox client or make network requests.

## Explicit non-goals and approval gates

The adapter does not provide content download or any mutation operation.
Creating/configuring a Dropbox app, selecting App Folder versus Full Dropbox
access, granting OAuth consent, provisioning real credentials, making a live
quota or metadata request, confirming that the authenticated account's quota
is the one charged for the shared `/TempFile.org` folder, and deploying or
running the command on the VPS are separate approval gates. None is authorized
by the existence of this code or by synthetic CI success.
