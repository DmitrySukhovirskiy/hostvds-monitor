# Manual one-shot runner approval contract

- Status: Separate confirmation-gated one-shot entry point implemented; live execution remains unapproved.
- Scope: code and contract. The entry point is not deployed or configured with real credentials and this document does not authorize a live run.

## Current boundary

The existing `hostvds-monitor` CLI remains read-only. Its `tasks`, `validate`, and `report` commands must not change behavior.

The separate `hostvds-monitor-manual` entry point implements this contract. It requires explicit paths and a one-time `--confirm` switch. It is not scheduled and must only be deployed/run after the separate approval gates below are satisfied.

## Invocation contract

The runner requires all of these arguments:

- `--config PATH`: one operator-selected registry file; no implicit search or fallback.
- `--task-id ID`: one exact task identifier; no run-all mode, wildcard, or default task.
- `--journal PATH`: one explicit append-only journal path; no default path and no automatic parent-directory creation.
- `--credentials PATH`: one explicit private Dropbox credential JSON file path; no default path or environment fallback.
- Optional `--dropbox-threshold-bytes N`: positive integer one-run override of the configured/base Dropbox threshold in bytes; if omitted, the Dropbox target's registry value is used. The effective threshold is then calculated from verified free Dropbox quota as `base + floor(95% * free_bytes)`. It never changes the VPS threshold.
- `--confirm`: mandatory affirmative execution switch. Without it, the process must stop before reading credentials, constructing adapters, or calling providers.

No positional ambiguity, environment-variable override, interactive default-yes prompt, or task-controlled executable/module path is permitted. The command rejects unknown options and duplicate/conflicting inputs. The one-run override is applied only to an in-memory copy of the selected task and is never written to the registry or retained.

The command is registered separately as `hostvds-monitor-manual`; the existing `hostvds-monitor` command remains unchanged and read-only.

The production code rejects effective UID 0, resolves the effective UID through the operating system account database, and requires the resolved username to be exactly `dc-agent`. It also checks the exact hostname `server-r4ho75`. The numeric UID is intentionally resolved at runtime rather than hardcoded; a missing UID mapping or any other username is rejected before hostname validation or credential access. This pins the process identity by account name but does not prove that the account exists on the deployment VPS or has the required filesystem permissions; those remain separate deployment preflight checks.

## Required preflight order

Before any provider callable is invoked:

1. Parse arguments and require `--confirm`.
2. Read only the explicitly named registry file and validate the entire registry with the existing strict validator.
3. Select exactly one task by exact ID.
4. Reject unknown, disabled, or unsupported task selections before adapter construction.
5. Verify the selected task is the approved read-only directory-size operation and that its provider/target/path/threshold pairs exactly match the fixed contract.
6. Verify the explicit journal destination is configured and safe under the local policy. Do not create directories or change permissions as a side effect.
7. Reject effective UID 0; resolve that UID with the operating system account database and require the exact username `dc-agent`. Reject an unmapped UID or any other username before hostname validation, credential reads, or provider calls. Then verify the execution hostname is exactly `server-r4ho75`. The hostname check is an accidental-misuse guard, not a cryptographic host identity.
8. Validate the explicitly supplied Dropbox credential file using no-follow path traversal, ownership/mode/link-count/size checks, and strict JSON validation. Do not create or change the file.
9. Construct only the fixed, reviewed adapters in code. The Dropbox SDK client is created lazily when the Dropbox provider runs and closed after the scan when supported. Before listing `/TempFile.org`, it calls `users_get_space_usage()` (OAuth scope `account_info.read`), validates the quota response, and derives the temporary threshold. If quota is unavailable or malformed, or a team member cap relies on cached member usage without a freshness timestamp, the Dropbox scan is skipped and the target fails with `quota_unavailable`. Never import modules, instantiate classes, or execute commands named by registry data.
10. Execute that one task once, with no automatic retry.

A missing/invalid input, failed preflight, or absent confirmation must produce a non-zero exit and must not invoke either provider or append a run record.

## Confirmation semantics

`--confirm` is an explicit operator acknowledgement that the named task may execute once. It is not a blanket authorization for:

- other task IDs or repeated runs;
- Dropbox OAuth/app creation or credential setup;
- VPS permission, ownership, group, ACL, firewall, package, service, or state-directory changes;
- deployment or installation;
- timers, schedulers, daemons, retries, or unattended operation;
- any download, upload, write, delete, move, rename, sharing, or remediation action.

A live-run approval must identify the exact task, exact VPS and Dropbox targets, execution host/identity, credential scope and path, journal destination, and one-time nature of the run. Having this command installed does not satisfy that separate approval gate.

## Result and exit behavior

- Print the sanitized report and journal persistence outcome separately.
- Exit zero only when the task and every target completed successfully and the journal append succeeded.
- Exit non-zero for failed/incomplete targets, invalid configuration, preflight rejection, or journal persistence failure.
- Never represent denied, missing, interrupted, partial, or malformed measurements as zero.
- For failed/incomplete measurements, totals and threshold comparisons remain null.
- Do not print secrets, raw provider payloads, exception messages, account identifiers, or unapproved filesystem paths.
- Close provider clients/resources deterministically where the SDK exposes a close method. Do not retry automatically.

Threshold exceedance remains report-only; it must never trigger cleanup or modification.

## Synthetic test coverage

The implementation uses synthetic fixtures/fake adapters and must continue to prove at minimum:

- no `--confirm` means zero credential reads, zero provider calls, and no journal write;
- invalid registry, invalid journal path, wrong hostname, or invalid credential file means zero provider calls;
- unknown/disabled task ID means zero provider calls;
- exact task selection invokes only the two fixed providers once each;
- an optional Dropbox base-threshold override affects only that invocation and Dropbox target; the original registry file remains unchanged, and the next invocation without the flag uses its configured value; the effective threshold also uses only verified free Dropbox quota for that invocation;
- zero, negative, malformed, or duplicate threshold overrides are rejected before adapter construction;
- task JSON cannot select modules, commands, paths, or additional providers;
- failure of one provider does not suppress the other provider's independent result;
- incomplete/denied results never become zero;
- journal failure is reported distinctly and causes non-zero exit;
- report output is sanitized;
- existing `tasks`, `validate`, and `report` commands remain read-only;
- Dropbox SDK client construction and cleanup use local fake clients; no API request is made.

Tests must not read real credentials, use network access, call the VPS adapter against the live target, or perform a live measurement.

## Separate approval gates

The following are distinct decisions:

1. Confirm the Dropbox account and exact folder identity for `/TempFile.org`.
2. Approve the Dropbox app access type and metadata-only OAuth scope after explaining any residual access (particularly if Full Dropbox access is required).
3. Approve the exact credential file path, owner, and provisioning method; complete OAuth consent through Dropbox's official flow.
4. Approve a read-only permission check for the chosen VPS service identity against `/srv/temp-convert/`.
5. Approve creation of a dedicated journal/state directory and any service identity changes.
6. Approve installation/deployment of code or dependencies on the VPS.
7. Approve the first live read-only run for `VPS-DAILY-001`, identifying the exact journal destination and one-time nature.
8. Approve any scheduler/timer separately, including timezone, frequency, overlap prevention, logging, and failure notification policy.

Until the relevant gates are explicitly approved, do not deploy, provision credentials, connect to Dropbox, inspect the live VPS target, run the command, or enable scheduling.
