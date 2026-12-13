"""Fixed production composition for the one-shot read-only monitoring task.

This module does not run at import time. Building adapters validates an
explicit credential file; the Dropbox SDK client is created only when the
Dropbox provider callable is invoked after runner preflight and confirmation.
"""
from __future__ import annotations

import os
import socket
from typing import Any

from .composition import ProviderAdapters
from .dropbox import measure_dropbox_folder
from .dropbox_credentials import create_dropbox_sdk_client, load_dropbox_credentials
from .dropbox_sdk_client import DropboxSDKClientAdapter
from .vps import measure_vps_directory


_EXPECTED_HOSTNAME = "server-r4ho75"


def build_production_adapters(
    credentials_path: str | os.PathLike[str],
) -> ProviderAdapters:
    """Validate credentials and return only the two fixed read-only providers.

    No SDK client or network request is created during composition. The
    credentials are checked before either provider can run; the Dropbox client
    is constructed lazily inside its provider and closed after the one scan.
    """
    if os.geteuid() == 0:
        raise RuntimeError("root_execution_forbidden")
    if socket.gethostname() != _EXPECTED_HOSTNAME:
        raise RuntimeError("unsupported_execution_host")
    load_dropbox_credentials(credentials_path)

    def measure_dropbox() -> Any:
        client = create_dropbox_sdk_client(credentials_path)
        try:
            return measure_dropbox_folder(DropboxSDKClientAdapter(client))
        finally:
            close = getattr(client, "close", None)
            if callable(close):
                close()

    return ProviderAdapters(
        vps=measure_vps_directory,
        dropbox=measure_dropbox,
    )
