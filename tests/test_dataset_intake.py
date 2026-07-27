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
    build_roundtrip_manifest,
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

    def test_platform_holdout_can_be_explicitly_frozen_at_intake(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            image_path = root / "private-creator-name.png"
            Image.new("RGB", (128, 160), "navy").save(image_path)
            inventory = root / "inventory.jsonl"
            write_inventory(inventory, [
                inventory_entry(image_path.name, split="platform_holdout"),
            ])

            record = build_intake_manifest(
                inventory, split_seed="fixed-seed")[0]

            self.assertEqual(record["split"], "platform_holdout")
            self.assertNotIn(image_path.name, json.dumps(record))

    def test_roundtrip_observation_is_deterministic_and_sanitized(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "private-source.png"
            downloaded = root / "creator-name-downloaded.webp"
            Image.new("RGB", (160, 128), "purple").save(source)
            Image.new("RGB", (80, 64), "purple").save(
                downloaded, "WEBP", quality=70)
            inventory = root / "inventory.jsonl"
            manifest = root / "manifest.jsonl"
            observations = root / "observations.jsonl"
            write_inventory(inventory, [
                inventory_entry(source.name, split="platform_holdout"),
            ])
            base = build_intake_manifest(inventory, split_seed="fixed-seed")
            write_manifest(base, manifest)
            write_inventory(observations, [{
                "path": downloaded.name,
                "parent_sample_id": base[0]["sample_id"],
                "platform": {
                    "name": "Example Platform",
                    "app_version": "1.2.3",
                    "os": "Test OS",
                    "device": "test-device-class",
                    "captured_at": "2026-07-27T12:00:00+08:00",
                },
                "operations": [{
                    "name": "manual_download",
                    "parameters": {"surface": "normal-user-path"},
                }],
            }])

            first = build_roundtrip_manifest(manifest, observations)
            second = build_roundtrip_manifest(manifest, observations)

            self.assertEqual(first, second)
            self.assertEqual(len(first), 2)
            observed = next(row for row in first if row.get("platform") is not None)
            self.assertEqual(observed["split"], "platform_holdout")
            self.assertEqual((observed["width"], observed["height"]), (80, 64))
            self.assertEqual(
                [operation["name"] for operation in observed["operations"]][-2:],
                ["manual_download", "platform_round_trip"],
            )
            self.assertEqual(
                observed["operations"][-1]["parameters"]["parent_sample_id"],
                base[0]["sample_id"],
            )
            rendered = json.dumps(first)
            self.assertNotIn(downloaded.name, rendered)
            self.assertNotIn(source.name, rendered)

    def test_roundtrip_requires_frozen_platform_holdout_parent(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "source.png"
            downloaded = root / "downloaded.jpg"
            Image.new("RGB", (128, 128), "black").save(source)
            Image.new("RGB", (128, 128), "gray").save(downloaded)
            inventory = root / "inventory.jsonl"
            manifest = root / "manifest.jsonl"
            observations = root / "observations.jsonl"
            write_inventory(inventory, [
                inventory_entry(source.name, split="holdout"),
            ])
            base = build_intake_manifest(inventory, split_seed="fixed-seed")
            write_manifest(base, manifest)
            write_inventory(observations, [{
                "path": downloaded.name,
                "parent_sample_id": base[0]["sample_id"],
                "platform": {
                    "name": "Example",
                    "captured_at": "2026-07-27T04:00:00Z",
                },
            }])

            with self.assertRaisesRegex(
                DatasetIntakeError, "must use platform_holdout"
            ):
                build_roundtrip_manifest(manifest, observations)

    def test_roundtrip_rejects_duplicate_and_invalid_observations(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "source.png"
            downloaded = root / "downloaded.png"
            Image.new("RGB", (128, 128), "black").save(source)
            Image.new("RGB", (128, 128), "white").save(downloaded)
            inventory = root / "inventory.jsonl"
            manifest = root / "manifest.jsonl"
            observations = root / "observations.jsonl"
            write_inventory(inventory, [
                inventory_entry(source.name, split="platform_holdout"),
            ])
            base = build_intake_manifest(inventory, split_seed="fixed-seed")
            write_manifest(base, manifest)
            row = {
                "path": downloaded.name,
                "parent_sample_id": base[0]["sample_id"],
                "platform": {
                    "name": "Example",
                    "captured_at": "2026-07-27T04:00:00Z",
                },
            }
            write_inventory(observations, [row, row])
            with self.assertRaisesRegex(
                DatasetIntakeError, "duplicate platform observation"
            ):
                build_roundtrip_manifest(manifest, observations)

            invalid = dict(row)
            invalid["platform"] = {
                "name": "Example",
                "captured_at": "2026-07-27",
            }
            write_inventory(observations, [invalid])
            with self.assertRaisesRegex(
                DatasetIntakeError, "ISO 8601 timezone"
            ):
                build_roundtrip_manifest(manifest, observations)

    def test_dataset_observe_cli_writes_a_valid_combined_manifest(self):
        with tempfile.TemporaryDirectory() as directory, \
                contextlib.redirect_stdout(io.StringIO()) as output:
            root = Path(directory)
            source = root / "source.png"
            downloaded = root / "downloaded.jpg"
            Image.new("RGB", (160, 128), "teal").save(source)
            Image.new("RGB", (128, 96), "teal").save(
                downloaded, "JPEG", quality=65)
            inventory = root / "inventory.jsonl"
            manifest = root / "manifest.jsonl"
            observations = root / "observations.jsonl"
            combined = root / "combined.jsonl"
            write_inventory(inventory, [
                inventory_entry(source.name, split="platform_holdout"),
            ])
            base = build_intake_manifest(inventory, split_seed="fixed-seed")
            write_manifest(base, manifest)
            write_inventory(observations, [{
                "path": downloaded.name,
                "parent_sample_id": base[0]["sample_id"],
                "platform": {
                    "name": "Example",
                    "captured_at": "2026-07-27T04:00:00Z",
                },
            }])

            self.assertEqual(main([
                "dataset-observe",
                str(manifest),
                str(observations),
                str(combined),
            ]), 0)
            summary, errors = validate_manifest(combined)
            self.assertFalse(errors)
            self.assertEqual(summary["records"], 2)
            self.assertIn('"records": 2', output.getvalue())

    def test_dataset_observe_never_overwrites_an_observed_image(self):
        with tempfile.TemporaryDirectory() as directory, \
                contextlib.redirect_stdout(io.StringIO()):
            root = Path(directory)
            source = root / "source.png"
            downloaded = root / "downloaded.png"
            Image.new("RGB", (128, 128), "red").save(source)
            Image.new("RGB", (128, 128), "blue").save(downloaded)
            inventory = root / "inventory.jsonl"
            manifest = root / "manifest.jsonl"
            observations = root / "observations.jsonl"
            write_inventory(inventory, [
                inventory_entry(source.name, split="platform_holdout"),
            ])
            base = build_intake_manifest(inventory, split_seed="fixed-seed")
            write_manifest(base, manifest)
            write_inventory(observations, [{
                "path": downloaded.name,
                "parent_sample_id": base[0]["sample_id"],
                "platform": {
                    "name": "Example",
                    "captured_at": "2026-07-27T04:00:00Z",
                },
            }])
            original_bytes = downloaded.read_bytes()

            with self.assertRaisesRegex(SystemExit, "must not overwrite"):
                main([
                    "dataset-observe",
                    str(manifest),
                    str(observations),
                    str(downloaded),
                    "--force",
                ])
            self.assertEqual(downloaded.read_bytes(), original_bytes)

    def test_second_roundtrip_inherits_the_first_operation_chain(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "source.png"
            first_download = root / "first.jpg"
            second_download = root / "second.webp"
            Image.new("RGB", (192, 160), "gold").save(source)
            Image.new("RGB", (144, 120), "gold").save(
                first_download, "JPEG", quality=70)
            Image.new("RGB", (96, 80), "gold").save(
                second_download, "WEBP", quality=55)
            inventory = root / "inventory.jsonl"
            manifest = root / "manifest.jsonl"
            first_observations = root / "first-observations.jsonl"
            first_manifest = root / "first-manifest.jsonl"
            second_observations = root / "second-observations.jsonl"
            write_inventory(inventory, [
                inventory_entry(source.name, split="platform_holdout"),
            ])
            base = build_intake_manifest(inventory, split_seed="fixed-seed")
            write_manifest(base, manifest)
            write_inventory(first_observations, [{
                "path": first_download.name,
                "parent_sample_id": base[0]["sample_id"],
                "platform": {
                    "name": "First Platform",
                    "captured_at": "2026-07-27T04:00:00Z",
                },
            }])
            first = build_roundtrip_manifest(manifest, first_observations)
            write_manifest(first, first_manifest)
            first_record = next(
                row for row in first if row.get("platform") is not None)
            write_inventory(second_observations, [{
                "path": second_download.name,
                "parent_sample_id": first_record["sample_id"],
                "platform": {
                    "name": "Second Platform",
                    "captured_at": "2026-07-27T05:00:00Z",
                },
            }])

            second = build_roundtrip_manifest(
                first_manifest, second_observations)
            second_record = next(
                row for row in second
                if row.get("platform", {}).get("name") == "Second Platform"
            )

            roundtrips = [
                operation for operation in second_record["operations"]
                if operation["name"] == "platform_round_trip"
            ]
            self.assertEqual(len(roundtrips), 2)
            self.assertEqual(
                roundtrips[-1]["parameters"]["parent_sample_id"],
                first_record["sample_id"],
            )
            self.assertEqual(
                [operation["parameters"]["output_format"]
                 for operation in roundtrips],
                ["jpeg", "webp"],
            )


if __name__ == "__main__":
    unittest.main()
