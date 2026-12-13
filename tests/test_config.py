"""Unit tests for task registry validation; all fixtures are synthetic."""

import copy
import json
import tempfile
import unittest
from pathlib import Path

from hostvds_monitor.config import ConfigError, load_task_registry, validate_task_registry


VALID = {
    "schema_version": 1,
    "max_active_tasks": 3,
    "execution_mode": "manual_review_required",
    "tasks": [{
        "task_id": "VPS-DAILY-001",
        "name": "Check temporary directory sizes",
        "enabled": False,
        "frequency": "daily",
        "operation": "read_only",
        "check_type": "directory_size",
        "targets": [
            {"target_id": "vps-temp-convert", "provider": "vps", "path": "/srv/temp-convert/", "threshold_bytes": 100000000},
            {"target_id": "dropbox-tempfile-org", "provider": "dropbox", "path": "/TempFile.org", "threshold_bytes": 100000000},
        ],
        "on_threshold_exceeded": "report_only",
        "allow_delete": False,
        "allow_move": False,
        "allow_modify": False,
    }],
}


class ValidateRegistryTests(unittest.TestCase):
    def test_accepts_approved_example(self):
        self.assertEqual(validate_task_registry(copy.deepcopy(VALID)), VALID)

    def test_rejects_non_object(self):
        with self.assertRaises(ConfigError):
            validate_task_registry([])

    def test_rejects_unknown_top_level_key(self):
        data = copy.deepcopy(VALID)
        data["unexpected"] = True
        with self.assertRaises(ConfigError):
            validate_task_registry(data)

    def test_rejects_more_than_three_active_tasks(self):
        data = copy.deepcopy(VALID)
        data["tasks"] = [copy.deepcopy(VALID["tasks"][0]) for _ in range(4)]
        for i, task in enumerate(data["tasks"]):
            task["task_id"] = f"TASK-{i}"
            task["enabled"] = True
        with self.assertRaises(ConfigError):
            validate_task_registry(data)

    def test_rejects_duplicate_task_ids(self):
        data = copy.deepcopy(VALID)
        second = copy.deepcopy(data["tasks"][0])
        second["enabled"] = False
        data["tasks"].append(second)
        with self.assertRaises(ConfigError):
            validate_task_registry(data)

    def test_rejects_write_operation(self):
        data = copy.deepcopy(VALID)
        data["tasks"][0]["operation"] = "write"
        with self.assertRaises(ConfigError):
            validate_task_registry(data)

    def test_rejects_path_traversal_or_unapproved_path(self):
        data = copy.deepcopy(VALID)
        data["tasks"][0]["targets"][0]["path"] = "/srv/temp-convert/../../etc/"
        with self.assertRaises(ConfigError):
            validate_task_registry(data)

    def test_rejects_enabled_mutation_flag(self):
        data = copy.deepcopy(VALID)
        data["tasks"][0]["allow_delete"] = True
        with self.assertRaises(ConfigError):
            validate_task_registry(data)

    def test_rejects_boolean_as_threshold(self):
        data = copy.deepcopy(VALID)
        data["tasks"][0]["targets"][0]["threshold_bytes"] = True
        with self.assertRaises(ConfigError):
            validate_task_registry(data)

    def test_rejects_duplicate_physical_target_with_different_ids(self):
        data = copy.deepcopy(VALID)
        duplicate = {
            **data["tasks"][0]["targets"][0],
            "target_id": "vps-temp-convert-alias",
        }
        data["tasks"][0]["targets"].append(duplicate)
        with self.assertRaisesRegex(ConfigError, "duplicate provider/path target"):
            validate_task_registry(data)

    def test_loads_valid_json_file(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "tasks.json"
            path.write_text(json.dumps(VALID), encoding="utf-8")
            self.assertEqual(load_task_registry(path), VALID)

    def test_rejects_duplicate_json_keys_at_every_object_level(self):
        valid_json = json.dumps(VALID)
        duplicate_documents = (
            valid_json.replace('"schema_version": 1', '"schema_version": 1, "schema_version": 1', 1),
            valid_json.replace('"enabled": false', '"enabled": false, "enabled": true', 1),
            valid_json.replace(
                '"path": "/srv/temp-convert/"',
                '"path": "/srv/temp-convert/", "path": "/etc/"',
                1,
            ),
        )
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "tasks.json"
            for document in duplicate_documents:
                with self.subTest(document=document):
                    path.write_text(document, encoding="utf-8")
                    with self.assertRaisesRegex(ConfigError, "duplicate JSON object key"):
                        load_task_registry(path)

    def test_rejects_invalid_json_file(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "tasks.json"
            path.write_text("{invalid", encoding="utf-8")
            with self.assertRaises(ConfigError):
                load_task_registry(path)

    def test_rejects_excessively_nested_json_without_traceback(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "tasks.json"
            path.write_text("[" * 10000 + "0" + "]" * 10000, encoding="utf-8")
            with self.assertRaisesRegex(ConfigError, "nesting exceeds"):
                load_task_registry(path)


if __name__ == "__main__":
    unittest.main()
