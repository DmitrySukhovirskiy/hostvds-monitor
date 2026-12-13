# Dropbox adapter contract — pinned SDK compatibility

## Supported SDK version

The compatibility baseline for the official Dropbox Python SDK is pinned to
`dropbox==12.2.5` as a runtime dependency in `pyproject.toml`; tests use the same pin. The package requires Python
3.11 or newer; the repository's CI uses Python 3.11. The pin is intentionally
exact so generated model and exception compatibility does not drift silently.

The SDK package is a runtime dependency, but this repository still has no live
OAuth authorization, real credentials, or deployed Dropbox connection.

## Generated model compatibility

CI installs the pinned SDK and runs local tests against its generated
`FileMetadata`, `FolderMetadata`, `FolderSharingInfo`, `DeletedMetadata`,
and `ListFolderResult` classes. Quota tests validate the documented `SpaceUsage`, `SpaceAllocation`, `IndividualSpaceAllocation`, and `TeamSpaceAllocation` field shapes using synthetic objects. Tests also exercise the SDK's generated
`ListFolderContinueError`, `ListFolderError`, and `LookupError` unions.

## Exception compatibility

Tests use the pinned SDK's `AuthError`, `RateLimitError`, `HttpError`,
`InternalServerError`, and `ApiError` classes. Error instances contain only
synthetic request identifiers and payloads. Assertions verify stable sanitized
codes and ensure provider response text is not copied into contract errors.

## Safety boundary

All SDK objects and exceptions are constructed in-process. Tests do not create
a Dropbox client, perform OAuth, use credentials, contact Dropbox, read or
download file contents, or access the VPS. The existing pinned runtime dependency is reused; no additional package is added.
Any future client wrapper, OAuth setup, credential storage, or live API call
requires separate explicit approval.

## Updating the pin

A future SDK upgrade must update the exact pin and rerun the generated-model
and exception compatibility tests in CI. Review the official release notes
and API compatibility requirements before changing the version.
