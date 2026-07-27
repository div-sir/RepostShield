"""RepostShield: experimental image provenance and fingerprinting."""

__version__ = "0.1.0a5.dev0"

from .dataset import (
    DatasetIntakeError, assign_source_split, build_intake_manifest,
    build_roundtrip_manifest, opaque_source_id, validate_manifest,
    write_manifest,
)
from .fingerprint import FingerprintResult, embed_fingerprint, fingerprint_id, verify_fingerprint
from .provenance import (
    create_claim, generate_signing_key, sign_claim, validate_claim,
    verify_signed_claim,
)

__all__ = [
    "DatasetIntakeError", "assign_source_split", "build_intake_manifest",
    "build_roundtrip_manifest", "opaque_source_id", "validate_manifest",
    "write_manifest",
    "FingerprintResult", "embed_fingerprint", "fingerprint_id", "verify_fingerprint",
    "create_claim", "generate_signing_key", "sign_claim", "validate_claim",
    "verify_signed_claim",
]
