"""Synthetic tests for the fixed-scope VPS adapter.

No test reads /srv/temp-convert or connects to a real VPS.
"""
import unittest
from unittest.mock import Mock

from hostvds_monitor.measure import DirectoryMeasurementError, DirectorySize
from hostvds_monitor.vps import VPS_TARGET, VPS_THRESHOLD_BYTES, measure_vps_directory


class VPSAdapterTests(unittest.TestCase):
    def test_permission_denied_is_failed_without_zero_measurement(self):
        failure = DirectoryMeasurementError("cannot safely open directory")
        failure.__cause__ = PermissionError(13, "permission denied")
        measure = Mock(side_effect=failure)
        result = measure_vps_directory(measure_fn=measure)
        self.assertEqual(result.status, "failed")
        self.assertEqual(result.error_code, "permission_denied")
        self.assertIsNone(result.total_bytes)
        self.assertIsNone(result.threshold_exceeded)
        self.assertIn("cannot read", result.details)
        measure.assert_called_once_with(VPS_TARGET, allowed_root=VPS_TARGET.parent)

    def test_success_reports_counts_and_threshold(self):
        measure = Mock(return_value=DirectorySize(12, 2, 3, 1))
        result = measure_vps_directory(measure_fn=measure)
        self.assertEqual(result.status, "success")
        self.assertEqual(result.total_bytes, 12)
        self.assertEqual(result.files_count, 2)
        self.assertEqual(result.directories_count, 3)
        self.assertEqual(result.skipped_symlinks, 1)
        self.assertFalse(result.threshold_exceeded)
        self.assertIsNone(result.error_code)

    def test_exact_threshold_is_not_exceeded(self):
        measure = Mock(return_value=DirectorySize(VPS_THRESHOLD_BYTES, 1, 1, 0))
        result = measure_vps_directory(measure_fn=measure)
        self.assertFalse(result.threshold_exceeded)

    def test_greater_than_threshold_is_exceeded(self):
        measure = Mock(return_value=DirectorySize(VPS_THRESHOLD_BYTES + 1, 1, 1, 0))
        result = measure_vps_directory(measure_fn=measure)
        self.assertTrue(result.threshold_exceeded)

    def test_missing_target_is_a_failure_not_zero(self):
        measure = Mock(side_effect=FileNotFoundError(2, "not found"))
        result = measure_vps_directory(measure_fn=measure)
        self.assertEqual(result.status, "failed")
        self.assertEqual(result.error_code, "target_not_found")
        self.assertIsNone(result.total_bytes)

    def test_unexpected_error_is_sanitized(self):
        measure = Mock(side_effect=RuntimeError("private path or data"))
        result = measure_vps_directory(measure_fn=measure)
        self.assertEqual(result.status, "failed")
        self.assertEqual(result.error_code, "measurement_failed")
        self.assertNotIn("private path", result.details)

    def test_result_uses_fixed_target_and_provider(self):
        measure = Mock(return_value=DirectorySize(0, 0, 1, 0))
        result = measure_vps_directory(measure_fn=measure)
        self.assertEqual(result.provider, "vps")
        self.assertEqual(result.target_id, "vps-temp-convert")
        self.assertEqual(result.target_label, "/srv/temp-convert/")
        measure.assert_called_once_with(VPS_TARGET, allowed_root=VPS_TARGET.parent)


if __name__ == "__main__":
    unittest.main()
