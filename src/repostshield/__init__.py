"""RepostShield: experimental image provenance and fingerprinting."""

from .fingerprint import FingerprintResult, embed_fingerprint, fingerprint_id, verify_fingerprint
from .provenance import (
    create_claim, generate_signing_key, sign_claim, validate_claim,
    verify_signed_claim,
)

__all__ = [
    "FingerprintResult", "embed_fingerprint", "fingerprint_id", "verify_fingerprint",
    "create_claim", "generate_signing_key", "sign_claim", "validate_claim",
    "verify_signed_claim",
]
__version__ = "0.1.0a4"
