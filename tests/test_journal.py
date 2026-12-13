"""Synthetic tests for the append-only JSONL journal."""
import json
import multiprocessing
import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from hostvds_monitor.journal import append_run_record, sanitize_run_record, validate_journal_path


RECORD = {
    "task_id": "VPS-DAILY-001",
    "status": "success",
    "started_at_utc": "2026-12-13T00:00:00Z",
    "finished_at_utc": "2026-12-13T00:00:01Z",
    "target_results": [{
        "provider": "vps",
        "target_id": "vps-temp-convert",
        "target_label": "/srv/temp-convert/",
        "status": "success",
        "measured_at_utc": "2026-12-13T00:00:01Z",
        "total_bytes": 123,
        "files_count": 2,
        "directories_count": 1,
        "skipped_symlinks": 0,
        "threshold_bytes": 100000000,
        "threshold_exceeded": False,
        "error_code": None,
        "details": "must not be persisted",
    }],
}


def _append_fragmented_records(journal_path, worker_id, record_count, barrier):
    real_write = os.write

    def fragmented_write(fd, data):
        time.sleep(0.001)
        return real_write(fd, data[:7])

    barrier.wait(timeout=15)
    with patch("hostvds_monitor.journal.os.write", side_effect=fragmented_write):
        for index in range(record_count):
            record = {
                **RECORD,
                "task_id": f"worker-{worker_id}-{index}",
                "status": "failed",
                "target_results": [],
            }
            append_run_record(journal_path, record)


class JournalTests(unittest.TestCase):
    def test_append_creates_private_file_and_one_json_line(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "history.jsonl"
            append_run_record(path, RECORD)
            lines = path.read_text(encoding="utf-8").splitlines()
            self.assertEqual(len(lines), 1)
            saved = json.loads(lines[0])
            self.assertEqual(saved["task_id"], "VPS-DAILY-001")
            self.assertNotIn("details", saved["target_results"][0])
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)

    def test_append_never_truncates_existing_records(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "history.jsonl"
            append_run_record(path, RECORD)
            append_run_record(path, RECORD)
            self.assertEqual(len(path.read_text(encoding="utf-8").splitlines()), 2)

    def test_failure_cannot_persist_numeric_measurement(self):
        failed = {**RECORD, "status": "failed", "target_results": [{
            **RECORD["target_results"][0], "status": "failed",
            "total_bytes": 0, "threshold_exceeded": False,
        }]}
        clean = sanitize_run_record(failed)
        self.assertIsNone(clean["target_results"][0]["total_bytes"])
        self.assertIsNone(clean["target_results"][0]["threshold_exceeded"])

    def test_rejects_unknown_top_level_fields(self):
        with self.assertRaises(ValueError):
            sanitize_run_record({**RECORD, "password": "never-store"})

    def test_rejects_non_utc_timestamp(self):
        with self.assertRaises(ValueError):
            sanitize_run_record({**RECORD, "started_at_utc": "2026-12-13T00:00:00+03:00"})

    def test_refuses_symlink_target(self):
        if not hasattr(os, "symlink") or not hasattr(os, "O_NOFOLLOW"):
            self.skipTest("symlink protection is unavailable on this platform")
        with tempfile.TemporaryDirectory() as tmp:
            real = Path(tmp) / "real.jsonl"
            link = Path(tmp) / "linked.jsonl"
            real.write_text("keep\n", encoding="utf-8")
            link.symlink_to(real)
            with self.assertRaises((OSError, ValueError)):
                append_run_record(link, RECORD)
            self.assertEqual(real.read_text(encoding="utf-8"), "keep\n")


    def test_rejects_symlinked_parent_component(self):
        if not hasattr(os, "O_NOFOLLOW") or not hasattr(os, "O_DIRECTORY"):
            self.skipTest("no-follow directory opens are unavailable")
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            real_parent = root / "real"
            real_parent.mkdir()
            alias = root / "alias"
            alias.symlink_to(real_parent, target_is_directory=True)
            with self.assertRaises(OSError):
                validate_journal_path(alias / "history.jsonl")
            with self.assertRaises(OSError):
                append_run_record(alias / "history.jsonl", RECORD)
            self.assertFalse((real_parent / "history.jsonl").exists())

    def test_rejects_hardlinked_existing_journal(self):
        if not hasattr(os, "link"):
            self.skipTest("hard links are unavailable")
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            journal = root / "history.jsonl"
            other = root / "other.txt"
            journal.write_text("keep\n", encoding="utf-8")
            os.link(journal, other)
            with self.assertRaises(ValueError):
                validate_journal_path(journal)
            with self.assertRaises(ValueError):
                append_run_record(journal, RECORD)
            self.assertEqual(other.read_text(encoding="utf-8"), "keep\n")

    def test_rejects_group_or_other_writable_parent(self):
        if not hasattr(os, "chmod") or not hasattr(os, "geteuid"):
            self.skipTest("POSIX ownership/mode checks are unavailable")
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            os.chmod(root, 0o777)
            try:
                with self.assertRaises(ValueError):
                    validate_journal_path(root / "history.jsonl")
            finally:
                os.chmod(root, 0o700)


    def test_success_run_requires_at_least_one_target_result(self):
        with self.assertRaises(ValueError):
            sanitize_run_record({**RECORD, "target_results": []})

    def test_success_run_rejects_failed_or_incomplete_target(self):
        for status in ("failed", "incomplete", "skipped"):
            with self.subTest(target_status=status):
                target = {
                    **RECORD["target_results"][0],
                    "status": status,
                    "total_bytes": None,
                    "threshold_exceeded": None,
                    "error_code": "measurement_failed" if status != "skipped" else None,
                }
                with self.assertRaises(ValueError):
                    sanitize_run_record({**RECORD, "target_results": [target]})

    def test_success_target_requires_complete_measurement_contract(self):
        target = RECORD["target_results"][0]
        required = (
            "measured_at_utc", "total_bytes", "files_count",
            "directories_count", "skipped_symlinks", "threshold_bytes",
            "threshold_exceeded",
        )
        for field in required:
            with self.subTest(missing=field):
                incomplete = {key: value for key, value in target.items() if key != field}
                bad = {**RECORD, "target_results": [incomplete]}
                with self.assertRaises(ValueError):
                    sanitize_run_record(bad)

    def test_success_target_rejects_invalid_measurement_values(self):
        invalid_cases = (
            ("measured_at_utc", "2026-12-13T00:00:01+03:00"),
            ("measured_at_utc", "2026-12-13\\n00:00:01Z"),
            ("measured_at_utc", "2026-12-13\\t00:00:01Z"),
            ("measured_at_utc", "2026-12-13 00:00:01Z"),
            ("total_bytes", True),
            ("files_count", -1),
            ("directories_count", False),
            ("skipped_symlinks", -1),
            ("threshold_bytes", 0),
            ("threshold_bytes", True),
            ("threshold_exceeded", 0),
            ("error_code", "measurement_failed"),
        )
        for field, value in invalid_cases:
            with self.subTest(field=field, value=value):
                bad_target = {**RECORD["target_results"][0], field: value}
                bad = {**RECORD, "target_results": [bad_target]}
                with self.assertRaises(ValueError):
                    sanitize_run_record(bad)

    def test_success_target_rejects_inconsistent_threshold_flag(self):
        for total_bytes, threshold, exceeded in (
            (100, 100, True),
            (101, 100, False),
        ):
            with self.subTest(total=total_bytes, threshold=threshold, exceeded=exceeded):
                target = {
                    **RECORD["target_results"][0],
                    "total_bytes": total_bytes,
                    "threshold_bytes": threshold,
                    "threshold_exceeded": exceeded,
                }
                with self.assertRaises(ValueError):
                    sanitize_run_record({**RECORD, "target_results": [target]})

    def test_success_target_requires_provider_and_target_id(self):
        for field in ("provider", "target_id"):
            with self.subTest(field=field):
                target = {**RECORD["target_results"][0], field: ""}
                with self.assertRaises(ValueError):
                    sanitize_run_record({**RECORD, "target_results": [target]})

    def test_rejects_non_boolean_threshold_exceeded(self):
        for invalid in (0, 1, "false"):
            with self.subTest(value=invalid):
                bad = {
                    **RECORD,
                    "target_results": [{
                        **RECORD["target_results"][0],
                        "threshold_exceeded": invalid,
                    }],
                }
                with self.assertRaises(ValueError):
                    sanitize_run_record(bad)

    def test_unhashable_status_values_raise_value_error(self):
        with self.assertRaises(ValueError):
            sanitize_run_record({**RECORD, "status": []})
        bad = {
            **RECORD,
            "target_results": [{**RECORD["target_results"][0], "status": []}],
        }
        with self.assertRaises(ValueError):
            sanitize_run_record(bad)

    def test_append_completes_short_writes(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "history.jsonl"
            real_write = os.write
            calls = []

            def short_write(fd, data):
                calls.append(len(data))
                if len(calls) == 1:
                    return real_write(fd, data[:17])
                return real_write(fd, data)

            from unittest.mock import patch
            with patch("hostvds_monitor.journal.os.write", side_effect=short_write):
                append_run_record(path, RECORD)

            lines = path.read_text(encoding="utf-8").splitlines()
            self.assertEqual(len(lines), 1)
            self.assertEqual(json.loads(lines[0])["task_id"], "VPS-DAILY-001")
            self.assertGreater(len(calls), 1)

    def test_failed_partial_append_rolls_back_to_previous_size(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "history.jsonl"
            append_run_record(path, RECORD)
            original = path.read_text(encoding="utf-8")
            real_write = os.write
            calls = []

            def fail_after_partial_write(fd, data):
                calls.append(True)
                if len(calls) == 1:
                    return real_write(fd, data[:13])
                raise OSError("synthetic disk write failure")

            from unittest.mock import patch
            with patch("hostvds_monitor.journal.os.write", side_effect=fail_after_partial_write):
                with self.assertRaises(OSError):
                    append_run_record(path, RECORD)

            self.assertEqual(path.read_text(encoding="utf-8"), original)

    def test_keyboard_interrupt_and_system_exit_roll_back_partial_append(self):
        for interruption in (KeyboardInterrupt, SystemExit):
            with self.subTest(exception=interruption.__name__):
                with tempfile.TemporaryDirectory() as tmp:
                    path = Path(tmp) / "history.jsonl"
                    append_run_record(path, RECORD)
                    original = path.read_text(encoding="utf-8")
                    real_write = os.write
                    calls = []

                    def interrupt_after_partial_write(fd, data):
                        calls.append(True)
                        if len(calls) == 1:
                            return real_write(fd, data[:13])
                        raise interruption("synthetic append interruption")

                    with patch(
                        "hostvds_monitor.journal.os.write",
                        side_effect=interrupt_after_partial_write,
                    ):
                        with self.assertRaises(interruption) as raised:
                            append_run_record(path, RECORD)

                    self.assertEqual(
                        str(raised.exception),
                        "synthetic append interruption",
                    )
                    self.assertEqual(path.read_text(encoding="utf-8"), original)

    def test_rollback_failure_preserves_append_error_and_reports_uncertain_state(self):
        for rollback_operation in ("ftruncate", "fsync"):
            with self.subTest(operation=rollback_operation):
                with tempfile.TemporaryDirectory() as tmp:
                    path = Path(tmp) / "history.jsonl"
                    append_run_record(path, RECORD)
                    real_write = os.write
                    calls = []

                    def fail_after_partial_write(fd, data):
                        calls.append(True)
                        if len(calls) == 1:
                            return real_write(fd, data[:13])
                        raise OSError("synthetic append failure")

                    rollback_patch = patch(
                        f"hostvds_monitor.journal.os.{rollback_operation}",
                        side_effect=OSError("synthetic rollback failure"),
                    )
                    with patch(
                        "hostvds_monitor.journal.os.write",
                        side_effect=fail_after_partial_write,
                    ), rollback_patch:
                        with self.assertRaises(OSError) as raised:
                            append_run_record(path, RECORD)

                    self.assertEqual(str(raised.exception), "synthetic append failure")
                    notes = getattr(raised.exception, "__notes__", [])
                    self.assertTrue(any(
                        "journal rollback failed" in note
                        and "synthetic rollback failure" in note
                        and "may be inconsistent" in note
                        for note in notes
                    ))

    def test_concurrent_process_appends_remain_complete_jsonl_records(self):
        if "fork" not in multiprocessing.get_all_start_methods():
            self.skipTest("fork-based process synchronization is unavailable")

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "history.jsonl"
            context = multiprocessing.get_context("fork")
            worker_count = 4
            records_per_worker = 8
            barrier = context.Barrier(worker_count)
            processes = [
                context.Process(
                    target=_append_fragmented_records,
                    args=(str(path), worker_id, records_per_worker, barrier),
                )
                for worker_id in range(worker_count)
            ]

            for process in processes:
                process.start()
            for process in processes:
                process.join(timeout=30)

            still_running = [process for process in processes if process.is_alive()]
            for process in still_running:
                process.terminate()
                process.join(timeout=5)

            self.assertFalse(still_running, "writer process did not finish")
            self.assertTrue(
                all(process.exitcode == 0 for process in processes),
                [process.exitcode for process in processes],
            )

            content = path.read_text(encoding="utf-8")
            self.assertTrue(content.endswith("\n"))
            lines = content.splitlines()
            self.assertEqual(len(lines), worker_count * records_per_worker)
            records = [json.loads(line) for line in lines]
            expected_ids = {
                f"worker-{worker_id}-{index}"
                for worker_id in range(worker_count)
                for index in range(records_per_worker)
            }
            self.assertEqual({record["task_id"] for record in records}, expected_ids)

    def test_rejects_relative_journal_path(self):
        with self.assertRaises(ValueError):
            validate_journal_path("history.jsonl")

    def test_existing_journal_must_be_owned_regular_single_link_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "history.jsonl"
            path.write_text("existing\n", encoding="utf-8")
            self.assertEqual(validate_journal_path(path), path)


    def test_rejects_fifo_journal_without_opening_it_for_blocking_write(self):
        if not hasattr(os, "mkfifo") or not hasattr(os, "O_NONBLOCK"):
            self.skipTest("FIFO and nonblocking open are unavailable")
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "history.jsonl"
            os.mkfifo(path)
            with self.assertRaises(ValueError):
                validate_journal_path(path)
            with self.assertRaises(ValueError):
                append_run_record(path, RECORD)


if __name__ == "__main__":
    unittest.main()
