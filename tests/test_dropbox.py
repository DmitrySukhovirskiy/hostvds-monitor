"""Synthetic tests for Dropbox metadata contract and cursor pagination."""
import unittest
from unittest.mock import patch

from hostvds_monitor.dropbox import (
    DROPBOX_TARGET_PATH,
    DropboxAPIError,
    DropboxEntry,
    DropboxPage,
    measure_dropbox_folder,
)


def file(name, size, path=None):
    return DropboxEntry(name, "file", size, path_lower=path or f"/tempfile.org/{name}")


def folder(name, path=None, **kwargs):
    return DropboxEntry(name, "folder", path_lower=path or f"/tempfile.org/{name}", **kwargs)


def deleted(name, path=None):
    return DropboxEntry(name, "deleted", path_lower=path or f"/tempfile.org/{name}")


def stable_page():
    return DropboxPage([], "verification-cursor", False)


class FakeDropboxClient:
    def __init__(self, pages=None, continue_error=None, initial_error=None):
        self.pages = list(pages or [])
        self.continue_error = continue_error
        self.initial_error = initial_error
        self.initial_calls = []
        self.cursors = []

    def list_folder(self, path, *, recursive):
        self.initial_calls.append((path, recursive))
        if self.initial_error:
            raise self.initial_error
        if not self.pages:
            raise AssertionError("no synthetic page configured")
        return self.pages.pop(0)

    def list_folder_continue(self, cursor):
        self.cursors.append(cursor)
        if self.continue_error:
            raise self.continue_error
        if not self.pages:
            raise AssertionError("unexpected cursor request")
        return self.pages.pop(0)


class DropboxAdapterTests(unittest.TestCase):
    def test_custom_threshold_is_returned(self):
        client = FakeDropboxClient([
            DropboxPage([file("a", 150)], "end", False),
            stable_page(),
        ])
        result = measure_dropbox_folder(client, threshold_bytes=200)
        self.assertEqual(result.threshold_bytes, 200)
        self.assertFalse(result.threshold_exceeded)

    def test_invalid_threshold_is_rejected(self):
        for value in (0, -1, True, 1.5):
            with self.subTest(value=value):
                with self.assertRaises(ValueError):
                    measure_dropbox_folder(FakeDropboxClient(), threshold_bytes=value)

    def test_empty_folder_is_successful_zero_after_stable_cursor_check(self):
        client = FakeDropboxClient([stable_page(), stable_page()])
        result = measure_dropbox_folder(client, threshold_bytes=100_000_000)
        self.assertEqual(result.status, "success")
        self.assertEqual(result.total_bytes, 0)
        self.assertEqual(result.files_count, 0)
        self.assertEqual(result.directories_count, 0)
        self.assertFalse(result.threshold_exceeded)
        self.assertEqual(client.initial_calls, [(DROPBOX_TARGET_PATH, True)])
        self.assertEqual(client.cursors, ["verification-cursor"])

    def test_consumes_every_cursor_page_and_sums_unique_file_metadata(self):
        client = FakeDropboxClient([
            DropboxPage([file("a.txt", 10), folder("sub")], "cursor-1", True),
            DropboxPage([file("b.bin", 25)], "cursor-2", True),
            DropboxPage([file("c.txt", 5)], "cursor-3", False),
            stable_page(),
        ])
        result = measure_dropbox_folder(client, threshold_bytes=100_000_000)
        self.assertEqual(result.status, "success")
        self.assertEqual(result.total_bytes, 40)
        self.assertEqual(result.files_count, 3)
        self.assertEqual(result.directories_count, 1)
        self.assertEqual(client.cursors, ["cursor-1", "cursor-2", "cursor-3"])

    def test_deleted_entry_during_pagination_is_incomplete(self):
        client = FakeDropboxClient([
            DropboxPage([file("a.txt", 10)], "cursor-1", True),
            DropboxPage([deleted("a.txt")], "cursor-2", False),
        ])
        result = measure_dropbox_folder(client, threshold_bytes=100_000_000)
        self.assertEqual(result.status, "incomplete")
        self.assertEqual(result.error_code, "concurrent_change")
        self.assertIsNone(result.total_bytes)
        self.assertIsNone(result.threshold_exceeded)

    def test_duplicate_path_during_pagination_is_incomplete(self):
        client = FakeDropboxClient([
            DropboxPage([file("a.txt", 10)], "cursor-1", True),
            DropboxPage([file("a.txt", 25)], "cursor-2", False),
        ])
        result = measure_dropbox_folder(client, threshold_bytes=100_000_000)
        self.assertEqual(result.status, "incomplete")
        self.assertEqual(result.error_code, "concurrent_change")
        self.assertIsNone(result.total_bytes)

    def test_repeated_terminal_cursor_is_rejected(self):
        client = FakeDropboxClient([
            DropboxPage([file("a.txt", 10)], "cursor-1", True),
            DropboxPage([file("b.txt", 20)], "cursor-1", False),
        ])
        result = measure_dropbox_folder(client, threshold_bytes=100_000_000)
        self.assertEqual(result.status, "incomplete")
        self.assertEqual(result.error_code, "cursor_invalid")
        self.assertIsNone(result.total_bytes)
        self.assertEqual(client.cursors, ["cursor-1"])

    def test_final_cursor_check_detects_changes_after_last_page(self):
        client = FakeDropboxClient([
            DropboxPage([file("a.txt", 10)], "cursor-final", False),
            DropboxPage([file("new.txt", 25)], "cursor-after-change", False),
        ])
        result = measure_dropbox_folder(client, threshold_bytes=100_000_000)
        self.assertEqual(result.status, "incomplete")
        self.assertEqual(result.error_code, "concurrent_change")
        self.assertIsNone(result.total_bytes)
        self.assertEqual(client.cursors, ["cursor-final"])

    def test_final_cursor_check_rejects_more_pending_changes(self):
        client = FakeDropboxClient([
            DropboxPage([file("a.txt", 10)], "cursor-final", False),
            DropboxPage([], "cursor-after-change", True),
        ])
        result = measure_dropbox_folder(client, threshold_bytes=100_000_000)
        self.assertEqual(result.status, "incomplete")
        self.assertEqual(result.error_code, "concurrent_change")
        self.assertIsNone(result.total_bytes)

    def test_repeated_cursor_stops_pagination_without_partial_total(self):
        client = FakeDropboxClient([
            DropboxPage([file("a", 10)], "cursor-1", True),
            DropboxPage([file("b", 20)], "cursor-1", True),
        ])
        result = measure_dropbox_folder(client, threshold_bytes=100_000_000)
        self.assertEqual(result.status, "incomplete")
        self.assertEqual(result.error_code, "cursor_invalid")
        self.assertIsNone(result.total_bytes)
        self.assertIsNone(result.files_count)
        self.assertIsNone(result.threshold_exceeded)
        self.assertEqual(client.cursors, ["cursor-1"])

    def test_cursor_cycle_stops_before_reusing_cursor(self):
        client = FakeDropboxClient([
            DropboxPage([file("a", 10)], "cursor-a", True),
            DropboxPage([file("b", 20)], "cursor-b", True),
            DropboxPage([file("c", 30)], "cursor-a", True),
        ])
        result = measure_dropbox_folder(client, threshold_bytes=100_000_000)
        self.assertEqual(result.status, "incomplete")
        self.assertEqual(result.error_code, "cursor_invalid")
        self.assertIsNone(result.total_bytes)
        self.assertIsNone(result.threshold_exceeded)
        self.assertEqual(client.cursors, ["cursor-a", "cursor-b"])

    def test_page_limit_stops_unbounded_unique_cursor_sequence_without_partial_total(self):
        client = FakeDropboxClient([
            DropboxPage([file("a", 10)], "cursor-1", True),
            DropboxPage([file("b", 20)], "cursor-2", True),
            DropboxPage([file("c", 30)], "cursor-3", True),
        ])
        with patch("hostvds_monitor.dropbox._MAX_PAGINATION_PAGES", 2):
            result = measure_dropbox_folder(client, threshold_bytes=100_000_000)
        self.assertEqual(result.status, "incomplete")
        self.assertEqual(result.error_code, "pagination_limit_exceeded")
        self.assertIsNone(result.total_bytes)
        self.assertIsNone(result.files_count)
        self.assertIsNone(result.threshold_exceeded)
        self.assertEqual(client.cursors, ["cursor-1"])

    def test_permission_denied_has_no_false_zero(self):
        client = FakeDropboxClient(initial_error=DropboxAPIError("permission_denied"))
        result = measure_dropbox_folder(client, threshold_bytes=100_000_000)
        self.assertEqual(result.status, "failed")
        self.assertEqual(result.error_code, "permission_denied")
        self.assertIsNone(result.total_bytes)
        self.assertIsNone(result.threshold_exceeded)

    def test_missing_folder_is_failure_not_zero(self):
        client = FakeDropboxClient(initial_error=DropboxAPIError("target_not_found"))
        result = measure_dropbox_folder(client, threshold_bytes=100_000_000)
        self.assertEqual(result.error_code, "target_not_found")
        self.assertIsNone(result.total_bytes)

    def test_expired_authorization_is_sanitized(self):
        client = FakeDropboxClient(initial_error=DropboxAPIError("authorization_expired"))
        result = measure_dropbox_folder(client, threshold_bytes=100_000_000)
        self.assertEqual(result.error_code, "authorization_expired")
        self.assertNotIn("token", result.details.lower())

    def test_rate_limit_during_pagination_is_incomplete(self):
        client = FakeDropboxClient(
            [DropboxPage([file("a", 10)], "next", True)],
            continue_error=DropboxAPIError("rate_limited"),
        )
        result = measure_dropbox_folder(client, threshold_bytes=100_000_000)
        self.assertEqual(result.status, "incomplete")
        self.assertEqual(result.error_code, "rate_limited")
        self.assertIsNone(result.total_bytes)
        self.assertIsNone(result.threshold_exceeded)

    def test_cursor_interruption_is_incomplete(self):
        client = FakeDropboxClient(
            [DropboxPage([file("a", 10)], "next", True)],
            continue_error=DropboxAPIError("cursor_invalid"),
        )
        result = measure_dropbox_folder(client, threshold_bytes=100_000_000)
        self.assertEqual(result.status, "incomplete")
        self.assertEqual(result.error_code, "cursor_invalid")
        self.assertIsNone(result.total_bytes)

    def test_mount_boundary_fails_closed(self):
        client = FakeDropboxClient([
            DropboxPage([folder("shared", is_mount=True)], "end", False)
        ])
        result = measure_dropbox_folder(client, threshold_bytes=100_000_000)
        self.assertEqual(result.error_code, "unsupported_mount")
        self.assertIsNone(result.total_bytes)

    def test_invalid_page_cannot_be_reported_as_empty(self):
        class InvalidClient:
            def list_folder(self, path, *, recursive):
                return {"entries": [], "has_more": False}
        result = measure_dropbox_folder(InvalidClient(), threshold_bytes=100_000_000)
        self.assertEqual(result.error_code, "invalid_response")
        self.assertIsNone(result.total_bytes)

    def test_unexpected_exception_is_sanitized(self):
        client = FakeDropboxClient(initial_error=RuntimeError("secret response payload"))
        result = measure_dropbox_folder(client, threshold_bytes=100_000_000)
        self.assertEqual(result.error_code, "api_unavailable")
        self.assertNotIn("secret response", result.details)
        self.assertIsNone(result.total_bytes)


if __name__ == "__main__":
    unittest.main()
