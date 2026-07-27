import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
VALIDATOR = ROOT / "tools" / "validate_dataset_manifest.py"
HASH_A = "a" * 64
HASH_B = "b" * 64


def record(sample_id, source_id, split="train", output_hash=HASH_B):
    return {
        "schema_version": 1,
        "sample_id": sample_id,
        "source_id": source_id,
        "split": split,
        "content_family": "photograph",
        "source_sha256": HASH_A,
        "output_sha256": output_hash,
        "width": 256,
        "height": 256,
        "source_license": {
            "kind": "creator_owned",
            "redistribution_allowed": False,
        },
        "operations": [{"name": "clean"}],
        "platform": (
            {"name": "Example", "captured_at": "2026-07-27T00:00:00Z"}
            if split == "platform_holdout" else None
        ),
    }


class DatasetManifestTests(unittest.TestCase):
    def run_validator(self, rows):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "manifest.jsonl"
            path.write_text(
                "".join(json.dumps(row) + "\n" for row in rows),
                encoding="utf-8",
            )
            return subprocess.run(
                [sys.executable, str(VALIDATOR), str(path)],
                capture_output=True,
                text=True,
                check=False,
            )

    def test_valid_manifest(self):
        result = self.run_validator([
            record("sample-1", "source-1"),
            record("sample-2", "source-1", output_hash="c" * 64),
        ])
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(json.loads(result.stdout)["valid"])

    def test_source_split_leakage_is_rejected(self):
        result = self.run_validator([
            record("sample-1", "source-1", "train"),
            record("sample-2", "source-1", "holdout", "c" * 64),
        ])
        self.assertEqual(result.returncode, 1)
        self.assertIn("leaks across", result.stderr)

    def test_duplicate_and_invalid_hash_are_rejected(self):
        invalid = record("sample-1", "source-2")
        invalid["source_sha256"] = "not-a-hash"
        invalid["unexpected"] = True
        result = self.run_validator([
            record("sample-1", "source-1"),
            invalid,
        ])
        self.assertEqual(result.returncode, 1)
        self.assertIn("duplicate sample_id", result.stderr)
        self.assertIn("source_sha256", result.stderr)
        self.assertIn("unknown fields", result.stderr)

    def test_nested_schema_types_and_platform_timestamp_are_rejected(self):
        invalid = record("sample-1", "source-1", "platform_holdout")
        invalid["source_license"]["license_url"] = 123
        invalid["operations"][0]["parameters"] = "not-an-object"
        invalid["platform"]["captured_at"] = "2026-07-27"
        invalid["notes"] = ["not", "text"]
        result = self.run_validator([invalid])
        self.assertEqual(result.returncode, 1)
        self.assertIn("license_url", result.stderr)
        self.assertIn("parameters must be an object", result.stderr)
        self.assertIn("ISO 8601 timezone", result.stderr)
        self.assertIn("notes must be a string", result.stderr)

    def test_unhashable_enum_values_are_reported_instead_of_crashing(self):
        invalid = record("sample-1", "source-1")
        invalid["split"] = ["train"]
        invalid["content_family"] = {"name": "photograph"}
        invalid["source_license"]["kind"] = ["creator_owned"]
        result = self.run_validator([invalid])
        self.assertEqual(result.returncode, 1)
        self.assertIn("unsupported split", result.stderr)
        self.assertIn("unsupported content_family", result.stderr)
        self.assertIn("source_license.kind", result.stderr)


if __name__ == "__main__":
    unittest.main()
