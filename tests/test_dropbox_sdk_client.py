"""Fake-client tests for the injected Dropbox SDK adapter.

Only in-memory fakes and generated SDK model objects are used. No Dropbox
client is constructed and no network, OAuth, or credential path is exercised.
"""
import inspect
import unittest

from dropbox.dropbox_client import Dropbox

from dropbox.exceptions import HttpError
from dropbox.files import (
    FileMetadata,
    FolderMetadata,
    FolderSharingInfo,
    ListFolderResult,
)

from hostvds_monitor.dropbox import (
    DROPBOX_TARGET_PATH,
    DropboxAPIError,
    measure_dropbox_folder,
)
from hostvds_monitor.dropbox_sdk_client import DropboxSDKClientAdapter


class FakeDropboxSDKClient:
    def __init__(self, pages=None, list_error=None, continue_error=None):
        self.pages = list(pages or [])
        self.list_error = list_error
        self.continue_error = continue_error
        self.list_calls = []
        self.continue_calls = []

    def files_list_folder(self, path, **kwargs):
        self.list_calls.append((path, kwargs))
        if self.list_error is not None:
            raise self.list_error
        return self.pages.pop(0)

    def files_list_folder_continue(self, cursor):
        self.continue_calls.append(cursor)
        if self.continue_error is not None:
            raise self.continue_error
        return self.pages.pop(0)


class DropboxSDKClientAdapterTests(unittest.TestCase):
    def test_pinned_sdk_exposes_expected_read_only_method_signatures(self):
        list_parameters = inspect.signature(Dropbox.files_list_folder).parameters
        continue_parameters = inspect.signature(
            Dropbox.files_list_folder_continue
        ).parameters

        self.assertTrue({"path", "recursive", "include_mounted_folders"}.issubset(
            list_parameters
        ))
        self.assertIn("cursor", continue_parameters)

    def test_initial_call_is_fixed_recursive_and_includes_mounts(self):
        client = FakeDropboxSDKClient([
            ListFolderResult(entries=[FileMetadata(name="one.bin", size=7)],
                             cursor="next", has_more=False)
        ])
        adapter = DropboxSDKClientAdapter(client)

        page = adapter.list_folder(DROPBOX_TARGET_PATH, recursive=True)

        self.assertEqual(page.entries[0].size, 7)
        self.assertEqual(client.list_calls, [(
            "/TempFile.org",
            {"recursive": True, "include_mounted_folders": True},
        )])

    def test_rejects_other_path_or_nonrecursive_call_before_sdk_invocation(self):
        client = FakeDropboxSDKClient()
        adapter = DropboxSDKClientAdapter(client)

        with self.assertRaises(DropboxAPIError) as path_error:
            adapter.list_folder("/other", recursive=True)
        with self.assertRaises(DropboxAPIError) as recursive_error:
            adapter.list_folder(DROPBOX_TARGET_PATH, recursive=False)

        self.assertEqual(path_error.exception.error_code, "invalid_response")
        self.assertEqual(recursive_error.exception.error_code, "invalid_response")
        self.assertEqual(client.list_calls, [])

    def test_continuation_uses_only_cursor_and_normalizes_page(self):
        client = FakeDropboxSDKClient([
            ListFolderResult(entries=[FileMetadata(name="first", size=2)],
                             cursor="cursor-1", has_more=True),
            ListFolderResult(entries=[FileMetadata(name="second", size=3)],
                             cursor="cursor-2", has_more=False),
        ])
        adapter = DropboxSDKClientAdapter(client)

        first = adapter.list_folder(DROPBOX_TARGET_PATH, recursive=True)
        second = adapter.list_folder_continue(first.cursor)

        self.assertEqual(client.continue_calls, ["cursor-1"])
        self.assertEqual(second.entries[0].name, "second")
        self.assertFalse(second.has_more)

    def test_adapter_integrates_with_measurement_and_paginates(self):
        client = FakeDropboxSDKClient([
            ListFolderResult(
                entries=[FileMetadata(name="a.bin", size=10),
                         FolderMetadata(name="nested")],
                cursor="cursor-1",
                has_more=True,
            ),
            ListFolderResult(
                entries=[FileMetadata(name="b.bin", size=20)],
                cursor="cursor-2",
                has_more=False,
            ),
        ])

        result = measure_dropbox_folder(DropboxSDKClientAdapter(client))

        self.assertEqual(result.status, "success")
        self.assertEqual(result.total_bytes, 30)
        self.assertEqual(result.files_count, 2)
        self.assertEqual(result.directories_count, 1)
        self.assertEqual(client.continue_calls, ["cursor-1"])

    def test_sdk_http_error_is_mapped_and_raw_payload_is_not_retained(self):
        raw = HttpError("request-id", 403, "sensitive provider response")
        client = FakeDropboxSDKClient(list_error=raw)
        adapter = DropboxSDKClientAdapter(client)

        with self.assertRaises(DropboxAPIError) as caught:
            adapter.list_folder(DROPBOX_TARGET_PATH, recursive=True)

        self.assertEqual(caught.exception.error_code, "permission_denied")
        self.assertIsNone(caught.exception.__context__)
        self.assertNotIn("sensitive provider response", str(caught.exception))

    def test_continuation_error_is_sanitized_and_measurement_is_incomplete(self):
        client = FakeDropboxSDKClient(
            pages=[ListFolderResult(
                entries=[FileMetadata(name="partial.bin", size=100)],
                cursor="cursor-1",
                has_more=True,
            )],
            continue_error=HttpError("request-id", 503, "private body"),
        )

        result = measure_dropbox_folder(DropboxSDKClientAdapter(client))

        self.assertEqual(result.status, "incomplete")
        self.assertEqual(result.error_code, "api_unavailable")
        self.assertIsNone(result.total_bytes)
        self.assertIsNone(result.threshold_exceeded)

    def test_shared_folder_boundary_is_failed_closed(self):
        client = FakeDropboxSDKClient([
            ListFolderResult(
                entries=[FolderMetadata(
                    name="shared",
                    sharing_info=FolderSharingInfo(shared_folder_id="shared-id"),
                )],
                cursor="cursor",
                has_more=False,
            )
        ])

        result = measure_dropbox_folder(DropboxSDKClientAdapter(client))

        self.assertEqual(result.status, "failed")
        self.assertEqual(result.error_code, "unsupported_mount")
        self.assertIsNone(result.total_bytes)

    def test_invalid_cursor_is_rejected_without_sdk_call(self):
        client = FakeDropboxSDKClient()
        adapter = DropboxSDKClientAdapter(client)

        with self.assertRaises(DropboxAPIError) as caught:
            adapter.list_folder_continue("")

        self.assertEqual(caught.exception.error_code, "invalid_response")
        self.assertEqual(client.continue_calls, [])


if __name__ == "__main__":
    unittest.main()
