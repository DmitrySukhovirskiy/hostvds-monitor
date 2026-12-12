# Manual one-shot runner approval contract

- Status: Proposed interface contract only.
- Scope: documentation and review. This document does not add an execution command or authorize a live run.

## Current boundary

The existing `hostvds-monitor` CLI remains read-only. Its `tasks`, `validate`, and `report` commands must not change behavior. The library function `run_selected_task_with_journal` is callable Python code, not a supported operator interface.

A future runner must be implemented as a separate, explicit entry point. Do not silently add execution to the existing read-only CLI.

## Proposed invocation contract

The first operator-facing runner should accept all of these explicitly:

- `--config PATH`: one operator-selected registry file; no implicit search or fallback.
- `--task-id ID`: one exact task identifier; no run-all mode, wildcard, or default task.
- `--journal PATH`: one explicit append-only journal path; no default path and no automatic parent-directory creation.
- `--confirm`: mandatory affirmative execution switch. Without it, the process must stop before constructing adapters or calling providers.

No positional ambiguity, environment-variable override, interactive default-yes prompt, or task-controlled executable/module path is permitted. The command must reject unknown options and duplicate/conflicting inputs.

The exact command name and packaging mechanism remain implementation decisions for a later PR. This document does not add either.

## Required preflight order

Before any provider callable is invoked:

1. Parse arguments and require `--confirm`.
2. Read only the explicitly named registry file and validate the entire registry with the existing strict validator.
3. Select exactly one task by exact ID.
4. Reject unknown, disabled, or unsupported task selections before adapter construction.
5. Verify the selected task is the approved read-only directory-size operation and that its provider/target/path/threshold pairs exactly match the fixed contract.
6. Verify the explicit journal destination is configured and safe under the future runner's separately approved local policy. Do not create directories or change permissions as a side effect.
7. Construct only the fixed, reviewed adapters in code. Never import modules, instantiate classes, or execute commands named by registry data.
8. Execute that one task once, with no automatic retry.

A missing/invalid input, failed preflight, or absent confirmation must produce a non-zero exit and must not invoke either provider or append a run record.

## Confirmation semantics

`--confirm` is an explicit operator acknowledgement that the named task may execute once. It is not a blanket authorization for:

- other task IDs or repeated runs;
- Dropbox OAuth/app creation or credential setup;
- VPS permission, ownership, group, ACL, firewall, package, service, or state-directory changes;
- deployment or installation;
- timers, schedulers, daemons, retries, or unattended operation;
- any download, upload, write, delete, move, rename, sharing, or remediation action.

A later live-run approval must identify the exact task, exact VPS and Dropbox targets, execution host/identity, credential scope, journal destination, and one-time nature of the run. This interface design does not satisfy that separate approval gate.

## Result and exit behavior

- Print the sanitized report and journal persistence outcome separately.
- Exit zero only when the task and every target completed successfully and the journal append succeeded.
- Exit non-zero for failed/incomplete targets, invalid configuration, preflight rejection, or journal persistence failure.
- Never represent denied, missing, interrupted, partial, or malformed measurements as zero.
- For failed/incomplete measurements, totals and threshold comparisons remain null.
- Do not print secrets, raw provider payloads, exception messages, account identifiers, or unapproved filesystem paths.
- Close provider clients/resources deterministically. Do not retry automatically.

Threshold exceedance remains report-only; it must never trigger cleanup or modification.

## Test requirements before implementation

A later implementation PR must use synthetic fixtures/fake adapters and prove at minimum:

- no `--confirm` means zero provider calls and no journal write;
- invalid or partially invalid registry means zero provider calls;
- unknown/disabled task ID means zero provider calls;
- exact task selection invokes only the two fixed providers once each;
- task JSON cannot select modules, commands, paths, or additional providers;
- failure of one provider does not suppress the other provider's independent result;
- incomplete/denied results never become zero;
- journal failure is reported distinctly and causes non-zero exit;
- report output is sanitized;
- existing `tasks`, `validate`, and `report` commands remain read-only.

Tests must not instantiate a real Dropbox SDK client, read credentials, use network access, call the VPS adapter, or perform a live measurement.

## Separate approval gates

Implementation of an execution entry point, provisioning a journal directory, creating/authorizing a Dropbox app, storing credentials, checking VPS permissions, deploying code, performing a first live run, and enabling scheduling are separate decisions. None is approved by this design contract.

Until those approvals are separately granted, work remains limited to GitHub code review, documentation, and synthetic tests.
