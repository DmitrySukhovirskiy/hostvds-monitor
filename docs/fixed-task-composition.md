# Fixed task composition boundary

## Purpose

`src/hostvds_monitor/composition.py` adds a small library-level composition
function for the approved initial monitoring task. It connects the existing
strict registry validator, one-task selector, explicit provider map, and
existing journal/report workflow.

It is not a CLI command, scheduler, daemon, or production service entry point.

## Required inputs

The caller must supply all of the following:

- The complete registry as an in-memory mapping. The complete registry is
  validated before task selection or provider invocation.
- One exact task ID. Unknown or blank IDs are rejected; the function never
  chooses a task implicitly.
- Both provider callables through `ProviderAdapters(vps=..., dropbox=...)`.
  The composition map is fixed to these two provider keys; task JSON cannot
  name Python modules, functions, commands, or extra providers.
- An explicit journal path. The function does not choose a default path or
  create its parent directory.

There are no provider defaults, imports of provider implementation modules,
client factories, environment reads, credential lookup, or network setup.

## Execution semantics

- A disabled selected task is passed to the existing workflow and journaled
  as skipped without invoking either provider.
- An invalid registry or unknown task ID fails before either provider is called
  and before the journal is written.
- For an enabled task, both injected provider callables are evaluated
  independently in registry order. A failure from one provider does not prevent
  the other provider from producing its own result.
- Existing coordinator rules continue to reject mismatched provider/target/
  threshold results and clear totals for non-success outcomes.
- The existing workflow keeps measurement status separate from journal
  persistence status.

## Test-only boundary in this change

`tests/test_composition.py` uses in-memory fake dataclass results and temporary
journal files. It verifies exact provider composition, explicit task selection,
full-registry validation before calls, disabled-task behavior, independent
provider outcomes, and rejection of non-callable adapters.

No test invokes `measure_vps_directory`, constructs a Dropbox SDK client,
loads credentials, reads a live task file, contacts the network, or accesses
the VPS/Dropbox.

## Not authorized or implemented

This change does not add a CLI execution command, a production composition
factory, automatic adapter discovery, Dropbox OAuth/client creation, a timer,
a service, deployment, or live measurements. The existing read-only CLI
remains unchanged. Real VPS/Dropbox access, permission checks, credential
storage, journal directory provisioning, deployment, and scheduling each
remain separate approval gates.
