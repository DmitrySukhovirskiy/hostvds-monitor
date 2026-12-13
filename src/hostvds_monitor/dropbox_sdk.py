"""Normalize Dropbox SDK-shaped metadata and exceptions into safe contracts.

This module deliberately has no Dropbox SDK import and performs no network,
OAuth, credential, content-download, or filesystem operations.
"""
from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from .dropbox import DropboxAPIError, DropboxEntry, DropboxPage


def _read(value: Any, name: str, default: Any = None) -> Any:
    if isinstance(value, Mapping):
        return value.get(name, default)
    return getattr(value, name, default)


def _class_name(value: Any) -> str:
    return type(value).__name__.lower()


def _is_tagged(value: Any, tag: str) -> bool:
    tag_value = _read(value, "tag")
    if isinstance(tag_value, str) and tag_value.lower() == tag:
        return True
    predicate = getattr(value, f"is_{tag}", None)
    if callable(predicate):
        try:
            return predicate() is True
        except Exception:
            return False
    return False


def _has_shared_folder_id(sharing_info: Any) -> bool:
    shared_folder_id = _read(sharing_info, "shared_folder_id")
    return isinstance(shared_folder_id, str) and bool(shared_folder_id.strip())


def normalize_sdk_entry(entry: Any) -> DropboxEntry:
    """Convert one SDK-like Metadata union member to DropboxEntry."""
    name = _read(entry, "name")
    path_lower = _read(entry, "path_lower")
    if (
        not isinstance(name, str)
        or not name
        or not isinstance(path_lower, str)
        or not path_lower
    ):
        raise DropboxAPIError("invalid_response")

    kind = _read(entry, "tag")
    if not isinstance(kind, str):
        class_name = _class_name(entry)
        if class_name.endswith("filemetadata"):
            kind = "file"
        elif class_name.endswith("foldermetadata"):
            kind = "folder"
        elif class_name.endswith("deletedmetadata"):
            kind = "deleted"
        elif _is_tagged(entry, "file"):
            kind = "file"
        elif _is_tagged(entry, "folder"):
            kind = "folder"
        elif _is_tagged(entry, "deleted"):
            kind = "deleted"

    if kind == "deleted":
        return DropboxEntry(name=name, kind="deleted", path_lower=path_lower)
    if kind == "file":
        size = _read(entry, "size")
        if type(size) is not int or size < 0:
            raise DropboxAPIError("invalid_response")
        return DropboxEntry(
            name=name, kind="file", size=size, path_lower=path_lower
        )
    if kind == "folder":
        sharing_info = _read(entry, "sharing_info")
        explicit_mount = _read(entry, "is_mount", False)
        if type(explicit_mount) is not bool:
            raise DropboxAPIError("invalid_response")
        return DropboxEntry(
            name=name,
            kind="folder",
            is_mount=explicit_mount or _has_shared_folder_id(sharing_info),
            path_lower=path_lower,
        )

    raise DropboxAPIError("invalid_response")


def normalize_sdk_page(response: Any) -> DropboxPage:
    """Normalize a list_folder or list_folder_continue response page."""
    entries = _read(response, "entries")
    cursor = _read(response, "cursor")
    has_more = _read(response, "has_more")
    if (
        not isinstance(entries, Sequence)
        or isinstance(entries, (str, bytes, bytearray))
        or not isinstance(cursor, str)
        or not cursor
        or type(has_more) is not bool
    ):
        raise DropboxAPIError("invalid_response")
    return DropboxPage(
        entries=[normalize_sdk_entry(entry) for entry in entries],
        cursor=cursor,
        has_more=has_more,
    )


def _union_is(value: Any, tag: str) -> bool:
    if _is_tagged(value, tag):
        return True
    predicate = getattr(value, f"is_{tag}", None)
    if callable(predicate):
        try:
            return predicate() is True
        except Exception:
            return False
    return False


def _nested_error_values(error: Any) -> list[Any]:
    """Walk nested SDK error unions without looping on cyclic object graphs."""
    values: list[Any] = []
    pending = [error]
    seen: set[int] = set()

    while pending:
        value = pending.pop()
        if value is None or id(value) in seen:
            continue
        seen.add(id(value))
        values.append(value)

        for field in ("error", "path", "reason"):
            nested = _read(value, field)
            if nested is not None and nested is not value:
                pending.append(nested)

        tag = _read(value, "_tag")
        getter = getattr(value, f"get_{tag}", None) if isinstance(tag, str) else None
        if callable(getter):
            try:
                nested = getter()
            except Exception:
                nested = None
            if nested is not None and nested is not value:
                pending.append(nested)

    return values


def map_dropbox_exception(exc: BaseException) -> str:
    """Map SDK exception shapes to stable codes without exposing messages."""
    name = _class_name(exc)
    response = _read(exc, "response")
    status = _read(exc, "status_code", _read(response, "status_code"))
    if type(status) is not int:
        status = None

    if "ratelimit" in name or "rate_limit" in name or status == 429:
        return "rate_limited"
    if "cursor" in name:
        return "cursor_invalid"
    if status == 401 or "autherror" in name or "invalidaccesstoken" in name:
        return "authorization_expired"
    if status == 403 or "permission" in name or "restrictedcontent" in name:
        return "permission_denied"
    if status == 404 or "notfound" in name:
        return "target_not_found"
    if status is not None and status >= 500:
        return "api_unavailable"

    for value in _nested_error_values(_read(exc, "error")):
        if _union_is(value, "reset"):
            return "cursor_invalid"
        if _union_is(value, "not_found"):
            return "target_not_found"
        if _union_is(value, "restricted_content"):
            return "permission_denied"

    if status is not None and 400 <= status < 500:
        return "invalid_response"
    return "api_unavailable"


def as_dropbox_api_error(exc: BaseException) -> DropboxAPIError:
    """Create a sanitized contract exception without retaining the SDK error."""
    return DropboxAPIError(map_dropbox_exception(exc))
