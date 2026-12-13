"""Separate explicit operator entry point; the existing CLI stays read-only."""
from __future__ import annotations

import argparse
import sys
from typing import Sequence

from .manual_runner import main as run_confirmed_task
from .production import build_production_adapters


_OPTIONS = frozenset({"--config", "--task-id", "--journal", "--credentials", "--dropbox-threshold-bytes", "--confirm"})


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="hostvds-monitor-manual",
        description="Run exactly one approved read-only monitoring task once.",
        allow_abbrev=False,
    )
    parser.add_argument("--config", required=True, help="explicit approved task registry JSON path")
    parser.add_argument("--task-id", required=True, help="exact task identifier")
    parser.add_argument("--journal", required=True, help="explicit append-only JSONL path")
    parser.add_argument("--credentials", required=True, help="private Dropbox credential JSON path")
    parser.add_argument("--dropbox-threshold-bytes", type=int, help="one-run Dropbox threshold override in bytes; registry remains unchanged")
    parser.add_argument(
        "--confirm",
        action="store_true",
        help="required acknowledgement to execute this one named task once",
    )
    return parser


def _has_duplicate_options(argv: Sequence[str]) -> bool:
    seen: set[str] = set()
    for token in argv:
        if not token.startswith("--"):
            continue
        option = token.partition("=")[0]
        if option in _OPTIONS:
            if option in seen:
                return True
            seen.add(option)
    return False


def main(argv: Sequence[str] | None = None) -> int:
    """Parse explicit inputs, then delegate to the confirmation-gated runner."""
    raw_argv = list(sys.argv[1:] if argv is None else argv)
    if _has_duplicate_options(raw_argv):
        print("Error: duplicate_option", file=sys.stderr)
        return 2

    args = _parser().parse_args(raw_argv)
    forwarded = [
        "--config", args.config,
        "--task-id", args.task_id,
        "--journal", args.journal,
    ]
    if args.dropbox_threshold_bytes is not None:
        forwarded.extend(["--dropbox-threshold-bytes", str(args.dropbox_threshold_bytes)])
    if args.confirm:
        forwarded.append("--confirm")

    # The runner invokes this factory only after --confirm, registry, exact
    # task contract, and journal-path preflight have all succeeded.
    def adapter_factory(dropbox_threshold_bytes: int):
        return build_production_adapters(args.credentials, dropbox_threshold_bytes=dropbox_threshold_bytes)

    return run_confirmed_task(forwarded, adapter_factory=adapter_factory)


if __name__ == "__main__":
    raise SystemExit(main())
