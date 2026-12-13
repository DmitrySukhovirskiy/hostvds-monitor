"""Strict Dropbox account quota arithmetic for one-run monitoring thresholds.

Only documented SDK response fields are accepted. Unknown allocation variants,
malformed values, and quota values without a sufficiently current basis fail
closed.
"""
from __future__ import annotations

from collections.abc import Mapping
from typing import Any


class DropboxQuotaError(ValueError):
    """The account quota response cannot support a safe free-space estimate."""


def _read(value: Any, name: str, default: Any = None) -> Any:
    if isinstance(value, Mapping):
        return value.get(name, default)
    return getattr(value, name, default)


def _nonnegative_int(value: Any) -> int:
    if type(value) is not int or value < 0:
        raise DropboxQuotaError("invalid_quota_response")
    return value


def _union_value(allocation: Any, tag: str) -> Any:
    current_tag = _read(allocation, "tag")
    predicate = getattr(allocation, f"is_{tag}", None)
    if current_tag == tag or (callable(predicate) and predicate() is True):
        getter = getattr(allocation, f"get_{tag}", None)
        if callable(getter):
            return getter()
        value = _read(allocation, tag)
        if value is not None:
            return value
    raise DropboxQuotaError("unsupported_quota_allocation")


def dropbox_free_space_bytes(space_usage: Any) -> int:
    """Return free bytes only where the API provides a safe quota basis.

    Individual accounts use allocated minus top-level used. Team accounts
    without a per-member cap use team allocated minus team used. If a member
    cap exists, Dropbox exposes member usage only as a cached field without a
    freshness timestamp; that value is not used to increase the threshold.
    Such responses fail closed until a reliable current member-usage source is
    available.
    """
    top_level_used = _nonnegative_int(_read(space_usage, "used"))
    allocation = _read(space_usage, "allocation")
    if allocation is None:
        raise DropboxQuotaError("missing_quota_allocation")

    try:
        individual = _union_value(allocation, "individual")
    except DropboxQuotaError:
        team = _union_value(allocation, "team")
    else:
        allocated = _nonnegative_int(_read(individual, "allocated"))
        if top_level_used > allocated:
            raise DropboxQuotaError("inconsistent_individual_quota")
        return allocated - top_level_used

    team_allocated = _nonnegative_int(_read(team, "allocated"))
    team_used = _nonnegative_int(_read(team, "used"))
    if team_used > team_allocated:
        raise DropboxQuotaError("inconsistent_team_quota")

    member_allocated = _nonnegative_int(_read(team, "user_within_team_space_allocated"))
    if member_allocated > 0:
        raise DropboxQuotaError("member_quota_cached_not_current")

    return team_allocated - team_used


def temporary_dropbox_threshold_bytes(configured_limit_bytes: int, space_usage: Any) -> int:
    """Add exactly floor(95% of verified free account space) to the base limit."""
    if type(configured_limit_bytes) is not int or configured_limit_bytes <= 0:
        raise DropboxQuotaError("invalid_configured_threshold")
    free_bytes = dropbox_free_space_bytes(space_usage)
    return configured_limit_bytes + (free_bytes * 95 // 100)
