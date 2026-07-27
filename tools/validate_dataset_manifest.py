#!/usr/bin/env python3
"""Validate a RepostShield JSONL dataset manifest without third-party packages."""
from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter
from pathlib import Path

VALID_SPLITS = {"train", "calibration", "holdout", "platform_holdout"}
VALID_FAMILIES = {
    "photograph", "digital_illustration", "flat_art", "line_art", "comic",
    "texture", "low_contrast", "screenshot", "other",
}
VALID_LICENSES = {
    "creator_owned", "permissive_license", "public_domain", "private_consent",
}
SHA256 = re.compile(r"^[0-9a-f]{64}$")
MAX_IMAGE_PIXELS = 40_000_000
RECORD_FIELDS = {
    "schema_version", "sample_id", "source_id", "split", "content_family",
    "source_sha256", "output_sha256", "width", "height", "source_license",
    "operations", "platform", "notes",
}
LICENSE_FIELDS = {
    "kind", "redistribution_allowed", "license_name", "license_url",
    "consent_record",
}
OPERATION_FIELDS = {"name", "parameters", "software"}
SOFTWARE_FIELDS = {"name", "version"}
PLATFORM_FIELDS = {"name", "app_version", "os", "device", "captured_at"}


def _error(errors: list[str], line: int, message: str) -> None:
    errors.append(f"line {line}: {message}")


def validate_manifest(path: Path) -> tuple[dict, list[str]]:
    errors: list[str] = []
    sample_ids: set[str] = set()
    source_splits: dict[str, str] = {}
    source_hashes: dict[str, str] = {}
    split_counts: Counter[str] = Counter()
    family_counts: Counter[str] = Counter()
    records = 0

    try:
        handle = path.open("r", encoding="utf-8")
    except OSError as exc:
        return {}, [f"could not open manifest: {exc}"]

    with handle:
        for line_number, raw_line in enumerate(handle, 1):
            if not raw_line.strip():
                continue
            records += 1
            try:
                record = json.loads(raw_line)
            except json.JSONDecodeError as exc:
                _error(errors, line_number, f"invalid JSON: {exc.msg}")
                continue
            if not isinstance(record, dict):
                _error(errors, line_number, "record must be a JSON object")
                continue

            required = {
                "schema_version", "sample_id", "source_id", "split",
                "content_family", "source_sha256", "output_sha256", "width",
                "height", "source_license", "operations",
            }
            missing = sorted(required - record.keys())
            if missing:
                _error(errors, line_number, f"missing fields: {', '.join(missing)}")
                continue
            unknown = sorted(record.keys() - RECORD_FIELDS)
            if unknown:
                _error(errors, line_number, f"unknown fields: {', '.join(unknown)}")

            if record["schema_version"] != 1:
                _error(errors, line_number, "schema_version must be 1")

            sample_id = record["sample_id"]
            source_id = record["source_id"]
            if not isinstance(sample_id, str) or not sample_id:
                _error(errors, line_number, "sample_id must be a non-empty string")
            elif sample_id in sample_ids:
                _error(errors, line_number, f"duplicate sample_id {sample_id!r}")
            else:
                sample_ids.add(sample_id)
            if not isinstance(source_id, str) or not source_id:
                _error(errors, line_number, "source_id must be a non-empty string")
                source_id = None

            split = record["split"]
            if split not in VALID_SPLITS:
                _error(errors, line_number, f"unsupported split {split!r}")
            else:
                split_counts[split] += 1
                if source_id:
                    previous_split = source_splits.setdefault(source_id, split)
                    if previous_split != split:
                        _error(
                            errors, line_number,
                            f"source {source_id!r} leaks across {previous_split!r} and {split!r}",
                        )

            family = record["content_family"]
            if family not in VALID_FAMILIES:
                _error(errors, line_number, f"unsupported content_family {family!r}")
            else:
                family_counts[family] += 1

            source_hash = record["source_sha256"]
            output_hash = record["output_sha256"]
            if not isinstance(source_hash, str) or not SHA256.fullmatch(source_hash):
                _error(errors, line_number, "source_sha256 must be 64 lowercase hex characters")
            elif source_id:
                previous_hash = source_hashes.setdefault(source_id, source_hash)
                if previous_hash != source_hash:
                    _error(errors, line_number, f"source {source_id!r} has inconsistent hashes")
            if not isinstance(output_hash, str) or not SHA256.fullmatch(output_hash):
                _error(errors, line_number, "output_sha256 must be 64 lowercase hex characters")

            width, height = record["width"], record["height"]
            if (not isinstance(width, int) or not isinstance(height, int)
                    or min(width, height) < 1):
                _error(errors, line_number, "width and height must be positive integers")
            elif width * height > MAX_IMAGE_PIXELS:
                _error(
                    errors, line_number,
                    f"decoded image exceeds the {MAX_IMAGE_PIXELS}-pixel verifier limit",
                )

            license_info = record["source_license"]
            if not isinstance(license_info, dict):
                _error(errors, line_number, "source_license must be an object")
            else:
                unknown = sorted(license_info.keys() - LICENSE_FIELDS)
                if unknown:
                    _error(
                        errors, line_number,
                        f"unknown source_license fields: {', '.join(unknown)}",
                    )
                if license_info.get("kind") not in VALID_LICENSES:
                    _error(errors, line_number, "source_license.kind is unsupported")
                if not isinstance(license_info.get("redistribution_allowed"), bool):
                    _error(
                        errors, line_number,
                        "source_license.redistribution_allowed must be boolean",
                    )

            operations = record["operations"]
            if not isinstance(operations, list):
                _error(errors, line_number, "operations must be an array")
            else:
                for operation_index, operation in enumerate(operations):
                    if (not isinstance(operation, dict)
                            or not isinstance(operation.get("name"), str)
                            or not operation["name"]):
                        _error(
                            errors, line_number,
                            f"operation {operation_index} needs a non-empty name",
                        )
                        continue
                    unknown = sorted(operation.keys() - OPERATION_FIELDS)
                    if unknown:
                        _error(
                            errors, line_number,
                            f"operation {operation_index} has unknown fields: "
                            f"{', '.join(unknown)}",
                        )
                    software = operation.get("software")
                    if software is not None:
                        if not isinstance(software, dict):
                            _error(
                                errors, line_number,
                                f"operation {operation_index} software must be an object",
                            )
                        else:
                            unknown = sorted(software.keys() - SOFTWARE_FIELDS)
                            if unknown:
                                _error(
                                    errors, line_number,
                                    f"operation {operation_index} software has unknown "
                                    f"fields: {', '.join(unknown)}",
                                )
                            if not software.get("name") or not software.get("version"):
                                _error(
                                    errors, line_number,
                                    f"operation {operation_index} software requires "
                                    "name and version",
                                )

            platform = record.get("platform")
            if split == "platform_holdout" and not isinstance(platform, dict):
                _error(errors, line_number, "platform_holdout requires platform metadata")
            if isinstance(platform, dict):
                unknown = sorted(platform.keys() - PLATFORM_FIELDS)
                if unknown:
                    _error(
                        errors, line_number,
                        f"platform has unknown fields: {', '.join(unknown)}",
                    )
                if not platform.get("name") or not platform.get("captured_at"):
                    _error(
                        errors, line_number,
                        "platform metadata requires name and captured_at",
                    )

    if records == 0:
        errors.append("manifest contains no records")

    summary = {
        "manifest": str(path),
        "records": records,
        "unique_sources": len(source_splits),
        "splits": dict(sorted(split_counts.items())),
        "content_families": dict(sorted(family_counts.items())),
        "valid": not errors,
        "error_count": len(errors),
    }
    return summary, errors


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Validate a RepostShield dataset JSONL manifest.")
    parser.add_argument("manifest", type=Path)
    parser.add_argument("--max-errors", type=int, default=50)
    args = parser.parse_args(argv)
    if args.max_errors < 1:
        parser.error("--max-errors must be at least 1")

    summary, errors = validate_manifest(args.manifest)
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    for message in errors[:args.max_errors]:
        print(message, file=sys.stderr)
    if len(errors) > args.max_errors:
        print(
            f"... {len(errors) - args.max_errors} additional errors omitted",
            file=sys.stderr,
        )
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
