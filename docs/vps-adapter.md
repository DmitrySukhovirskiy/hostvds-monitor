# VPS read-only adapter

## Scope

The adapter in `src/hostvds_monitor/vps.py` is deliberately fixed to the approved target `/srv/temp-convert/`. It does not accept a path from the task registry or from a caller. The local no-follow walker in `measure.py` performs the measurement; the adapter does not invoke shell commands, SSH, sudo, or remote APIs.

## Result behavior

The adapter returns a structured `VPSMeasurementResult` with provider, target ID and label, UTC timestamp, status, counts, threshold, and a sanitized error category.

- A completed measurement returns `status="success"`; threshold exceedance is strictly greater than 100,000,000 bytes.
- Permission failures return `status="failed"` and `error_code="permission_denied"`.
- Missing targets return `target_not_found`.
- Other failures return a generic `measurement_failed` without exposing OS error text or paths.
- Failed measurements have `total_bytes=None` and `threshold_exceeded=None`; failure is never represented as a zero-byte or under-threshold result.

## Permission boundary

The adapter never attempts to repair permissions. It does not use sudo, alter ownership/groups/ACLs/modes, or retry a permission failure through another identity. The actual read/traverse permission of `dc-agent` on `/srv/temp-convert/` has not been checked as part of this code-only audit. If a separately approved read-only check or future run receives a permission error, report `permission_denied`; do not change permissions or fall back to another identity.

## Tests

`tests/test_vps.py` uses injected synthetic measurement outcomes. It does not inspect the real `/srv/temp-convert/` directory and does not connect to a VPS. Tests cover permission denial, success, threshold equality and exceedance, missing target, sanitized unexpected errors, and the fixed target.

## Not authorized by this implementation

This source-code change does not authorize or perform deployment, live directory scanning, VPS access, permission changes, Dropbox integration, scheduling, credentials, or service changes. GitHub Actions remains repository-only CI.
