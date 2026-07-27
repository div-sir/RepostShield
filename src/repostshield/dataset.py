"""Deterministic, privacy-conscious dataset intake and manifest validation."""
from __future__ import annotations

import hashlib
import hmac
import json
import math
import re
from copy import deepcopy
from collections import Counter
from datetime import datetime
from pathlib import Path
from typing import Iterable, Mapping

from PIL import Image, ImageOps

from . import __version__
from .fingerprint import MAX_IMAGE_PIXELS

VALID_SPLITS = {"train", "calibration", "holdout", "platform_holdout"}
INTAKE_SPLITS = {"train", "calibration", "holdout"}
EXPLICIT_INTAKE_SPLITS = VALID_SPLITS
VALID_FAMILIES = {
    "photograph", "digital_illustration", "flat_art", "line_art", "comic",
    "texture", "low_contrast", "screenshot", "other",
}
VALID_LICENSES = {
    "creator_owned", "permissive_license", "public_domain", "private_consent",
}
DEFAULT_SPLIT_RATIOS = {
    "train": 0.70,
    "calibration": 0.15,
    "holdout": 0.15,
}
SHA256 = re.compile(r"^[0-9a-f]{64}$")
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
INVENTORY_FIELDS = {"path", "content_family", "source_license", "split", "notes"}
OBSERVATION_FIELDS = {
    "path", "parent_sample_id", "platform", "operations", "notes",
}


class DatasetIntakeError(ValueError):
    """Raised when a private source inventory cannot be safely imported."""


def _error(errors: list[str], line: int, message: str) -> None:
    errors.append(f"line {line}: {message}")


def normalize_split_ratios(
    ratios: Mapping[str, float] | None = None,
) -> dict[str, float]:
    """Validate and normalize train/calibration/holdout split weights."""
    values = dict(DEFAULT_SPLIT_RATIOS if ratios is None else ratios)
    if set(values) != INTAKE_SPLITS:
        raise DatasetIntakeError(
            "split ratios must define exactly train, calibration, and holdout")
    if any(
        isinstance(value, bool)
        or not isinstance(value, (int, float))
        or not math.isfinite(float(value))
        or float(value) <= 0
        for value in values.values()
    ):
        raise DatasetIntakeError("every split ratio must be a positive finite number")
    total = sum(float(value) for value in values.values())
    return {name: float(values[name]) / total
            for name in ("train", "calibration", "holdout")}


def assign_source_split(
    source_sha256: str,
    split_seed: str,
    ratios: Mapping[str, float] | None = None,
) -> str:
    """Assign one source to a stable split using keyed hashing."""
    if not SHA256.fullmatch(source_sha256):
        raise DatasetIntakeError("source_sha256 must contain 64 lowercase hex characters")
    if not isinstance(split_seed, str) or not split_seed:
        raise DatasetIntakeError("split_seed must be a non-empty string")
    normalized = normalize_split_ratios(ratios)
    digest = hmac.new(
        split_seed.encode("utf-8"),
        b"split\0" + bytes.fromhex(source_sha256),
        hashlib.sha256,
    ).digest()
    point = int.from_bytes(digest[:8], "big") / 2**64
    cumulative = 0.0
    for split in ("train", "calibration", "holdout"):
        cumulative += normalized[split]
        if point < cumulative:
            return split
    return "holdout"


def opaque_source_id(source_sha256: str, split_seed: str) -> str:
    """Derive a stable ID without retaining a source filename."""
    if not SHA256.fullmatch(source_sha256):
        raise DatasetIntakeError("source_sha256 must contain 64 lowercase hex characters")
    if not split_seed:
        raise DatasetIntakeError("split_seed must be a non-empty string")
    digest = hmac.new(
        split_seed.encode("utf-8"),
        b"source-id\0" + bytes.fromhex(source_sha256),
        hashlib.sha256,
    ).hexdigest()
    return f"src-{digest[:24]}"


def _read_jsonl(path: Path) -> Iterable[tuple[int, dict]]:
    try:
        handle = path.open("r", encoding="utf-8")
    except OSError as exc:
        raise DatasetIntakeError(f"could not open inventory: {exc}") from exc
    with handle:
        for line_number, raw_line in enumerate(handle, 1):
            if not raw_line.strip():
                continue
            try:
                value = json.loads(raw_line)
            except json.JSONDecodeError as exc:
                raise DatasetIntakeError(
                    f"line {line_number}: invalid JSON: {exc.msg}") from exc
            if not isinstance(value, dict):
                raise DatasetIntakeError(
                    f"line {line_number}: inventory entry must be a JSON object")
            yield line_number, value


def _validate_license(value: object, line_number: int) -> dict:
    if not isinstance(value, dict):
        raise DatasetIntakeError(
            f"line {line_number}: source_license must be an object")
    unknown = sorted(value.keys() - LICENSE_FIELDS)
    if unknown:
        raise DatasetIntakeError(
            f"line {line_number}: unknown source_license fields: {', '.join(unknown)}")
    if (
        not isinstance(value.get("kind"), str)
        or value["kind"] not in VALID_LICENSES
    ):
        raise DatasetIntakeError(
            f"line {line_number}: source_license.kind is unsupported")
    if not isinstance(value.get("redistribution_allowed"), bool):
        raise DatasetIntakeError(
            f"line {line_number}: source_license.redistribution_allowed must be boolean")
    for field in ("license_name", "license_url", "consent_record"):
        optional_value = value.get(field)
        if optional_value is not None and not isinstance(optional_value, str):
            raise DatasetIntakeError(
                f"line {line_number}: source_license.{field} must be a string or null")
    return dict(value)


def _sha256_path(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _inspect_source(
    path: Path,
    line_number: int,
) -> tuple[str, int, int, str, int]:
    if not path.is_file():
        raise DatasetIntakeError(
            f"line {line_number}: source path is not a regular file")
    try:
        before = path.stat()
        source_hash = _sha256_path(path)
        with Image.open(path) as image:
            if getattr(image, "n_frames", 1) != 1:
                raise DatasetIntakeError(
                    f"line {line_number}: animated or multi-frame images are unsupported")
            if image.width * image.height > MAX_IMAGE_PIXELS:
                raise DatasetIntakeError(
                    f"line {line_number}: image exceeds the "
                    f"{MAX_IMAGE_PIXELS}-pixel safety limit")
            image.load()
            normalized = ImageOps.exif_transpose(image)
            width, height = normalized.size
            image_format = (image.format or path.suffix.lstrip(".") or "unknown").lower()
        after = path.stat()
        if (
            before.st_size != after.st_size
            or before.st_mtime_ns != after.st_mtime_ns
        ):
            raise DatasetIntakeError(
                f"line {line_number}: image changed while it was being read")
    except DatasetIntakeError:
        raise
    except (OSError, UnicodeError, ValueError) as exc:
        raise DatasetIntakeError(
            f"line {line_number}: could not read source image: {exc}") from exc
    return source_hash, width, height, image_format, after.st_size


def _validate_platform(value: object, line_number: int) -> dict:
    if not isinstance(value, dict):
        raise DatasetIntakeError(
            f"line {line_number}: platform must be an object")
    unknown = sorted(value.keys() - PLATFORM_FIELDS)
    if unknown:
        raise DatasetIntakeError(
            f"line {line_number}: unknown platform fields: {', '.join(unknown)}")
    name = value.get("name")
    captured_at = value.get("captured_at")
    if not isinstance(name, str) or not name:
        raise DatasetIntakeError(
            f"line {line_number}: platform.name must be a non-empty string")
    if not isinstance(captured_at, str):
        raise DatasetIntakeError(
            f"line {line_number}: platform.captured_at must be an ISO 8601 string")
    try:
        parsed = datetime.fromisoformat(captured_at.replace("Z", "+00:00"))
    except ValueError as exc:
        raise DatasetIntakeError(
            f"line {line_number}: platform.captured_at must include "
            "an ISO 8601 timezone") from exc
    if parsed.tzinfo is None:
        raise DatasetIntakeError(
            f"line {line_number}: platform.captured_at must include "
            "an ISO 8601 timezone")
    for field in ("app_version", "os", "device"):
        optional_value = value.get(field)
        if optional_value is not None and not isinstance(optional_value, str):
            raise DatasetIntakeError(
                f"line {line_number}: platform.{field} must be a string or null")
    return dict(value)


def _validate_observed_operations(value: object, line_number: int) -> list[dict]:
    if value is None:
        return []
    if not isinstance(value, list):
        raise DatasetIntakeError(
            f"line {line_number}: operations must be an array")
    validated: list[dict] = []
    for index, operation in enumerate(value):
        if not isinstance(operation, dict):
            raise DatasetIntakeError(
                f"line {line_number}: operation {index} must be an object")
        unknown = sorted(operation.keys() - OPERATION_FIELDS)
        if unknown:
            raise DatasetIntakeError(
                f"line {line_number}: operation {index} has unknown fields: "
                f"{', '.join(unknown)}")
        name = operation.get("name")
        if not isinstance(name, str) or not name:
            raise DatasetIntakeError(
                f"line {line_number}: operation {index} needs a non-empty name")
        parameters = operation.get("parameters")
        if parameters is not None and not isinstance(parameters, dict):
            raise DatasetIntakeError(
                f"line {line_number}: operation {index} parameters must be an object")
        software = operation.get("software")
        if software is not None:
            if not isinstance(software, dict):
                raise DatasetIntakeError(
                    f"line {line_number}: operation {index} software must be an object")
            unknown = sorted(software.keys() - SOFTWARE_FIELDS)
            if unknown:
                raise DatasetIntakeError(
                    f"line {line_number}: operation {index} software has unknown "
                    f"fields: {', '.join(unknown)}")
            if (
                not isinstance(software.get("name"), str)
                or not software["name"]
                or not isinstance(software.get("version"), str)
                or not software["version"]
            ):
                raise DatasetIntakeError(
                    f"line {line_number}: operation {index} software requires "
                    "name and version")
        validated.append(deepcopy(operation))
    return validated


def _load_valid_manifest(path: Path) -> list[dict]:
    try:
        before_hash = _sha256_path(path)
    except OSError as exc:
        raise DatasetIntakeError(
            f"could not read base manifest: {exc}") from exc
    summary, errors = validate_manifest(path)
    if errors:
        preview = "; ".join(errors[:5])
        if len(errors) > 5:
            preview += f"; and {len(errors) - 5} more"
        raise DatasetIntakeError(f"base manifest is invalid: {preview}")
    records: list[dict] = []
    try:
        with path.open("r", encoding="utf-8") as handle:
            for raw_line in handle:
                if raw_line.strip():
                    records.append(json.loads(raw_line))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise DatasetIntakeError(
            f"could not read base manifest: {exc}") from exc
    try:
        after_hash = _sha256_path(path)
    except OSError as exc:
        raise DatasetIntakeError(
            f"could not recheck base manifest: {exc}") from exc
    if len(records) != summary["records"] or before_hash != after_hash:
        raise DatasetIntakeError("base manifest changed while it was being read")
    return records


def build_intake_manifest(
    inventory_path: str | Path,
    *,
    split_seed: str,
    ratios: Mapping[str, float] | None = None,
    reserved_paths: Iterable[str | Path] = (),
) -> list[dict]:
    """Convert a private path inventory into a sanitized manifest.

    The inventory path and filenames are used only during intake and are never
    copied into the returned records.
    """
    inventory = Path(inventory_path)
    normalized_ratios = normalize_split_ratios(ratios)
    if not split_seed:
        raise DatasetIntakeError("split_seed must be a non-empty string")
    reserved = {
        Path(path).resolve()
        for path in reserved_paths
        if path is not None
    }
    records: list[dict] = []
    seen_hashes: dict[str, int] = {}
    for line_number, entry in _read_jsonl(inventory):
        unknown = sorted(entry.keys() - INVENTORY_FIELDS)
        if unknown:
            raise DatasetIntakeError(
                f"line {line_number}: unknown inventory fields: {', '.join(unknown)}")
        missing = sorted(
            {"path", "content_family", "source_license"} - entry.keys())
        if missing:
            raise DatasetIntakeError(
                f"line {line_number}: missing fields: {', '.join(missing)}")
        raw_path = entry["path"]
        if not isinstance(raw_path, str) or not raw_path:
            raise DatasetIntakeError(
                f"line {line_number}: path must be a non-empty string")
        family = entry["content_family"]
        if not isinstance(family, str) or family not in VALID_FAMILIES:
            raise DatasetIntakeError(
                f"line {line_number}: unsupported content_family {family!r}")
        license_info = _validate_license(entry["source_license"], line_number)
        source_path = Path(raw_path)
        if not source_path.is_absolute():
            source_path = inventory.parent / source_path
        if source_path.resolve() in reserved:
            raise DatasetIntakeError(
                f"line {line_number}: manifest or result output must not overwrite "
                "a source image")
        source_hash, width, height, image_format, _ = _inspect_source(
            source_path, line_number)
        if source_hash in seen_hashes:
            raise DatasetIntakeError(
                f"line {line_number}: duplicate source bytes also appear on "
                f"line {seen_hashes[source_hash]}")
        seen_hashes[source_hash] = line_number
        explicit_split = entry.get("split")
        if (
            explicit_split is not None
            and (
                not isinstance(explicit_split, str)
                or explicit_split not in EXPLICIT_INTAKE_SPLITS
            )
        ):
            raise DatasetIntakeError(
                f"line {line_number}: intake split must be train, calibration, "
                "holdout, or platform_holdout")
        split = explicit_split or assign_source_split(
            source_hash, split_seed, normalized_ratios)
        notes = entry.get("notes", "")
        if not isinstance(notes, str) or len(notes) > 2000:
            raise DatasetIntakeError(
                f"line {line_number}: notes must be a string of at most 2000 characters")
        source_id = opaque_source_id(source_hash, split_seed)
        records.append({
            "schema_version": 1,
            "sample_id": f"{source_id}-original",
            "source_id": source_id,
            "split": split,
            "content_family": family,
            "source_sha256": source_hash,
            "output_sha256": source_hash,
            "width": width,
            "height": height,
            "source_license": license_info,
            "operations": [{
                "name": "source_intake",
                "parameters": {
                    "original_format": image_format,
                    "split_method": (
                        "explicit" if explicit_split is not None
                        else "hmac-sha256-v1"
                    ),
                },
                "software": {
                    "name": "repostshield",
                    "version": __version__,
                },
            }],
            "notes": notes,
        })
    if not records:
        raise DatasetIntakeError("inventory contains no records")
    records.sort(key=lambda record: record["source_id"])
    return records


def build_roundtrip_manifest(
    manifest_path: str | Path,
    observation_inventory_path: str | Path,
    *,
    reserved_paths: Iterable[str | Path] = (),
) -> list[dict]:
    """Append sanitized platform observations to a valid manifest.

    Observation paths are private inputs and are never copied into the returned
    records. Each parent must already belong to ``platform_holdout`` so the
    source-level split stays frozen across every repost or compression cycle.
    """
    manifest = Path(manifest_path)
    observations = Path(observation_inventory_path)
    records = _load_valid_manifest(manifest)
    by_sample_id = {record["sample_id"]: record for record in records}
    reserved = {
        Path(path).resolve()
        for path in reserved_paths
        if path is not None
    }
    generated_ids: set[str] = set()
    observed = 0

    for line_number, entry in _read_jsonl(observations):
        unknown = sorted(entry.keys() - OBSERVATION_FIELDS)
        if unknown:
            raise DatasetIntakeError(
                f"line {line_number}: unknown observation fields: "
                f"{', '.join(unknown)}")
        missing = sorted(
            {"path", "parent_sample_id", "platform"} - entry.keys())
        if missing:
            raise DatasetIntakeError(
                f"line {line_number}: missing fields: {', '.join(missing)}")
        raw_path = entry["path"]
        if not isinstance(raw_path, str) or not raw_path:
            raise DatasetIntakeError(
                f"line {line_number}: path must be a non-empty string")
        parent_sample_id = entry["parent_sample_id"]
        if not isinstance(parent_sample_id, str) or not parent_sample_id:
            raise DatasetIntakeError(
                f"line {line_number}: parent_sample_id must be a non-empty string")
        parent = by_sample_id.get(parent_sample_id)
        if parent is None:
            raise DatasetIntakeError(
                f"line {line_number}: unknown parent_sample_id "
                f"{parent_sample_id!r}")
        if parent["split"] != "platform_holdout":
            raise DatasetIntakeError(
                f"line {line_number}: parent source must use platform_holdout")
        platform = _validate_platform(entry["platform"], line_number)
        operations = _validate_observed_operations(
            entry.get("operations"), line_number)
        notes = entry.get("notes", "")
        if not isinstance(notes, str) or len(notes) > 2000:
            raise DatasetIntakeError(
                f"line {line_number}: notes must be a string of at most "
                "2000 characters")

        observed_path = Path(raw_path)
        if not observed_path.is_absolute():
            observed_path = observations.parent / observed_path
        if observed_path.resolve() in reserved:
            raise DatasetIntakeError(
                f"line {line_number}: manifest or result output must not "
                "overwrite an observed image")
        output_hash, width, height, output_format, output_bytes = _inspect_source(
            observed_path, line_number)
        identity = json.dumps(
            {
                "parent_sample_id": parent_sample_id,
                "platform": platform,
                "output_sha256": output_hash,
            },
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8")
        suffix = hashlib.sha256(identity).hexdigest()[:24]
        sample_id = f"{parent['source_id']}-rt-{suffix}"
        if sample_id in by_sample_id or sample_id in generated_ids:
            raise DatasetIntakeError(
                f"line {line_number}: duplicate platform observation")
        generated_ids.add(sample_id)
        observed += 1

        record = {
            "schema_version": 1,
            "sample_id": sample_id,
            "source_id": parent["source_id"],
            "split": "platform_holdout",
            "content_family": parent["content_family"],
            "source_sha256": parent["source_sha256"],
            "output_sha256": output_hash,
            "width": width,
            "height": height,
            "source_license": deepcopy(parent["source_license"]),
            "operations": (
                deepcopy(parent["operations"])
                + operations
                + [{
                    "name": "platform_round_trip",
                    "parameters": {
                        "parent_sample_id": parent_sample_id,
                        "output_format": output_format,
                        "output_bytes": output_bytes,
                    },
                    "software": {
                        "name": "repostshield",
                        "version": __version__,
                    },
                }]
            ),
            "platform": platform,
            "notes": notes,
        }
        records.append(record)
        by_sample_id[sample_id] = record

    if observed == 0:
        raise DatasetIntakeError("observation inventory contains no records")
    records.sort(key=lambda record: record["sample_id"])
    return records


def write_manifest(
    records: Iterable[dict],
    output_path: str | Path,
    *,
    force: bool = False,
) -> Path:
    """Write a complete JSONL manifest without partial output."""
    path = Path(output_path)
    if path.exists() and not force:
        raise DatasetIntakeError(
            f"refusing to overwrite existing manifest: {path}; use force=True")
    rows = list(records)
    rendered = "".join(
        json.dumps(row, ensure_ascii=False, separators=(",", ":")) + "\n"
        for row in rows
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.tmp")
    temporary.write_text(rendered, encoding="utf-8")
    temporary.replace(path)
    return path


def validate_manifest(path: str | Path) -> tuple[dict, list[str]]:
    """Validate one dataset manifest and return a summary plus errors."""
    manifest_path = Path(path)
    errors: list[str] = []
    sample_ids: set[str] = set()
    source_splits: dict[str, str] = {}
    source_hashes: dict[str, str] = {}
    split_counts: Counter[str] = Counter()
    family_counts: Counter[str] = Counter()
    records = 0

    try:
        handle = manifest_path.open("r", encoding="utf-8")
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
            if (
                not isinstance(sample_id, str)
                or not sample_id
                or len(sample_id) > 160
            ):
                _error(
                    errors, line_number,
                    "sample_id must be a string containing 1..160 characters")
            elif sample_id in sample_ids:
                _error(errors, line_number, f"duplicate sample_id {sample_id!r}")
            else:
                sample_ids.add(sample_id)
            if (
                not isinstance(source_id, str)
                or not source_id
                or len(source_id) > 160
            ):
                _error(
                    errors, line_number,
                    "source_id must be a string containing 1..160 characters")
                source_id = None

            split = record["split"]
            if not isinstance(split, str) or split not in VALID_SPLITS:
                _error(errors, line_number, f"unsupported split {split!r}")
            else:
                split_counts[split] += 1
                if source_id:
                    previous_split = source_splits.setdefault(source_id, split)
                    if previous_split != split:
                        _error(
                            errors, line_number,
                            f"source {source_id!r} leaks across "
                            f"{previous_split!r} and {split!r}",
                        )

            family = record["content_family"]
            if not isinstance(family, str) or family not in VALID_FAMILIES:
                _error(errors, line_number, f"unsupported content_family {family!r}")
            else:
                family_counts[family] += 1

            source_hash = record["source_sha256"]
            output_hash = record["output_sha256"]
            if not isinstance(source_hash, str) or not SHA256.fullmatch(source_hash):
                _error(
                    errors, line_number,
                    "source_sha256 must be 64 lowercase hex characters")
            elif source_id:
                previous_hash = source_hashes.setdefault(source_id, source_hash)
                if previous_hash != source_hash:
                    _error(
                        errors, line_number,
                        f"source {source_id!r} has inconsistent hashes")
            if not isinstance(output_hash, str) or not SHA256.fullmatch(output_hash):
                _error(
                    errors, line_number,
                    "output_sha256 must be 64 lowercase hex characters")

            width, height = record["width"], record["height"]
            if (
                not isinstance(width, int)
                or isinstance(width, bool)
                or not isinstance(height, int)
                or isinstance(height, bool)
                or min(width, height) < 1
            ):
                _error(
                    errors, line_number,
                    "width and height must be positive integers")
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
                if (
                    not isinstance(license_info.get("kind"), str)
                    or license_info["kind"] not in VALID_LICENSES
                ):
                    _error(errors, line_number, "source_license.kind is unsupported")
                if not isinstance(license_info.get("redistribution_allowed"), bool):
                    _error(
                        errors, line_number,
                        "source_license.redistribution_allowed must be boolean",
                    )
                for field in ("license_name", "license_url", "consent_record"):
                    optional_value = license_info.get(field)
                    if optional_value is not None and not isinstance(optional_value, str):
                        _error(
                            errors, line_number,
                            f"source_license.{field} must be a string or null",
                        )

            operations = record["operations"]
            operation_names: set[str] = set()
            if not isinstance(operations, list):
                _error(errors, line_number, "operations must be an array")
            else:
                for operation_index, operation in enumerate(operations):
                    if (
                        not isinstance(operation, dict)
                        or not isinstance(operation.get("name"), str)
                        or not operation["name"]
                    ):
                        _error(
                            errors, line_number,
                            f"operation {operation_index} needs a non-empty name",
                        )
                        continue
                    operation_names.add(operation["name"])
                    unknown = sorted(operation.keys() - OPERATION_FIELDS)
                    if unknown:
                        _error(
                            errors, line_number,
                            f"operation {operation_index} has unknown fields: "
                            f"{', '.join(unknown)}",
                        )
                    parameters = operation.get("parameters")
                    if parameters is not None and not isinstance(parameters, dict):
                        _error(
                            errors, line_number,
                            f"operation {operation_index} parameters must be an object",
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
                            if (
                                not isinstance(software.get("name"), str)
                                or not software["name"]
                                or not isinstance(software.get("version"), str)
                                or not software["version"]
                            ):
                                _error(
                                    errors, line_number,
                                    f"operation {operation_index} software requires "
                                    "name and version",
                                )

            platform = record.get("platform")
            if (
                "platform_round_trip" in operation_names
                and not isinstance(platform, dict)
            ):
                _error(
                    errors, line_number,
                    "platform_round_trip requires platform metadata")
            if platform is not None and not isinstance(platform, dict):
                _error(errors, line_number, "platform must be an object or null")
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
                elif not isinstance(platform["name"], str):
                    _error(errors, line_number, "platform.name must be a string")
                else:
                    captured_at = platform["captured_at"]
                    if not isinstance(captured_at, str):
                        _error(
                            errors, line_number,
                            "platform.captured_at must be an ISO 8601 string",
                        )
                    else:
                        try:
                            parsed = datetime.fromisoformat(
                                captured_at.replace("Z", "+00:00"))
                        except ValueError:
                            parsed = None
                        if parsed is None or parsed.tzinfo is None:
                            _error(
                                errors, line_number,
                                "platform.captured_at must include an ISO 8601 timezone",
                            )
                for field in ("app_version", "os", "device"):
                    optional_value = platform.get(field)
                    if optional_value is not None and not isinstance(optional_value, str):
                        _error(
                            errors, line_number,
                            f"platform.{field} must be a string or null",
                        )

            notes = record.get("notes")
            if notes is not None and (
                not isinstance(notes, str) or len(notes) > 2000
            ):
                _error(
                    errors, line_number,
                    "notes must be a string of at most 2000 characters",
                )

    if records == 0:
        errors.append("manifest contains no records")

    summary = {
        "manifest": str(manifest_path),
        "records": records,
        "unique_sources": len(source_splits),
        "splits": dict(sorted(split_counts.items())),
        "content_families": dict(sorted(family_counts.items())),
        "valid": not errors,
        "error_count": len(errors),
    }
    return summary, errors
