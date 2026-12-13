"""Read-only, boundary-limited directory size measurement.

The walker uses directory file descriptors and O_NOFOLLOW so symlinks are
never traversed. Only regular-file logical sizes are summed.
"""

from __future__ import annotations

import os
import stat
from dataclasses import dataclass
from pathlib import Path


class DirectoryMeasurementError(ValueError):
    """Raised when a directory cannot be measured safely."""


@dataclass(frozen=True)
class DirectorySize:
    total_bytes: int
    files_count: int
    directories_count: int
    skipped_symlinks: int


def measure_directory_size(root: str | Path, *, allowed_root: str | Path) -> DirectorySize:
    """Measure regular files below root without following symlinks.

    Both paths are local filesystem paths. root must be within allowed_root.
    The allowed root is resolved as the trusted test boundary; every component
    below it is opened with O_NOFOLLOW. Symlink entries are counted and skipped.

    The traversal stack contains relative path tuples rather than open file
    descriptors. Each directory is opened and scanned independently, keeping
    descriptor usage bounded even when a directory has many subdirectories.
    """
    if not hasattr(os, "O_NOFOLLOW") or not hasattr(os, "O_DIRECTORY"):
        raise DirectoryMeasurementError("safe no-follow directory opens are unsupported")

    try:
        boundary = Path(allowed_root).resolve(strict=True)
        candidate = Path(os.path.abspath(os.fspath(root)))
        relative = candidate.relative_to(boundary)
    except (OSError, ValueError, TypeError) as exc:
        raise DirectoryMeasurementError("root must be an existing path inside allowed_root") from exc

    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    pending = [relative.parts]
    total_bytes = 0
    files_count = 0
    directories_count = 0
    skipped_symlinks = 0

    while pending:
        relative_parts = pending.pop()
        directory_fd: int | None = None
        try:
            directory_fd = os.open(str(boundary), flags)
            for part in relative_parts:
                if part in ("", "."):
                    continue
                if part == "..":
                    raise DirectoryMeasurementError("root escapes allowed_root")
                next_fd = os.open(part, flags, dir_fd=directory_fd)
                os.close(directory_fd)
                directory_fd = next_fd

            directories_count += 1
            try:
                with os.scandir(directory_fd) as entries:
                    for entry in entries:
                        name = entry.name
                        try:
                            info = os.stat(name, dir_fd=directory_fd, follow_symlinks=False)
                        except OSError as exc:
                            raise DirectoryMeasurementError("cannot inspect entry safely") from exc

                        if stat.S_ISLNK(info.st_mode):
                            skipped_symlinks += 1
                        elif stat.S_ISREG(info.st_mode):
                            total_bytes += info.st_size
                            files_count += 1
                        elif stat.S_ISDIR(info.st_mode):
                            pending.append(relative_parts + (name,))
                        # Sockets, devices, and other special files are not counted.
            except OSError as exc:
                raise DirectoryMeasurementError("cannot list a directory safely") from exc
        except DirectoryMeasurementError:
            raise
        except OSError as exc:
            raise DirectoryMeasurementError("cannot safely open directory") from exc
        finally:
            if directory_fd is not None:
                try:
                    os.close(directory_fd)
                except OSError:
                    pass

    return DirectorySize(
        total_bytes=total_bytes,
        files_count=files_count,
        directories_count=directories_count,
        skipped_symlinks=skipped_symlinks,
    )
