"""Synthetic tests for safe local directory measurement."""

import os
import tempfile
import unittest
from pathlib import Path

from hostvds_monitor.measure import DirectoryMeasurementError, measure_directory_size


class MeasureDirectorySizeTests(unittest.TestCase):
    def test_sums_regular_files_recursively(self):
        with tempfile.TemporaryDirectory() as tmp:
            boundary = Path(tmp)
            root = boundary / "target"
            nested = root / "nested"
            nested.mkdir(parents=True)
            (root / "one.bin").write_bytes(b"12345")
            (nested / "two.bin").write_bytes(b"1234567")

            result = measure_directory_size(root, allowed_root=boundary)

            self.assertEqual(result.total_bytes, 12)
            self.assertEqual(result.files_count, 2)
            self.assertEqual(result.directories_count, 2)
            self.assertEqual(result.skipped_symlinks, 0)

    def test_empty_directory_has_zero_size(self):
        with tempfile.TemporaryDirectory() as tmp:
            boundary = Path(tmp)
            root = boundary / "empty"
            root.mkdir()
            result = measure_directory_size(root, allowed_root=boundary)
            self.assertEqual(result.total_bytes, 0)
            self.assertEqual(result.files_count, 0)
            self.assertEqual(result.directories_count, 1)

    def test_skips_file_and_directory_symlinks(self):
        with tempfile.TemporaryDirectory() as tmp:
            boundary = Path(tmp)
            root = boundary / "target"
            outside = boundary / "outside"
            root.mkdir()
            outside.mkdir()
            (outside / "secret.bin").write_bytes(b"x" * 100)
            (root / "normal.bin").write_bytes(b"abc")
            try:
                (root / "file-link").symlink_to(outside / "secret.bin")
                (root / "dir-link").symlink_to(outside, target_is_directory=True)
            except (OSError, NotImplementedError) as exc:
                self.skipTest(f"symlinks unavailable: {exc}")

            result = measure_directory_size(root, allowed_root=boundary)

            self.assertEqual(result.total_bytes, 3)
            self.assertEqual(result.files_count, 1)
            self.assertEqual(result.skipped_symlinks, 2)

    def test_rejects_path_outside_allowed_root(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            boundary = base / "allowed"
            outside = base / "outside"
            boundary.mkdir()
            outside.mkdir()
            with self.assertRaises(DirectoryMeasurementError):
                measure_directory_size(outside, allowed_root=boundary)

    def test_rejects_missing_root(self):
        with tempfile.TemporaryDirectory() as tmp:
            boundary = Path(tmp)
            with self.assertRaises(DirectoryMeasurementError):
                measure_directory_size(boundary / "missing", allowed_root=boundary)

    def test_rejects_file_as_root(self):
        with tempfile.TemporaryDirectory() as tmp:
            boundary = Path(tmp)
            file_path = boundary / "file"
            file_path.write_text("x", encoding="utf-8")
            with self.assertRaises(DirectoryMeasurementError):
                measure_directory_size(file_path, allowed_root=boundary)

    def test_rejects_symlink_as_root(self):
        with tempfile.TemporaryDirectory() as tmp:
            boundary = Path(tmp)
            real = boundary / "real"
            real.mkdir()
            link = boundary / "link"
            try:
                link.symlink_to(real, target_is_directory=True)
            except (OSError, NotImplementedError) as exc:
                self.skipTest(f"symlinks unavailable: {exc}")
            with self.assertRaises(DirectoryMeasurementError):
                measure_directory_size(link, allowed_root=boundary)


if __name__ == "__main__":
    unittest.main()
