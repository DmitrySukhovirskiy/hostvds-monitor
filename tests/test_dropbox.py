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
    def test_empty_folder_is_successful_zero(self):
        client = FakeDropboxClient([DropboxPage([], "cursor-final", False)])
        result = measure_dropbox_folder(client)
        self.assertEqual(result.status, "success")
        self.assertEqual(result.total_bytes, 0)
        self.assertEqual(result.files_count, 0)
        self.assertEqual(result.directories_count, 0)
        self.assertFalse(result.threshold_exceeded)
        self.assertEqual(client.initial_calls, [(DROPBOX_TARGET_PATH, True)])
        self.assertEqual(client.cursors, [])

    def test_consumes_every_cursor_page_and_sums_file_metadata(self):
        client = FakeDropboxClient([
            DropboxPage([
                DropboxEntry("a.txt", "file", 10),
                DropboxEntry("sub", "folder"),
            ], "cursor-1", True),
            DropboxPage([
                DropboxEntry("b.bin", "file", 25),
                DropboxEntry("deleted.txt", "deleted"),
            ], "cursor-2", True),
            DropboxPage([DropboxEntry("c.txt", "file", 5)], "cursor-3", False),
        ])
        result = measure_dropbox_folder(client)
        self.assertEqual(result.status, "success")
        self.assertEqual(result.total_bytes, 40)
        self.assertEqual(result.files_count, 3)
        self.assertEqual(result.directories_count, 1)
        self.assertEqual(client.cursors, ["cursor-1", "cursor-2"])

    def test_repeated_cursor_stops_pagination_without_partial_total(self):
        client = FakeDropboxClient([
            DropboxPage([DropboxEntry("a", "file", 10)], "cursor-1", True),
            DropboxPage([DropboxEntry("b", "file", 20)], "cursor-1", True),
        ])

        result = measure_dropbox_folder(client)

        self.assertEqual(result.status, "incomplete")
        self.assertEqual(result.error_code, "cursor_invalid")
        self.assertIsNone(result.total_bytes)
        self.assertIsNone(result.files_count)
        self.assertIsNone(result.threshold_exceeded)
        self.assertEqual(client.cursors, ["cursor-1"])

    def test_cursor_cycle_stops_before_reusing_cursor(self):
        client = FakeDropboxClient([
            DropboxPage([DropboxEntry("a", "file", 10)], "cursor-a", True),
            DropboxPage([DropboxEntry("b", "file", 20)], "cursor-b", True),
            DropboxPage([DropboxEntry("c", "file", 30)], "cursor-a", True),
        ])

        result = measure_dropbox_folder(client)

        self.assertEqual(result.status, "incomplete")
        self.assertEqual(result.error_code, "cursor_invalid")
        self.assertIsNone(result.total_bytes)
        self.assertIsNone(result.threshold_exceeded)
        self.assertEqual(client.cursors, ["cursor-a", "cursor-b"])

    def test_page_limit_stops_unbounded_unique_cursor_sequence_without_partial_total(self):
        client = FakeDropboxClient([
            DropboxPage([DropboxEntry("a", "file", 10)], "cursor-1", True),
            DropboxPage([DropboxEntry("b", "file", 20)], "cursor-2", True),
            DropboxPage([DropboxEntry("c", "file", 30)], "cursor-3", True),
        ])
        with patch("hostvds_monitor.dropbox._MAX_PAGINATION_PAGES", 2):
            result = measure_dropbox_folder(client)

        self.assertEqual(result.status, "incomplete")
        self.assertEqual(result.error_code, "pagination_limit_exceeded")
        self.assertIsNone(result.total_bytes)
        self.assertIsNone(result.files_count)
        self.assertIsNone(result.threshold_exceeded)
        self.assertEqual(client.cursors, ["cursor-1"])

    def test_permission_denied_has_no_false_zero(self):
        client = FakeDropboxClient(initial_error=DropboxAPIError("permission_denied"))
        result = measure_dropbox_folder(client)
        self.assertEqual(result.status, "failed")
        self.assertEqual(result.error_code, "permission_denied")
        self.assertIsNone(result.total_bytes)
        self.assertIsNone(result.threshold_exceeded)

    def test_missing_folder_is_failure_not_zero(self):
        client = FakeDropboxClient(initial_error=DropboxAPIError("target_not_found"))
        result = measure_dropbox_folder(client)
        self.assertEqual(result.error_code, "target_not_found")
        self.assertIsNone(result.total_bytes)

    def test_expired_authorization_is_sanitized(self):
        client = FakeDropboxClient(initial_error=DropboxAPIError("authorization_expired"))
        result = measure_dropbox_folder(client)
        self.assertEqual(result.error_code, "authorization_expired")
        self.assertNotIn("token", result.details.lower())

    def test_rate_limit_during_pagination_is_incomplete(self):
        client = FakeDropboxClient(
            [DropboxPage([DropboxEntry("a", "file", 10)], "next", True)],
            continue_error=DropboxAPIError("rate_limited"),
        )
        result = measure_dropbox_folder(client)
        self.assertEqual(result.status, "incomplete")
        self.assertEqual(result.error_code, "rate_limited")
        self.assertIsNone(result.total_bytes)
        self.assertIsNone(result.threshold_exceeded)

    def test_cursor_interruption_is_incomplete(self):
        client = FakeDropboxClient(
            [DropboxPage([DropboxEntry("a", "file", 10)], "next", True)],
            continue_error=DropboxAPIError("cursor_invalid"),
        )
        result = measure_dropbox_folder(client)
        self.assertEqual(result.status, "incomplete")
        self.assertEqual(result.error_code, "cursor_invalid")
        self.assertIsNone(result.total_bytes)

    def test_mount_boundary_fails_closed(self):
        client = FakeDropboxClient([
            DropboxPage([DropboxEntry("shared", "folder", is_mount=True)], "end", False)
        ])
        result = measure_dropbox_folder(client)
        self.assertEqual(result.error_code, "unsupported_mount")
        self.assertIsNone(result.total_bytes)

    def test_invalid_page_cannot_be_reported_as_empty(self):
        class InvalidClient:
            def list_folder(self, path, *, recursive):
                return {"entries": [], "has_more": False}
        result = measure_dropbox_folder(InvalidClient())
        self.assertEqual(result.error_code, "invalid_response")
        self.assertIsNone(result.total_bytes)

    def test_unexpected_exception_is_sanitized(self):
        client = FakeDropboxClient(initial_error=RuntimeError("secret response payload"))
        result = measure_dropbox_folder(client)
        self.assertEqual(result.error_code, "api_unavailable")
        self.assertNotIn("secret response", result.details)
        self.assertIsNone(result.total_bytes)


if __name__ == "__main__":
    unittest.main()
