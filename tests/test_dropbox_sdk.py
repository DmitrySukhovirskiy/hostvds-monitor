"""Synthetic tests for Dropbox SDK response normalization."""
import unittest

from hostvds_monitor.dropbox import DropboxAPIError
from hostvds_monitor.dropbox_sdk import (
    as_dropbox_api_error,
    map_dropbox_exception,
    normalize_sdk_entry,
    normalize_sdk_page,
)


class FileMetadata:
    def __init__(self, name, size, path_lower=None):
        self.name = name
        self.size = size
        self.path_lower = f"/tempfile.org/{name}" if path_lower is None else path_lower


class FolderMetadata:
    def __init__(self, name, sharing_info=None, path_lower=None):
        self.name = name
        self.sharing_info = sharing_info
        self.path_lower = f"/tempfile.org/{name}" if path_lower is None else path_lower


class DeletedMetadata:
    def __init__(self, name, path_lower=None):
        self.name = name
        self.path_lower = f"/tempfile.org/{name}" if path_lower is None else path_lower


class SDKPage:
    def __init__(self, entries, cursor="cursor", has_more=False):
        self.entries = entries
        self.cursor = cursor
        self.has_more = has_more


class SharingInfo:
    def __init__(self, shared_folder_id=None):
        self.shared_folder_id = shared_folder_id


class HttpError(Exception):
    def __init__(self, status_code, message="private provider payload"):
        super().__init__(message)
        self.status_code = status_code


class RateLimitError(Exception):
    pass


class CursorResetError(Exception):
    pass


class AuthError(Exception):
    pass


class DropboxSDKNormalizationTests(unittest.TestCase):
    def test_file_metadata_is_normalized_with_lower_path(self):
        entry = normalize_sdk_entry(FileMetadata("report.bin", 123))
        self.assertEqual((entry.name, entry.kind, entry.size, entry.is_mount),
                         ("report.bin", "file", 123, False))
        self.assertEqual(entry.path_lower, "/tempfile.org/report.bin")

    def test_folder_metadata_is_normalized(self):
        entry = normalize_sdk_entry(FolderMetadata("archive"))
        self.assertEqual((entry.name, entry.kind, entry.size),
                         ("archive", "folder", None))
        self.assertFalse(entry.is_mount)
        self.assertEqual(entry.path_lower, "/tempfile.org/archive")

    def test_deleted_metadata_is_normalized_with_path(self):
        entry = normalize_sdk_entry(DeletedMetadata("removed.txt"))
        self.assertEqual((entry.name, entry.kind, entry.path_lower),
                         ("removed.txt", "deleted", "/tempfile.org/removed.txt"))

    def test_shared_folder_boundary_is_marked_as_mount(self):
        entry = normalize_sdk_entry(
            FolderMetadata("shared", SharingInfo("shared-folder-id"))
        )
        self.assertEqual(entry.kind, "folder")
        self.assertTrue(entry.is_mount)

    def test_entry_without_path_is_rejected(self):
        with self.assertRaises(DropboxAPIError):
            normalize_sdk_entry(FileMetadata("bad", 1, path_lower=""))

    def test_page_normalizes_every_entry_and_pagination_fields(self):
        page = normalize_sdk_page(SDKPage([
            FileMetadata("a", 5),
            FolderMetadata("sub"),
            DeletedMetadata("old"),
        ], "next-cursor", True))
        self.assertEqual([entry.kind for entry in page.entries],
                         ["file", "folder", "deleted"])
        self.assertEqual(page.cursor, "next-cursor")
        self.assertTrue(page.has_more)

    def test_negative_or_boolean_file_size_is_rejected(self):
        for size in (-1, True, "12", None):
            with self.subTest(size=size):
                with self.assertRaises(DropboxAPIError):
                    normalize_sdk_entry(FileMetadata("bad", size))

    def test_unknown_or_malformed_entry_is_rejected(self):
        with self.assertRaises(DropboxAPIError):
            normalize_sdk_entry({"name": "unknown", "kind": "mystery", "path_lower": "/tempfile.org/unknown"})
        with self.assertRaises(DropboxAPIError):
            normalize_sdk_entry(FileMetadata("", 1))

    def test_invalid_page_is_rejected(self):
        with self.assertRaises(DropboxAPIError):
            normalize_sdk_page({"entries": [], "cursor": 7, "has_more": False})
        with self.assertRaises(DropboxAPIError):
            normalize_sdk_page({"entries": "not-a-list", "cursor": "c", "has_more": False})

    def test_http_and_sdk_exception_mapping(self):
        cases = [
            (HttpError(401), "authorization_expired"),
            (HttpError(403), "permission_denied"),
            (HttpError(404), "target_not_found"),
            (HttpError(429), "rate_limited"),
            (HttpError(503), "api_unavailable"),
            (RateLimitError("private message"), "rate_limited"),
            (CursorResetError("private message"), "cursor_invalid"),
            (AuthError("private message"), "authorization_expired"),
        ]
        for error, expected in cases:
            with self.subTest(error=type(error).__name__):
                self.assertEqual(map_dropbox_exception(error), expected)

    def test_unrecognized_exception_is_sanitized(self):
        error = RuntimeError("secret token and raw API body")
        mapped = as_dropbox_api_error(error)
        self.assertEqual(mapped.error_code, "api_unavailable")
        self.assertNotIn("secret", str(mapped))
        self.assertNotIn("token", str(mapped).lower())

    def test_error_tag_mapping(self):
        class LookupErrorUnion:
            def is_not_found(self):
                return True

        class TaggedApiError(Exception):
            def __init__(self):
                self.error = LookupErrorUnion()

        self.assertEqual(map_dropbox_exception(TaggedApiError()),
                         "target_not_found")

    def test_nested_error_unions_are_walked_recursively(self):
        class LookupErrorUnion:
            def is_not_found(self):
                return True

        class PathErrorUnion:
            _tag = "lookup"

            def get_lookup(self):
                return LookupErrorUnion()

        class ListFolderErrorUnion:
            _tag = "path"

            def get_path(self):
                return PathErrorUnion()

        class ApiError:
            def __init__(self, nested):
                self.error = nested

        class TaggedApiError(Exception):
            def __init__(self, nested):
                self.error = ApiError(nested)

        self.assertEqual(
            map_dropbox_exception(TaggedApiError(ListFolderErrorUnion())),
            "target_not_found",
        )

    def test_nested_error_traversal_handles_cycles(self):
        class LookupErrorUnion:
            def is_restricted_content(self):
                return True

        class PathErrorUnion:
            _tag = "lookup"

            def __init__(self, nested):
                self.nested = nested

            def get_lookup(self):
                return self.nested

        class ApiError:
            def __init__(self, nested):
                self.error = self
                self.path = nested

        class TaggedApiError(Exception):
            def __init__(self, nested):
                self.error = ApiError(nested)

        self.assertEqual(
            map_dropbox_exception(
                TaggedApiError(PathErrorUnion(LookupErrorUnion()))
            ),
            "permission_denied",
        )


if __name__ == "__main__":
    unittest.main()
