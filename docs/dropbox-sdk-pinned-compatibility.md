# Dropbox adapter contract — pinned SDK compatibility

## Supported SDK version

The compatibility baseline for the official Dropbox Python SDK is pinned to
`dropbox==12.2.5` in `requirements-test.txt`. The package requires Python
3.11 or newer; the repository's CI uses Python 3.11. The pin is intentionally
exact so generated model and exception compatibility does not drift silently.

The pin is a test dependency only. This repository still has no production
Dropbox SDK client, OAuth flow, credentials, or network integration.

## Generated model compatibility

CI installs the pinned SDK and runs local tests against its generated
`FileMetadata`, `FolderMetadata`, `FolderSharingInfo`, `DeletedMetadata`,
and `ListFolderResult` classes. Tests also exercise the SDK's generated
`ListFolderContinueError`, `ListFolderError`, and `LookupError` unions.

## Exception compatibility

Tests use the pinned SDK's `AuthError`, `RateLimitError`, `HttpError`,
`InternalServerError`, and `ApiError` classes. Error instances contain only
synthetic request identifiers and payloads. Assertions verify stable sanitized
codes and ensure provider response text is not copied into contract errors.

## Safety boundary

All SDK objects and exceptions are constructed in-process. Tests do not create
a Dropbox client, perform OAuth, use credentials, contact Dropbox, read or
download file contents, or access the VPS. No production dependency is added.
Any future client wrapper, OAuth setup, credential storage, or live API call
requires separate explicit approval.

## Updating the pin

A future SDK upgrade must update the exact pin and rerun the generated-model
and exception compatibility tests in CI. Review the official release notes
and API compatibility requirements before changing the version.
