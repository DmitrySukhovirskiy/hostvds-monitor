"""Injected, read-only adapter for the pinned Dropbox Python SDK.

This module intentionally does not import the Dropbox SDK or construct a
client. The caller must inject an already-created SDK-shaped object. Tests use
in-memory fakes; no credentials, OAuth, environment lookup, or network setup
belongs here.
"""
from __future__ import annotations

from typing import Any, Callable

from .dropbox import (
    DROPBOX_TARGET_PATH,
    DropboxAPIError,
    DropboxPage,
)
from .dropbox_sdk import as_dropbox_api_error, normalize_sdk_page


class DropboxSDKClientAdapter:
    """Adapt the SDK's generated Dropbox client methods to DropboxClient.

    The only accepted listing target is /TempFile.org. The initial request is
    always recursive and explicitly includes mounted folders so that shared
    folder boundaries can be detected and rejected by the measurement layer.
    No other SDK methods are exposed.
    """

    def __init__(self, client: Any) -> None:
        self._client = client

    @staticmethod
    def _raise_sanitized(exc: Exception) -> None:
        # Construct the contract error inside the handler, then raise it after
        # leaving the handler so the SDK exception is not retained as context.
        error = as_dropbox_api_error(exc)
        raise error

    @staticmethod
    def _normalize(response: Any) -> DropboxPage:
        try:
            page = normalize_sdk_page(response)
        except DropboxAPIError:
            raise
        except Exception as exc:
            DropboxSDKClientAdapter._raise_sanitized(exc)
        return page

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
            )
        except Exception as exc:
            self._raise_sanitized(exc)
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
            self._raise_sanitized(exc)
        return self._normalize(response)
