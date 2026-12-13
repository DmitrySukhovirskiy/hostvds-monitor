"""Injected, read-only adapter for the pinned Dropbox Python SDK.

This module intentionally does not import the Dropbox SDK or construct a
client. The caller must inject an already-created SDK-shaped object. Tests use
in-memory fakes; no credentials, OAuth, environment lookup, or network setup
belongs here.
"""
from __future__ import annotations

from typing import Any, Callable

from .dropbox import DROPBOX_TARGET_PATH, DropboxAPIError, DropboxPage
from .dropbox_sdk import as_dropbox_api_error, normalize_sdk_page


class DropboxSDKClientAdapter:
    """Adapt the SDK's generated Dropbox client methods to DropboxClient.

    The only accepted listing target is /TempFile.org. The initial request is
    always recursive and explicitly includes mounted folders and deleted
    entries so that namespace boundaries and concurrent changes are detected.
    No other SDK methods are exposed.
    """

    def __init__(self, client: Any) -> None:
        self._client = client

    @staticmethod
    def _sanitized_error(exc: Exception) -> DropboxAPIError:
        return as_dropbox_api_error(exc)

    @staticmethod
    def _normalize(response: Any) -> DropboxPage:
        try:
            return normalize_sdk_page(response)
        except DropboxAPIError:
            raise
        except Exception as exc:
            error = DropboxSDKClientAdapter._sanitized_error(exc)
        raise error

    def get_space_usage(self) -> Any:
        """Return the SDK's documented users/get_space_usage response.

        This call requires the Dropbox OAuth scope account_info.read.
        """
        method: Callable[..., Any] | None = getattr(
            self._client, "users_get_space_usage", None
        )
        if not callable(method):
            raise DropboxAPIError("invalid_response")
        try:
            return method()
        except Exception as exc:
            raise self._sanitized_error(exc) from None

    def list_folder(self, path: str, *, recursive: bool) -> DropboxPage:
        if path != DROPBOX_TARGET_PATH or recursive is not True:
            raise DropboxAPIError("invalid_response")

        method: Callable[..., Any] | None = getattr(
            self._client, "files_list_folder", None
        )
        if not callable(method):
            raise DropboxAPIError("invalid_response")

        try:
            response = method(
                DROPBOX_TARGET_PATH,
                recursive=True,
                include_mounted_folders=True,
                include_deleted=True,
            )
        except Exception as exc:
            error = self._sanitized_error(exc)
        else:
            error = None
        if error is not None:
            raise error
        return self._normalize(response)

    def list_folder_continue(self, cursor: str) -> DropboxPage:
        if not isinstance(cursor, str) or not cursor:
            raise DropboxAPIError("invalid_response")

        method: Callable[..., Any] | None = getattr(
            self._client, "files_list_folder_continue", None
        )
        if not callable(method):
            raise DropboxAPIError("invalid_response")

        try:
            response = method(cursor)
        except Exception as exc:
            error = self._sanitized_error(exc)
        else:
            error = None
        if error is not None:
            raise error
        return self._normalize(response)
