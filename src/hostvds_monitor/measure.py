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
    open_fds: set[int] = set()

    def open_directory(name: str, parent_fd: int | None = None) -> int:
        try:
            if parent_fd is None:
                fd = os.open(name, flags)
            else:
                fd = os.open(name, flags, dir_fd=parent_fd)
        except OSError as exc:
            raise DirectoryMeasurementError(f"cannot safely open directory: {name}") from exc
        open_fds.add(fd)
        return fd

    try:
        current_fd = open_directory(str(boundary))
        for part in relative.parts:
            if part in ("", "."):
                continue
            if part == "..":
                raise DirectoryMeasurementError("root escapes allowed_root")
            next_fd = open_directory(part, current_fd)
            os.close(current_fd)
            open_fds.discard(current_fd)
            current_fd = next_fd

        total_bytes = 0
        files_count = 0
        directories_count = 1
        skipped_symlinks = 0
        pending = [current_fd]

        while pending:
            directory_fd = pending.pop()
            try:
                try:
                    names = os.listdir(directory_fd)
                except OSError as exc:
                    raise DirectoryMeasurementError("cannot list a directory safely") from exc

                for name in names:
                    try:
                        info = os.stat(name, dir_fd=directory_fd, follow_symlinks=False)
                    except OSError as exc:
                        raise DirectoryMeasurementError(f"cannot inspect entry: {name}") from exc

                    if stat.S_ISLNK(info.st_mode):
                        skipped_symlinks += 1
                    elif stat.S_ISREG(info.st_mode):
                        total_bytes += info.st_size
                        files_count += 1
                    elif stat.S_ISDIR(info.st_mode):
                        child_fd = open_directory(name, directory_fd)
                        pending.append(child_fd)
                        directories_count += 1
                    # Sockets, devices, and other special files are not counted.
            finally:
                os.close(directory_fd)
                open_fds.discard(directory_fd)

        return DirectorySize(
            total_bytes=total_bytes,
            files_count=files_count,
            directories_count=directories_count,
            skipped_symlinks=skipped_symlinks,
        )
    except DirectoryMeasurementError:
        raise
    except OSError as exc:
        raise DirectoryMeasurementError("directory measurement failed") from exc
    finally:
        for fd in open_fds:
            try:
                os.close(fd)
            except OSError:
                pass
