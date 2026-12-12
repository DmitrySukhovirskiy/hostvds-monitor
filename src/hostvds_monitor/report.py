"""Deterministic plain-text reports from sanitized task-run records."""
from __future__ import annotations

from typing import Any, Mapping

from .journal import sanitize_run_record


def _single_line(value: str) -> str:
    """Escape control characters so untrusted labels cannot forge report lines."""
    return "".join(char if char.isprintable() else f"\\u{ord(char):04x}" for char in value)


def format_run_report(record: Mapping[str, Any]) -> str:
    """Format one validated run without including free-form adapter details."""
    clean = sanitize_run_record(record)
    lines = [
        f"Task: {_single_line(clean['task_id'])}",
        f"Status: {clean['status'].upper()}",
        f"Started (UTC): {clean['started_at_utc']}",
        f"Finished (UTC): {clean['finished_at_utc']}",
        "Targets:",
    ]
    if not clean["target_results"]:
        lines.append("- No target results.")
    for item in clean["target_results"]:
        raw_label = item.get("target_label") or item.get("target_id") or "unnamed target"
        label = _single_line(raw_label)
        status = item["status"].upper()
        lines.append(f"- {label}: {status}")
        if item["status"] == "success":
            lines.append(f"  Total bytes: {item.get('total_bytes')}")
            lines.append(f"  Threshold bytes: {item.get('threshold_bytes')}")
            lines.append(f"  Threshold exceeded: {item.get('threshold_exceeded')}")
        elif item.get("error_code"):
            lines.append(f"  Error: {_single_line(item['error_code'])}")
    return "\\n".join(lines)
