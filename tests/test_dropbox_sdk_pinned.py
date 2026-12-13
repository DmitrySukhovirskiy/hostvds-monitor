"""Compatibility tests against the pinned official Dropbox SDK models.

These tests instantiate generated SDK objects locally. They do not create a
Dropbox client, authenticate, or make network requests.
"""
import unittest

from dropbox.exceptions import (
    ApiError,
    AuthError,
    HttpError,
    InternalServerError,
    RateLimitError,
)
from dropbox.files import (
    DeletedMetadata,
    FileMetadata,
    FolderMetadata,
    FolderSharingInfo,
    ListFolderContinueError,
    ListFolderError,
    ListFolderResult,
    LookupError as DropboxLookupError,
)

from hostvds_monitor.dropbox import DropboxAPIError
from hostvds_monitor.dropbox_sdk import (
    as_dropbox_api_error,
    map_dropbox_exception,
    normalize_sdk_entry,
    normalize_sdk_page,
)


class PinnedDropboxSDKModelTests(unittest.TestCase):
    def test_generated_file_metadata(self):
        sdk_file = FileMetadata(
            name="report.bin",
            size=123,
            path_lower="/tempfile.org/report.bin",
        )
        entry = normalize_sdk_entry(sdk_file)
        self.assertEqual((entry.name, entry.kind, entry.size),
                         ("report.bin", "file", 123))
        self.assertEqual(entry.path_lower, "/tempfile.org/report.bin")

    def test_generated_folder_metadata_and_shared_mount(self):
        ordinary = normalize_sdk_entry(FolderMetadata(
            name="archive",
            path_lower="/tempfile.org/archive",
        ))
        self.assertEqual(ordinary.kind, "folder")
        self.assertFalse(ordinary.is_mount)

        shared = FolderMetadata(
            name="shared",
            path_lower="/tempfile.org/shared",
            sharing_info=FolderSharingInfo(shared_folder_id="shared-id"),
        )
        mounted = normalize_sdk_entry(shared)
        self.assertEqual(mounted.kind, "folder")
        self.assertTrue(mounted.is_mount)

    def test_generated_deleted_metadata(self):
        entry = normalize_sdk_entry(DeletedMetadata(
            name="removed.txt",
            path_lower="/tempfile.org/removed.txt",
        ))
        self.assertEqual((entry.name, entry.kind, entry.path_lower),
                         ("removed.txt", "deleted", "/tempfile.org/removed.txt"))

    def test_generated_list_folder_result(self):
        result = ListFolderResult(
            entries=[
                FileMetadata(name="a.bin", size=5, path_lower="/tempfile.org/a.bin"),
                FolderMetadata(name="subfolder", path_lower="/tempfile.org/subfolder"),
                DeletedMetadata(name="old.bin", path_lower="/tempfile.org/old.bin"),
            ],
            cursor="synthetic-cursor",
            has_more=True,
        )
        page = normalize_sdk_page(result)
        self.assertEqual([entry.kind for entry in page.entries],
                         ["file", "folder", "deleted"])
        self.assertEqual(page.cursor, "synthetic-cursor")
        self.assertTrue(page.has_more)

    def test_generated_http_exceptions(self):
        cases = [
            (AuthError("request-id", None, body="sensitive"), "authorization_expired"),
            (RateLimitError("request-id"), "rate_limited"),
            (HttpError("request-id", 403, "sensitive"), "permission_denied"),
            (HttpError("request-id", 404, "sensitive"), "target_not_found"),
            (InternalServerError("request-id", 503, "sensitive"), "api_unavailable"),
        ]
        for error, expected in cases:
            with self.subTest(error=type(error).__name__):
                self.assertEqual(map_dropbox_exception(error), expected)

    def test_generated_api_error_union_shapes(self):
        cursor_error = ApiError(
            "request-id",
            ListFolderContinueError.reset,
            None,
            None,
        )
        missing_path_error = ApiError(
            "request-id",
            ListFolderError.path(DropboxLookupError.not_found),
            None,
            None,
        )
        self.assertEqual(map_dropbox_exception(cursor_error), "cursor_invalid")
        self.assertEqual(map_dropbox_exception(missing_path_error), "target_not_found")

    def test_wrapped_sdk_errors_do_not_expose_provider_payload(self):
        error = as_dropbox_api_error(HttpError(
            "request-id", 403, "private response body and secret token"
        ))
        self.assertIsInstance(error, DropboxAPIError)
        self.assertEqual(error.error_code, "permission_denied")
        self.assertNotIn("private response body", str(error))
        self.assertNotIn("secret token", str(error))


if __name__ == "__main__":
    unittest.main()
