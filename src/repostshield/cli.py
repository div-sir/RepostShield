from __future__ import annotations

import argparse
import base64
import json
import os
import secrets
from pathlib import Path

from PIL import Image, ImageOps

from .dataset import (
    DatasetIntakeError, build_intake_manifest, build_roundtrip_manifest,
    validate_manifest, write_manifest,
)
from .fingerprint import (
    ALGORITHM, MAX_IMAGE_PIXELS, embed_fingerprint, fingerprint_id,
    verify_fingerprint,
)
from .provenance import (
    create_claim, generate_signing_key, sha256_file, sign_claim, validate_claim,
    verify_signed_claim,
)


def _fingerprint_key(path: str | Path) -> bytes:
    raw = Path(path).read_text(encoding="utf-8").strip()
    try:
        value = base64.b64decode(raw, validate=True)
    except ValueError as exc:
        raise SystemExit(f"invalid base64 fingerprint key: {exc}") from exc
    if len(value) < 16:
        raise SystemExit("fingerprint key is too short")
    return value


def _save_image(image: Image.Image, output: Path, quality: int) -> None:
    suffix = output.suffix.lower()
    if not 1 <= quality <= 100:
        raise SystemExit("quality must be between 1 and 100")
    if suffix in {".jpg", ".jpeg"}:
        image.save(output, "JPEG", quality=quality, subsampling=0, optimize=False)
    elif suffix == ".webp":
        image.save(output, "WEBP", quality=quality)
    elif suffix == ".avif":
        image.save(output, "AVIF", quality=quality)
    elif suffix == ".png":
        image.save(output)
    else:
        raise SystemExit("output must use .png, .jpg, .jpeg, .webp, or .avif")


def _open_static(path: str | Path) -> Image.Image:
    with Image.open(path) as image:
        if getattr(image, "n_frames", 1) != 1:
            raise SystemExit("animated or multi-frame images are not supported")
        if image.width * image.height > MAX_IMAGE_PIXELS:
            raise SystemExit(f"image exceeds the {MAX_IMAGE_PIXELS}-pixel safety limit")
        image.load()
        return ImageOps.exif_transpose(image).copy()


def _refuse_overwrite(paths, force: bool) -> None:
    existing = [str(Path(path)) for path in paths
                if path is not None and Path(path).exists()]
    if existing and not force:
        raise SystemExit(f"refusing to overwrite existing file(s): {', '.join(existing)}; use --force")


def _require_distinct(paths) -> None:
    materialized = [Path(path).resolve() for path in paths if path is not None]
    if len(materialized) != len(set(materialized)):
        raise SystemExit("input and output paths must all be distinct")


def _emit(data: dict, output_path: str | None = None) -> None:
    rendered = json.dumps(data, ensure_ascii=False, indent=2)
    if output_path:
        path = Path(output_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(rendered + "\n", encoding="utf-8")
    print(rendered)


def _read_envelope(path: str | Path) -> dict:
    try:
        value = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise SystemExit(f"could not read claim JSON: {exc}") from exc
    if not isinstance(value, dict):
        raise SystemExit("claim envelope must be a JSON object")
    return value


def keygen(args) -> int:
    prefix = Path(args.out)
    prefix.parent.mkdir(parents=True, exist_ok=True)
    fingerprint_path = Path(f"{prefix}.fingerprint.key")
    private_path = Path(f"{prefix}.private.pem")
    public_path = Path(f"{prefix}.public.pem")
    _refuse_overwrite((fingerprint_path, private_path, public_path), args.force)
    fingerprint_path.write_text(base64.b64encode(secrets.token_bytes(32)).decode("ascii") + "\n")
    private, public = generate_signing_key()
    private_path.write_bytes(private); public_path.write_bytes(public)
    try:
        os.chmod(fingerprint_path, 0o600); os.chmod(private_path, 0o600)
    except OSError:
        pass
    _emit({"fingerprint_key": str(fingerprint_path), "private_key": str(private_path),
           "public_key": str(public_path)})
    return 0


def protect(args) -> int:
    output = Path(args.output); output.parent.mkdir(parents=True, exist_ok=True)
    claim_path = Path(args.claim or f"{output}.repost.json")
    claim_path.parent.mkdir(parents=True, exist_ok=True)
    _require_distinct((args.input, args.fingerprint_key, args.signing_key,
                       output, claim_path, args.json_output))
    _refuse_overwrite((output, claim_path, args.json_output), args.force)
    key = _fingerprint_key(args.fingerprint_key)
    source = _open_static(args.input)
    protected = embed_fingerprint(source, key, args.work_id,
                                  strength=args.strength, repetitions=args.repetitions)
    _save_image(protected, output, args.quality)
    # The signed claim describes the actual serialized protected artifact.
    serialized = _open_static(output)
    claim = create_claim(
        work_id=args.work_id, creator=args.creator, title=args.title, rights=args.rights,
        width=serialized.width, height=serialized.height,
        fingerprint_id=fingerprint_id(key, args.work_id), protected_sha256=sha256_file(output),
        fingerprint_strength=args.strength, fingerprint_repetitions=args.repetitions,
        fingerprint_algorithm=ALGORITHM,
    )
    envelope = sign_claim(claim, Path(args.signing_key).read_bytes())
    claim_path.write_text(json.dumps(envelope, ensure_ascii=False, indent=2), encoding="utf-8")
    check = verify_fingerprint(serialized, key, args.work_id, strength=args.strength,
                               repetitions=args.repetitions)
    _emit({"image": str(output), "claim": str(claim_path),
           "post_save_fingerprint_score": check.score,
           "post_save_fingerprint_carrier_score": check.carrier_score,
           "post_save_detected": check.detected}, args.json_output)
    return 0 if check.detected else 2


def verify(args) -> int:
    _require_distinct((args.image, args.claim, args.fingerprint_key, args.json_output))
    _refuse_overwrite((args.json_output,), args.force)
    key = _fingerprint_key(args.fingerprint_key)
    envelope = _read_envelope(args.claim)
    signature_valid = verify_signed_claim(envelope)
    if not signature_valid:
        output = {
            "verified": False,
            "claim_signature_valid": False,
            "fingerprint_checked": False,
            "warning": "Pixel verification was skipped because the claim signature is invalid.",
        }
        _emit(output, args.json_output)
        return 1
    claim = envelope.get("claim", {})
    if not validate_claim(claim):
        raise SystemExit("signed claim fields are invalid or unsupported")
    fp = claim.get("fingerprint", {})
    image_info = claim.get("image", {})
    try:
        work_id = claim["work_id"]
        width, height = int(image_info["width"]), int(image_info["height"])
        strength = float(fp.get("strength", 28))
        repetitions = int(fp.get("repetitions", 20))
        algorithm = fp.get("algorithm", "rs-dct-qim-v1")
    except (KeyError, TypeError, ValueError) as exc:
        raise SystemExit(f"signed claim has invalid fingerprint/image fields: {exc}") from exc
    expected_id = fingerprint_id(key, work_id)
    image = _open_static(args.image)
    result = verify_fingerprint(
        image, key, work_id, strength=strength, repetitions=repetitions,
        algorithm=algorithm, threshold=args.threshold,
        carrier_threshold=args.carrier_threshold,
        original_size=(width, height),
        geometry_search=args.geometry_search,
    )
    exact_hash = image_info.get("protected_sha256") == sha256_file(args.image)
    output = {
        "claim_signature_valid": signature_valid,
        "fingerprint_checked": True,
        "fingerprint_id_matches_key": fp.get("id") == expected_id,
        "fingerprint_detected": result.detected,
        "fingerprint_score": result.score,
        "fingerprint_carrier_score": result.carrier_score,
        "fingerprint_confidence": result.confidence,
        "synchronization": result.synchronization,
        "candidates_tested": result.candidates_tested,
        "exact_protected_file_match": exact_hash,
        "work_id": claim.get("work_id"), "creator": claim.get("creator"),
    }
    output["verified"] = bool(output["claim_signature_valid"]
                              and output["fingerprint_id_matches_key"]
                              and output["fingerprint_detected"])
    _emit(output, args.json_output)
    return 0 if output["verified"] else 1


def verify_claim(args) -> int:
    _require_distinct((args.claim, args.json_output))
    _refuse_overwrite((args.json_output,), args.force)
    envelope = _read_envelope(args.claim)
    claim = envelope.get("claim", {})
    signature = envelope.get("signature", {})
    claim = claim if isinstance(claim, dict) else {}
    signature = signature if isinstance(signature, dict) else {}
    structure_valid = validate_claim(claim)
    output = {
        "claim_signature_valid": verify_signed_claim(envelope),
        "claim_structure_valid": structure_valid,
        "schema": claim.get("schema"), "work_id": claim.get("work_id"),
        "creator": claim.get("creator"), "title": claim.get("title"),
        "rights": claim.get("rights"), "issued_at": claim.get("issued_at"),
        "signer_public_key": signature.get("public_key"),
        "warning": "Signature validity does not by itself establish the signer's real-world identity.",
    }
    _emit(output, args.json_output)
    return 0 if output["claim_signature_valid"] and structure_valid else 1


def dataset_intake(args) -> int:
    _require_distinct((args.inventory, args.output, args.json_output))
    _refuse_overwrite((args.output, args.json_output), args.force)
    try:
        records = build_intake_manifest(
            args.inventory,
            split_seed=args.split_seed,
            ratios={
                "train": args.train_ratio,
                "calibration": args.calibration_ratio,
                "holdout": args.holdout_ratio,
            },
            reserved_paths=(args.output, args.json_output),
        )
        write_manifest(records, args.output, force=args.force)
    except DatasetIntakeError as exc:
        raise SystemExit(str(exc)) from exc
    summary, errors = validate_manifest(args.output)
    output = {"manifest": str(args.output), **summary, "errors": errors}
    _emit(output, args.json_output)
    return 0 if not errors else 1


def dataset_validate(args) -> int:
    _require_distinct((args.manifest, args.json_output))
    _refuse_overwrite((args.json_output,), args.force)
    summary, errors = validate_manifest(args.manifest)
    _emit({**summary, "errors": errors}, args.json_output)
    return 0 if not errors else 1


def dataset_observe(args) -> int:
    _require_distinct((
        args.manifest,
        args.observations,
        args.output,
        args.json_output,
    ))
    _refuse_overwrite((args.output, args.json_output), args.force)
    try:
        records = build_roundtrip_manifest(
            args.manifest,
            args.observations,
            reserved_paths=(
                args.manifest,
                args.observations,
                args.output,
                args.json_output,
            ),
        )
        write_manifest(records, args.output, force=args.force)
    except DatasetIntakeError as exc:
        raise SystemExit(str(exc)) from exc
    summary, errors = validate_manifest(args.output)
    output = {
        "manifest": str(args.output),
        "base_manifest": str(args.manifest),
        **summary,
        "errors": errors,
    }
    _emit(output, args.json_output)
    return 0 if not errors else 1


def parser() -> argparse.ArgumentParser:
    root = argparse.ArgumentParser(prog="repostshield")
    commands = root.add_subparsers(dest="command", required=True)
    p = commands.add_parser("keygen", help="generate fingerprint and Ed25519 keys")
    p.add_argument("--out", required=True, help="output key prefix")
    p.add_argument("--force", action="store_true"); p.set_defaults(func=keygen)
    p = commands.add_parser("protect", help="embed a fingerprint and sign a sidecar claim")
    p.add_argument("input"); p.add_argument("output")
    p.add_argument("--fingerprint-key", required=True); p.add_argument("--signing-key", required=True)
    p.add_argument("--work-id", required=True); p.add_argument("--creator", required=True)
    p.add_argument("--title", default=""); p.add_argument("--rights", default="All rights reserved")
    p.add_argument("--claim"); p.add_argument("--quality", type=int, default=95)
    p.add_argument("--strength", type=float, default=28.0); p.add_argument("--repetitions", type=int, default=20)
    p.add_argument("--json-output"); p.add_argument("--force", action="store_true")
    p.set_defaults(func=protect)
    p = commands.add_parser("verify", help="verify a signed claim and embedded fingerprint")
    p.add_argument("image"); p.add_argument("claim"); p.add_argument("--fingerprint-key", required=True)
    p.add_argument("--threshold", type=float,
                   help="default: 0.75, or 0.80 with --geometry-search")
    p.add_argument("--carrier-threshold", type=float,
                   help="default: 0.68, or 0.72 with --geometry-search")
    p.set_defaults(func=verify)
    p.add_argument("--geometry-search", action="store_true",
                   help="search bounded rotations, crops, and mild perspective")
    p.add_argument("--json-output")
    p.add_argument("--force", action="store_true",
                   help="permit overwriting --json-output only")
    p = commands.add_parser("verify-claim", help="verify only the public sidecar signature")
    p.add_argument("claim"); p.add_argument("--json-output")
    p.add_argument("--force", action="store_true",
                   help="permit overwriting --json-output only")
    p.set_defaults(func=verify_claim)
    p = commands.add_parser(
        "dataset-intake",
        help="build a sanitized manifest from a private JSONL source inventory",
    )
    p.add_argument("inventory")
    p.add_argument("output")
    p.add_argument(
        "--split-seed",
        required=True,
        help="fixed preregistered seed for opaque IDs and deterministic splits",
    )
    p.add_argument("--train-ratio", type=float, default=0.70)
    p.add_argument("--calibration-ratio", type=float, default=0.15)
    p.add_argument("--holdout-ratio", type=float, default=0.15)
    p.add_argument("--json-output")
    p.add_argument("--force", action="store_true")
    p.set_defaults(func=dataset_intake)
    p = commands.add_parser(
        "dataset-observe",
        help="append sanitized platform round-trip observations to a manifest",
    )
    p.add_argument("manifest", help="validated base JSONL manifest")
    p.add_argument(
        "observations",
        help="private JSONL inventory of downloaded or captured images",
    )
    p.add_argument("output", help="new combined JSONL manifest")
    p.add_argument("--json-output")
    p.add_argument("--force", action="store_true")
    p.set_defaults(func=dataset_observe)
    p = commands.add_parser(
        "dataset-validate",
        help="validate a dataset JSONL manifest and summarize its strata",
    )
    p.add_argument("manifest")
    p.add_argument("--json-output")
    p.add_argument(
        "--force", action="store_true",
        help="permit overwriting --json-output only",
    )
    p.set_defaults(func=dataset_validate)
    return root


def main(argv=None) -> int:
    args = parser().parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
