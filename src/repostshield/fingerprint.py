"""Keyed, blind DCT fingerprint.

The verifier needs the secret fingerprint key and work ID, but not the original
image. This is an experimental robustness primitive, not cryptographic DRM.
"""
from __future__ import annotations

import hashlib
import hmac
from dataclasses import dataclass

import numpy as np
from PIL import Image, ImageOps
from scipy.fft import dctn, idctn

ALGORITHM = "rs-dct-qim-v2"
PAYLOAD_BITS = 48
MAX_IMAGE_PIXELS = 40_000_000
POSITION_SETS = {
    "rs-dct-qim-v1": ((1, 2), (2, 1), (2, 2), (1, 3), (3, 1), (2, 3), (3, 2)),
    "rs-dct-qim-v2": ((0, 1), (1, 0), (1, 1), (0, 2), (2, 0)),
}
POSITIONS = POSITION_SETS[ALGORITHM]


@dataclass(frozen=True)
class FingerprintResult:
    detected: bool
    score: float
    carrier_score: float
    confidence: float
    matched_payload_bits: float
    total_payload_bits: int
    matched_carriers: int
    total_carriers: int
    threshold: float
    carrier_threshold: float
    candidates_tested: int
    synchronization: str
    algorithm: str = ALGORITHM


def _key_bytes(key: bytes | str) -> bytes:
    value = key.encode("utf-8") if isinstance(key, str) else bytes(key)
    if len(value) < 16:
        raise ValueError("fingerprint key must contain at least 16 bytes")
    return value


def _positions(algorithm: str):
    try:
        return POSITION_SETS[algorithm]
    except KeyError as exc:
        raise ValueError(f"unsupported fingerprint algorithm: {algorithm}") from exc


def _normalize_rgb(image: Image.Image) -> Image.Image:
    """Apply EXIF orientation and flatten transparency onto a white matte."""
    if image.width < 1 or image.height < 1 or image.width * image.height > MAX_IMAGE_PIXELS:
        raise ValueError(f"image must contain 1..{MAX_IMAGE_PIXELS} pixels")
    normalized = ImageOps.exif_transpose(image)
    has_alpha = "A" in normalized.getbands()
    has_palette_transparency = normalized.mode == "P" and "transparency" in normalized.info
    if has_alpha or has_palette_transparency:
        rgba = normalized.convert("RGBA")
        matte = Image.new("RGBA", rgba.size, (255, 255, 255, 255))
        return Image.alpha_composite(matte, rgba).convert("RGB")
    return normalized.convert("RGB")


def _payload(key: bytes, work_id: str) -> np.ndarray:
    digest = hmac.new(key, b"payload\0" + work_id.encode("utf-8"), hashlib.sha256).digest()
    return np.unpackbits(np.frombuffer(digest[: PAYLOAD_BITS // 8], dtype=np.uint8))


def fingerprint_id(key: bytes | str, work_id: str) -> str:
    key_b = _key_bytes(key)
    return hmac.new(key_b, b"id\0" + work_id.encode("utf-8"), hashlib.sha256).hexdigest()[:24]


def _carriers(key: bytes, work_id: str, block_count: int, repetitions: int,
              position_count: int):
    count = PAYLOAD_BITS * repetitions
    if block_count < count:
        repetitions = block_count // PAYLOAD_BITS
        count = PAYLOAD_BITS * repetitions
    if repetitions < 2:
        raise ValueError("image is too small; use at least 128x128 pixels")
    seed_material = hmac.new(
        key, b"carriers\0" + work_id.encode("utf-8"), hashlib.sha256).digest()[:16]
    rng = np.random.default_rng(int.from_bytes(seed_material, "big"))
    blocks = rng.choice(block_count, size=count, replace=False)
    positions = rng.integers(0, position_count, size=count)
    bits = np.tile(np.arange(PAYLOAD_BITS), repetitions)
    rng.shuffle(bits)
    return blocks, positions, bits


def _nearest_parity(value: float, parity: int) -> int:
    center = int(np.rint(value))
    candidates = [q for q in range(center - 2, center + 3) if q % 2 == parity]
    return min(candidates, key=lambda q: abs(value - q))


def _luma_blocks(image: Image.Image):
    rgb = _normalize_rgb(image)
    ycbcr = np.asarray(rgb.convert("YCbCr"), dtype=np.float32)
    height = ycbcr.shape[0] // 8 * 8
    width = ycbcr.shape[1] // 8 * 8
    if height < 16 or width < 16:
        raise ValueError("image is too small")
    y = ycbcr[:height, :width, 0] - 128.0
    blocks = y.reshape(height // 8, 8, width // 8, 8).transpose(0, 2, 1, 3)
    return rgb, ycbcr, blocks, height, width


def _centered_projective_matrix(width: int, height: int, gx: float, gy: float) -> np.ndarray:
    """Return a centered output-to-input homography for Pillow transforms."""
    cx, cy = (width - 1) / 2.0, (height - 1) / 2.0
    to_origin = np.array([[1., 0., -cx], [0., 1., -cy], [0., 0., 1.]])
    perspective = np.array([[1., 0., 0.], [0., 1., 0.], [gx, gy, 1.]])
    from_origin = np.array([[1., 0., cx], [0., 1., cy], [0., 0., 1.]])
    matrix = from_origin @ perspective @ to_origin
    return matrix / matrix[2, 2]


def _projective_transform(image: Image.Image, matrix: np.ndarray) -> Image.Image:
    matrix = np.asarray(matrix, dtype=float) / float(matrix[2, 2])
    coefficients = tuple(matrix.flatten()[:8])
    return image.transform(
        image.size, Image.Transform.PERSPECTIVE, coefficients,
        resample=Image.Resampling.BICUBIC, fillcolor=(128, 128, 128))


def embed_fingerprint(
    image: Image.Image,
    key: bytes | str,
    work_id: str,
    *,
    strength: float = 28.0,
    repetitions: int = 20,
    algorithm: str = ALGORITHM,
) -> Image.Image:
    """Return an RGB copy containing a keyed QIM fingerprint."""
    if not work_id:
        raise ValueError("work_id must not be empty")
    if not np.isfinite(strength) or not 8 <= strength <= 64:
        raise ValueError("strength must be between 8 and 64")
    if not isinstance(repetitions, int) or repetitions < 2:
        raise ValueError("repetitions must be an integer of at least 2")
    key_b = _key_bytes(key)
    positions = _positions(algorithm)
    rgb, ycbcr, blocks, height, width = _luma_blocks(image)
    coefficients = dctn(blocks, axes=(-2, -1), norm="ortho")
    flat = coefficients.reshape(-1, 8, 8)
    block_ids, position_ids, bit_ids = _carriers(
        key_b, work_id, len(flat), repetitions, len(positions))
    payload = _payload(key_b, work_id)
    for block_id, position_id, bit_id in zip(block_ids, position_ids, bit_ids):
        u, v = positions[int(position_id)]
        value = float(flat[int(block_id), u, v]) / strength
        flat[int(block_id), u, v] = _nearest_parity(value, int(payload[int(bit_id)])) * strength
    restored = idctn(coefficients, axes=(-2, -1), norm="ortho")
    restored_y = restored.transpose(0, 2, 1, 3).reshape(height, width) + 128.0
    ycbcr[:height, :width, 0] = np.clip(restored_y, 0, 255)
    marked = Image.fromarray(np.rint(ycbcr).astype(np.uint8), "YCbCr").convert("RGB")
    if marked.size != rgb.size:
        raise AssertionError("fingerprint operation changed image dimensions")
    return marked


def _score_candidate(candidate, key_b, work_id, strength, repetitions, payload,
                     positions):
    _, _, blocks, _, _ = _luma_blocks(candidate)
    coefficients = dctn(blocks, axes=(-2, -1), norm="ortho").reshape(-1, 8, 8)
    block_ids, position_ids, bit_ids = _carriers(
        key_b, work_id, len(coefficients), repetitions, len(positions))
    matches = 0
    bit_matches = np.zeros(PAYLOAD_BITS, dtype=np.int32)
    bit_totals = np.zeros(PAYLOAD_BITS, dtype=np.int32)
    for block_id, position_id, bit_id in zip(block_ids, position_ids, bit_ids):
        u, v = positions[int(position_id)]
        observed = int(np.rint(coefficients[int(block_id), u, v] / strength)) % 2
        matched = observed == int(payload[int(bit_id)])
        matches += matched
        bit_matches[int(bit_id)] += matched
        bit_totals[int(bit_id)] += 1
    fractions = bit_matches / np.maximum(bit_totals, 1)
    bit_score = float(np.mean(np.where(fractions > .5, 1.0,
                                      np.where(fractions < .5, 0.0, .5))))
    return bit_score, float(matches / len(block_ids)), int(matches), len(block_ids)


def _geometry_candidates(image):
    width, height = image.size
    for angle in (-5.0, -3.0, -2.0, -1.0, 1.0, 2.0, 3.0, 5.0):
        yield f"rotate:{angle:g}", image.rotate(
            angle, resample=Image.Resampling.BICUBIC, expand=False)
    projective_templates = (
        (-.0005, 0.), (.0005, 0.), (0., -.0005), (0., .0005),
        (-.00035, -.00035), (-.00035, .00035),
        (.00035, -.00035), (.00035, .00035),
    )
    for gx, gy in projective_templates:
        attack_matrix = _centered_projective_matrix(width, height, gx, gy)
        yield f"projective:{gx:g},{gy:g}", _projective_transform(
            image, np.linalg.inv(attack_matrix))
    for margin_fraction in (.03125, .0625):
        mx = max(1, int(round(width * margin_fraction)))
        my = max(1, int(round(height * margin_fraction)))
        inner = image.resize((width - 2*mx, height - 2*my), Image.Resampling.LANCZOS)
        restored = Image.new("RGB", (width, height), (128, 128, 128))
        restored.paste(inner, (mx, my))
        yield f"crop:center:{margin_fraction:g}", restored
    for fraction in (.03125, .0625):
        dx = max(1, int(round(width * fraction)))
        dy = max(1, int(round(height * fraction)))
        crop_hypotheses = (
            (dx, 0, 0, 0), (0, 0, dx, 0), (0, dy, 0, 0), (0, 0, 0, dy),
            (dx, dy, 0, 0), (0, dy, dx, 0),
            (dx, 0, 0, dy), (0, 0, dx, dy),
        )
        for left, top, right, bottom in crop_hypotheses:
            inner = image.resize((width-left-right, height-top-bottom), Image.Resampling.LANCZOS)
            restored = Image.new("RGB", (width, height), (128, 128, 128))
            restored.paste(inner, (left, top))
            yield f"crop:{left},{top},{right},{bottom}", restored


def verify_fingerprint(
    image: Image.Image,
    key: bytes | str,
    work_id: str,
    *,
    strength: float = 28.0,
    repetitions: int = 20,
    algorithm: str = ALGORITHM,
    threshold: float | None = None,
    carrier_threshold: float | None = None,
    original_size: tuple[int, int] | None = None,
    geometry_search: bool = False,
) -> FingerprintResult:
    """Verify a fingerprint, optionally normalizing to the claimed original size."""
    if not work_id:
        raise ValueError("work_id must not be empty")
    if not np.isfinite(strength) or not 8 <= strength <= 64:
        raise ValueError("strength must be between 8 and 64")
    if not isinstance(repetitions, int) or repetitions < 2:
        raise ValueError("repetitions must be an integer of at least 2")
    if threshold is None:
        threshold = 0.80 if geometry_search else 0.75
    if carrier_threshold is None:
        carrier_threshold = 0.72 if geometry_search else 0.68
    if not 0 <= threshold <= 1 or not 0 <= carrier_threshold <= 1:
        raise ValueError("thresholds must be between 0 and 1")
    image = _normalize_rgb(image)
    if original_size and image.size != original_size:
        if (len(original_size) != 2 or min(original_size) < 16
                or int(original_size[0]) * int(original_size[1]) > MAX_IMAGE_PIXELS):
            raise ValueError(
                f"original_size must contain two dimensions totaling at most {MAX_IMAGE_PIXELS} pixels")
        image = image.resize(original_size, Image.Resampling.LANCZOS)
    key_b = _key_bytes(key)
    positions = _positions(algorithm)
    payload = _payload(key_b, work_id)
    score, carrier_score, matches, total = _score_candidate(
        image, key_b, work_id, strength, repetitions, payload, positions)
    best = (score, carrier_score, matches, total, "identity")
    best_relative_score = max(score / max(threshold, np.finfo(float).eps),
                              carrier_score / max(carrier_threshold, np.finfo(float).eps))
    candidates_tested = 1
    # Common clean/codec-only paths return before constructing expensive
    # transforms. Geometry search is a fallback, not the default cost.
    if geometry_search and not (score >= threshold or carrier_score >= carrier_threshold):
        for label, candidate in _geometry_candidates(image):
            candidate_result = _score_candidate(
                candidate, key_b, work_id, strength, repetitions, payload, positions)
            candidates_tested += 1
            candidate_relative_score = max(
                candidate_result[0] / max(threshold, np.finfo(float).eps),
                candidate_result[1] / max(carrier_threshold, np.finfo(float).eps),
            )
            if candidate_relative_score > best_relative_score:
                best = (*candidate_result, label)
                best_relative_score = candidate_relative_score
            if (candidate_result[0] >= threshold
                    or candidate_result[1] >= carrier_threshold):
                best = (*candidate_result, label)
                break
        score, carrier_score, matches, total, synchronization = best
    else:
        synchronization = "identity"
    return FingerprintResult(
        detected=score >= threshold or carrier_score >= carrier_threshold,
        score=score, carrier_score=carrier_score,
        confidence=float(np.clip((score - .5) * 2, 0, 1)),
        matched_payload_bits=float(score * PAYLOAD_BITS), total_payload_bits=PAYLOAD_BITS,
        matched_carriers=int(matches), total_carriers=total, threshold=threshold,
        carrier_threshold=carrier_threshold,
        candidates_tested=candidates_tested, synchronization=synchronization,
        algorithm=algorithm,
    )
