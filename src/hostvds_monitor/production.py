"""Fixed production composition for the one-shot read-only monitoring task.

This module does not run at import time. Building adapters validates an
explicit credential file; the Dropbox SDK client is created only when the
Dropbox provider callable is invoked after runner preflight and confirmation.
"""
from __future__ import annotations

import os
import pwd
import socket
from typing import Any

from .composition import ProviderAdapters
from .dropbox import failed_dropbox_measurement, measure_dropbox_folder
from .dropbox_quota import temporary_dropbox_threshold_bytes
from .dropbox_credentials import create_dropbox_sdk_client, load_dropbox_credentials
from .dropbox_sdk_client import DropboxSDKClientAdapter
from .vps import measure_vps_directory


_EXPECTED_HOSTNAME = "server-r4ho75"
_EXPECTED_RUNNER_USERNAME = "dc-agent"


def build_production_adapters(
    credentials_path: str | os.PathLike[str], *, dropbox_threshold_bytes: int
) -> ProviderAdapters:
    """Validate credentials and return only the two fixed read-only providers.

    No SDK client or network request is created during composition. The
    credentials are checked before either provider can run; the Dropbox client
    is constructed lazily inside its provider and closed after the one scan.
    """
    if type(dropbox_threshold_bytes) is not int or dropbox_threshold_bytes <= 0:
        raise ValueError("invalid_dropbox_threshold")
    effective_uid = os.geteuid()
    if effective_uid == 0:
        raise RuntimeError("root_execution_forbidden")
    try:
        effective_username = pwd.getpwuid(effective_uid).pw_name
    except KeyError:
        raise RuntimeError("unsupported_runner_identity") from None
    if effective_username != _EXPECTED_RUNNER_USERNAME:
        raise RuntimeError("unsupported_runner_identity")
    if socket.gethostname() != _EXPECTED_HOSTNAME:
        raise RuntimeError("unsupported_execution_host")
    load_dropbox_credentials(credentials_path)

    def measure_dropbox() -> Any:
        client = create_dropbox_sdk_client(credentials_path)
        try:
            sdk_adapter = DropboxSDKClientAdapter(client)
            try:
                space_usage = sdk_adapter.get_space_usage()
                effective_threshold = temporary_dropbox_threshold_bytes(
                    dropbox_threshold_bytes, space_usage
                )
            except Exception:
                return failed_dropbox_measurement(
                    "quota_unavailable",
                    threshold_bytes=dropbox_threshold_bytes,
                    details=(
                        "Dropbox account quota could not be verified; "
                        "temporary threshold was not applied."
                    ),
                )
            return measure_dropbox_folder(
                sdk_adapter, threshold_bytes=effective_threshold
            )
        finally:
            close = getattr(client, "close", None)
            if callable(close):
                close()

    return ProviderAdapters(
        vps=measure_vps_directory,
        dropbox=measure_dropbox,
    )
