import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

from PIL import Image

from repostshield.cli import main
from repostshield.dataset import (
    DatasetIntakeError,
    assign_source_split,
    build_intake_manifest,
    validate_manifest,
    write_manifest,
)


def inventory_entry(path, family="photograph", split=None):
    value = {
        "path": path,
        "content_family": family,
        "source_license": {
            "kind": "creator_owned",
            "redistribution_allowed": False,
            "consent_record": "private:consent-record",
        },
    }
    if split is not None:
        value["split"] = split
    return value


def write_inventory(path, rows):
    path.write_text(
        "".join(json.dumps(row) + "\n" for row in rows),
        encoding="utf-8",
    )


class DatasetIntakeTests(unittest.TestCase):
    def test_intake_is_deterministic_and_does_not_publish_paths(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            first = root / "creator-name-private-one.png"
            second = root / "creator-name-private-two.png"
            Image.new("RGB", (160, 128), "red").save(first)
            Image.new("RGB", (192, 128), "blue").save(second)
            inventory_a = root / "inventory-a.jsonl"
            inventory_b = root / "inventory-b.jsonl"
            rows = [
                inventory_entry(first.name),
                inventory_entry(second.name, "digital_illustration"),
            ]
            write_inventory(inventory_a, rows)
            write_inventory(inventory_b, list(reversed(rows)))

            records_a = build_intake_manifest(
                inventory_a, split_seed="preregistered-seed")
            records_b = build_intake_manifest(
                inventory_b, split_seed="preregistered-seed")

            self.assertEqual(records_a, records_b)
            rendered = json.dumps(records_a)
            self.assertNotIn(first.name, rendered)
            self.assertNotIn(second.name, rendered)
            self.assertTrue(all(row["source_id"].startswith("src-") for row in records_a))
            self.assertTrue(all(
                row["operations"][0]["parameters"]["split_method"]
                == "hmac-sha256-v1"
                for row in records_a
            ))

    def test_explicit_split_and_exif_dimensions_are_preserved(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            image_path = root / "oriented.jpg"
            exif = Image.Exif()
            exif[274] = 6
            Image.new("RGB", (120, 200), "green").save(image_path, exif=exif)
            inventory = root / "inventory.jsonl"
            write_inventory(inventory, [
                inventory_entry(image_path.name, split="holdout"),
            ])

            record = build_intake_manifest(
                inventory, split_seed="fixed-seed")[0]

            self.assertEqual(record["split"], "holdout")
            self.assertEqual((record["width"], record["height"]), (200, 120))
            self.assertEqual(
                record["operations"][0]["parameters"]["split_method"], "explicit")

    def test_duplicate_bytes_and_unknown_fields_are_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            image_path = root / "same.png"
            Image.new("RGB", (128, 128), "black").save(image_path)
            duplicate_inventory = root / "duplicates.jsonl"
            row = inventory_entry(image_path.name)
            write_inventory(duplicate_inventory, [row, row])
            with self.assertRaisesRegex(DatasetIntakeError, "duplicate source bytes"):
                build_intake_manifest(
                    duplicate_inventory, split_seed="fixed-seed")

            invalid_inventory = root / "invalid.jsonl"
            invalid = dict(row, creator_email="private@example.test")
            write_inventory(invalid_inventory, [invalid])
            with self.assertRaisesRegex(DatasetIntakeError, "unknown inventory fields"):
                build_intake_manifest(
                    invalid_inventory, split_seed="fixed-seed")

    def test_animated_source_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            image_path = root / "animated.gif"
            frames = [
                Image.new("RGB", (128, 128), "red"),
                Image.new("RGB", (128, 128), "blue"),
            ]
            frames[0].save(
                image_path,
                save_all=True,
                append_images=frames[1:],
                duration=20,
                loop=0,
            )
            inventory = root / "inventory.jsonl"
            write_inventory(inventory, [inventory_entry(image_path.name)])
            with self.assertRaisesRegex(DatasetIntakeError, "multi-frame"):
                build_intake_manifest(inventory, split_seed="fixed-seed")

    def test_cli_writes_a_manifest_that_validates(self):
        with tempfile.TemporaryDirectory() as directory, \
                contextlib.redirect_stdout(io.StringIO()) as output:
            root = Path(directory)
            image_path = root / "source.png"
            Image.new("RGB", (128, 128), "purple").save(image_path)
            inventory = root / "inventory.jsonl"
            manifest = root / "manifest.jsonl"
            write_inventory(inventory, [inventory_entry(image_path.name)])

            self.assertEqual(main([
                "dataset-intake",
                str(inventory),
                str(manifest),
                "--split-seed",
                "fixed-seed",
            ]), 0)
            summary, errors = validate_manifest(manifest)
            self.assertFalse(errors)
            self.assertTrue(summary["valid"])
            self.assertEqual(main(["dataset-validate", str(manifest)]), 0)
            self.assertIn('"unique_sources": 1', output.getvalue())
            with self.assertRaises(DatasetIntakeError):
                write_manifest(
                    build_intake_manifest(inventory, split_seed="fixed-seed"),
                    manifest,
                )

    def test_cli_never_overwrites_a_source_image(self):
        with tempfile.TemporaryDirectory() as directory, \
                contextlib.redirect_stdout(io.StringIO()):
            root = Path(directory)
            image_path = root / "source.png"
            Image.new("RGB", (128, 128), "orange").save(image_path)
            original_bytes = image_path.read_bytes()
            inventory = root / "inventory.jsonl"
            write_inventory(inventory, [inventory_entry(image_path.name)])
            with self.assertRaisesRegex(SystemExit, "must not overwrite"):
                main([
                    "dataset-intake",
                    str(inventory),
                    str(image_path),
                    "--split-seed",
                    "fixed-seed",
                    "--force",
                ])
            self.assertEqual(image_path.read_bytes(), original_bytes)

    def test_split_assignment_rejects_incomplete_ratios(self):
        with self.assertRaises(DatasetIntakeError):
            assign_source_split(
                "a" * 64,
                "seed",
                {"train": 0.8, "holdout": 0.2},
            )


if __name__ == "__main__":
    unittest.main()
