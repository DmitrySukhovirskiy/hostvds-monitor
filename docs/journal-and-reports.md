# Append-only journal and task reports

## Scope

The journal and report modules are connected by an explicitly called library
workflow. This does not create a CLI execution command, scheduler, service,
notification channel, network connection, or live VPS/Dropbox integration.

## JSONL journal

`hostvds_monitor.journal.append_run_record(path, record)` validates and sanitizes
a run, removes free-form adapter details, and appends one UTF-8 JSON object
followed by a newline.

- Existing records are never truncated or replaced.
- The journal target must be a regular file; symbolic-link targets are rejected
  where the platform supports `O_NOFOLLOW`.
- The file is created with mode `0600` and reset to that mode on append.
- Parent directories are not created. The caller must select an existing,
  trusted directory and control its ownership and permissions.
- A non-success target cannot retain a numeric size or threshold comparison.
- Unknown top-level fields and free-form adapter details are not persisted.

The future server-side location remains a proposal under
`/var/lib/task-state/history/`; this code does not create or write there.

## Explicit task workflow

`hostvds_monitor.workflow.run_task_with_journal(...)` is a library-level
orchestrator for one caller-requested task:

1. It calls the existing coordinator with the task and explicitly injected
   adapter mapping.
2. It converts the result to the documented run-record shape.
3. It renders a deterministic report from that in-memory record.
4. It attempts one append to the exact journal path supplied by the caller.

The workflow does not load or validate a registry file itself; callers must
validate the task before invoking it. It does not discover adapters, create
parent directories, retry, schedule, or access external services.

If the journal append fails with an I/O or record-validation error, the
workflow returns the task result and report with
`journal_status="failed"` and the sanitized code
`journal_error_code="journal_write_failed"`. The task outcome and persistence
outcome remain separate; callers must not claim the record was saved.

## Report format

`hostvds_monitor.report.format_run_report(record)` produces deterministic
plain text from the same validated, sanitized record. It shows task status,
UTC start/finish times, each target's independent status, successful measurements,
threshold, and a short error code when available. It does not include free-form
error details.

The workflow returns this report as text; it does not write a separate report
file. The existing CLI `report` command remains a read-only renderer for a
previously existing JSON run-record file and does not execute tasks or write
journal entries.

## Validation

Tests use synthetic records, fake adapters, and temporary directories. They do
not access the VPS, Dropbox, Notion, or external services. GitHub Actions remains
repository-only CI. Deployment, persistence on the real server, and scheduled
execution require separate explicit approval.
