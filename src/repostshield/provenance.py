"""Small signed sidecar claims using Ed25519 and canonical JSON."""
from __future__ import annotations

import base64
import binascii
import hashlib
import json
import math
from datetime import datetime, timezone
from pathlib import Path

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey
from cryptography.exceptions import InvalidSignature

from .fingerprint import ALGORITHM, MAX_IMAGE_PIXELS, POSITION_SETS

SCHEMA = "https://repostshield.dev/schema/claim/v1"


def _canonical(value: dict) -> bytes:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")


def generate_signing_key() -> tuple[bytes, bytes]:
    private = Ed25519PrivateKey.generate()
    private_pem = private.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption())
    public_pem = private.public_key().public_bytes(
        serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo)
    return private_pem, public_pem


def validate_claim(claim: object) -> bool:
    """Return whether a claim has safe, supported v1 schema fields."""
    try:
        if not isinstance(claim, dict) or claim.get("schema") != SCHEMA:
            return False
        if not isinstance(claim.get("work_id"), str) or not claim["work_id"]:
            return False
        if not isinstance(claim.get("creator"), str) or not claim["creator"]:
            return False
        if not all(isinstance(claim.get(name), str)
                   for name in ("title", "rights", "issued_at")):
            return False
        image = claim["image"]
        fingerprint = claim["fingerprint"]
        if not isinstance(image, dict) or not isinstance(fingerprint, dict):
            return False
        width, height = image["width"], image["height"]
        if (not isinstance(width, int) or not isinstance(height, int)
                or min(width, height) < 1 or width * height > MAX_IMAGE_PIXELS):
            return False
        protected_hash = image.get("protected_sha256")
        if protected_hash is not None and (
                not isinstance(protected_hash, str)
                or len(protected_hash) != 64
                or any(character not in "0123456789abcdef" for character in protected_hash.lower())):
            return False
        algorithm = fingerprint.get("algorithm", "rs-dct-qim-v1")
        strength = fingerprint["strength"]
        repetitions = fingerprint["repetitions"]
        if algorithm not in POSITION_SETS:
            return False
        if (not isinstance(fingerprint.get("id"), str) or not fingerprint["id"]
                or not isinstance(strength, (int, float)) or not math.isfinite(strength)
                or not 8 <= strength <= 64
                or not isinstance(repetitions, int) or repetitions < 2):
            return False
        return True
    except (KeyError, TypeError, ValueError, OverflowError):
        return False


def create_claim(*, work_id: str, creator: str, title: str = "",
                 rights: str = "All rights reserved", width: int, height: int,
                 fingerprint_id: str, protected_sha256: str | None = None,
                 fingerprint_strength: float = 28.0,
                 fingerprint_repetitions: int = 20,
                 fingerprint_algorithm: str = ALGORITHM) -> dict:
    if not work_id or not creator:
        raise ValueError("work_id and creator must not be empty")
    if width < 1 or height < 1:
        raise ValueError("image dimensions must be positive")
    if not fingerprint_id:
        raise ValueError("fingerprint_id must not be empty")
    claim = {
        "schema": SCHEMA,
        "work_id": work_id,
        "title": title,
        "creator": creator,
        "rights": rights,
        "issued_at": datetime.now(timezone.utc).isoformat(),
        "image": {"width": width, "height": height, "protected_sha256": protected_sha256},
        "fingerprint": {
            "algorithm": fingerprint_algorithm, "id": fingerprint_id,
            "strength": fingerprint_strength, "repetitions": fingerprint_repetitions,
        },
    }
    if not validate_claim(claim):
        raise ValueError("claim fields are invalid or unsupported")
    return claim


def sign_claim(claim: dict, private_pem: bytes) -> dict:
    key = serialization.load_pem_private_key(private_pem, password=None)
    if not isinstance(key, Ed25519PrivateKey):
        raise TypeError("an Ed25519 private key is required")
    signature = key.sign(_canonical(claim))
    public_raw = key.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
    return {
        "claim": claim,
        "signature": {
            "algorithm": "Ed25519",
            "public_key": base64.b64encode(public_raw).decode("ascii"),
            "value": base64.b64encode(signature).decode("ascii"),
        },
    }


def verify_signed_claim(envelope: dict) -> bool:
    try:
        signature = envelope["signature"]
        if signature["algorithm"] != "Ed25519":
            return False
        public = Ed25519PublicKey.from_public_bytes(base64.b64decode(signature["public_key"], validate=True))
        public.verify(base64.b64decode(signature["value"], validate=True), _canonical(envelope["claim"]))
        return True
    except (KeyError, TypeError, ValueError, binascii.Error, InvalidSignature):
        return False


def sha256_file(path: str | Path) -> str:
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()
