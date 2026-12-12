# Append-only journal and task reports

## Scope

This stage adds local library functions only. It does not create a CLI, scheduler,
service, notification channel, network connection, or live VPS/Dropbox integration.

## JSONL journal

`hostvds_monitor.journal.append_run_record(path, record)` validates a completed
run, removes free-form adapter details, and appends one UTF-8 JSON object followed
by a newline.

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

## Report format

`hostvds_monitor.report.format_run_report(record)` produces deterministic
plain text from the same validated, sanitized record. It shows task status,
UTC start/finish times, each target's independent status, successful measurements,
threshold, and a short error code when available. It does not include free-form
error details.

## Validation

Tests use synthetic records and temporary directories. They do not access the
VPS, Dropbox, Notion, or external services. GitHub Actions remains repository-only
CI. Deployment, persistence on the real server, and scheduled execution require
separate explicit approval.
