"""Strict multi-content, multi-size holdout with out-of-template attacks."""
from __future__ import annotations

import io
import json
import time
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageOps

from repostshield.fingerprint import (
    ALGORITHM, _centered_projective_matrix, _projective_transform,
    embed_fingerprint, verify_fingerprint,
)

KEY = b"strict-holdout-key-32-byte-value01"
WRONG_KEY = b"strict-holdout-wrong-key-value02"
FAMILIES = ("gradient", "photo_noise", "flat_art", "line_art", "texture", "low_contrast")
SIZES = (128, 256, 384)
SEEDS_PER_CELL = 6
OUT = Path("strict_benchmark_output")


def content(family: str, size: int, seed: int) -> Image.Image:
    rng = np.random.default_rng(seed)
    y, x = np.mgrid[:size, :size]
    if family == "gradient":
        arr = np.stack([40+180*x/size, 50+160*y/size,
                        100+70*np.sin((x+y)/max(size/12, 1))], axis=-1)
        return Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8), "RGB")
    if family == "photo_noise":
        base = rng.normal(128, 45, (size, size, 3))
        base += 30*np.sin(x[..., None]/max(size/18, 1))
        return Image.fromarray(np.clip(base, 0, 255).astype(np.uint8), "RGB").filter(
            ImageFilter.GaussianBlur(max(size/512, .3)))
    if family == "flat_art":
        image = Image.new("RGB", (size, size), tuple(rng.integers(20, 235, 3)))
        draw = ImageDraw.Draw(image)
        for _ in range(18):
            x0, y0 = rng.integers(0, size, 2); x1, y1 = rng.integers(x0, size+1), rng.integers(y0, size+1)
            color = tuple(rng.integers(0, 256, 3))
            if rng.random() < .5: draw.rectangle((x0, y0, x1, y1), fill=color)
            else: draw.ellipse((x0, y0, x1, y1), fill=color)
        return image
    if family == "line_art":
        image = Image.new("RGB", (size, size), "white"); draw = ImageDraw.Draw(image)
        for _ in range(35):
            points = [tuple(rng.integers(0, size, 2)) for _ in range(3)]
            draw.line(points, fill=tuple(rng.integers(0, 100, 3)), width=max(1, size//128))
        return image
    if family == "texture":
        checker = ((x//max(2,size//32) + y//max(2,size//32)) % 2) * 110
        noise = rng.normal(0, 20, (size, size))
        return Image.fromarray(np.clip(np.stack([60+checker+noise, 180-checker+noise,
                                                 90+checker/2-noise], -1), 0, 255).astype(np.uint8))
    base = 105 + rng.normal(0, 3, (size, size, 3))
    base += 6*np.sin(x[..., None]/max(size/10, 1))
    return Image.fromarray(np.clip(base, 0, 255).astype(np.uint8), "RGB")


def codec(image, fmt, quality, **kwargs):
    stream = io.BytesIO(); image.save(stream, fmt, quality=quality, **kwargs)
    return Image.open(io.BytesIO(stream.getvalue())).convert("RGB")


def attack_set(image: Image.Image, seed: int):
    size = image.width; rng = np.random.default_rng(seed)
    jpeg60 = codec(image, "JPEG", 60, subsampling=2)
    resized_half = image.resize((max(32, size//2), max(32, size//2)), Image.Resampling.LANCZOS)
    resized_quarter = image.resize((max(32, size//4), max(32, size//4)), Image.Resampling.LANCZOS)
    center_margin = max(2, int(round(size*.10)))
    margins = [int(round(size*f)) for f in (.08, .03, .05, .09)]
    left, top, right, bottom = margins
    overlay = image.copy(); draw = ImageDraw.Draw(overlay)
    draw.rectangle((size*.2, size*.35, size*.8, size*.6), fill=(245, 245, 245))
    noisy = np.asarray(image, np.float32) + rng.normal(0, 4, (size, size, 3))
    return {
        "clean": image,
        "jpeg_q50": codec(image, "JPEG", 50, subsampling=2),
        "jpeg_q30": codec(image, "JPEG", 30, subsampling=2),
        "double_jpeg_60_35": codec(jpeg60, "JPEG", 35, subsampling=2),
        "webp_q50_then_jpeg75": codec(codec(image, "WEBP", 50), "JPEG", 75, subsampling=2),
        "avif_q45_then_jpeg75": codec(codec(image, "AVIF", 45), "JPEG", 75, subsampling=2),
        "resize_50pct": resized_half,
        "resize_25pct": resized_quarter,
        "crop_center_20pct": image.crop((center_margin, center_margin,
                                           size-center_margin, size-center_margin)).resize(
            (size, size), Image.Resampling.LANCZOS),
        "crop_asymmetric_unknown": image.crop((left, top, size-right, size-bottom)).resize(
            (size, size), Image.Resampling.LANCZOS),
        "rotate_4deg_between_templates": image.rotate(4, resample=Image.Resampling.BICUBIC),
        "rotate_7deg_outside_templates": image.rotate(7, resample=Image.Resampling.BICUBIC),
        "perspective_0_00075": _projective_transform(
            image, _centered_projective_matrix(size, size, .00075, 0)),
        "perspective_diag_0_0007": _projective_transform(
            image, _centered_projective_matrix(size, size, .0007, .0007)),
        "combined_resize_webp_jpeg": codec(codec(resized_half.resize(
            (size, size), Image.Resampling.BICUBIC), "WEBP", 55), "JPEG", 70, subsampling=2),
        "combined_rotate3_jpeg50": codec(image.rotate(
            3, resample=Image.Resampling.BICUBIC), "JPEG", 50, subsampling=2),
        "posterize_5bit": ImageOps.posterize(image, 5),
        "noise_sigma4": Image.fromarray(np.clip(noisy, 0, 255).astype(np.uint8)),
        "contrast_0_7": ImageEnhance.Contrast(image).enhance(.7),
        "opaque_overlay_25pct": overlay,
    }


def wilson(successes: int, total: int):
    if total == 0: return [0., 0.]
    z = 1.96; p = successes/total; denominator = 1+z*z/total
    center = (p+z*z/(2*total))/denominator
    half = z*np.sqrt(p*(1-p)/total+z*z/(4*total*total))/denominator
    return [float(center-half), float(center+half)]


def main():
    started = time.perf_counter(); records = []; negatives = []
    source_count = 0
    for family in FAMILIES:
        for size in SIZES:
            for offset in range(SEEDS_PER_CELL):
                seed = 1_100_000 + source_count
                original = content(family, size, seed)
                work_id = f"strict-{family}-{size}-{offset}"
                marked = embed_fingerprint(original, KEY, work_id)
                for attack, transformed in attack_set(marked, seed).items():
                    result = verify_fingerprint(transformed, KEY, work_id,
                                                original_size=(size, size), geometry_search=True)
                    records.append({"family": family, "size": size, "attack": attack,
                                    "detected": result.detected, "score": result.score,
                                    "carrier_score": result.carrier_score,
                                    "synchronization": result.synchronization,
                                    "candidates_tested": result.candidates_tested})
                for negative_image, negative_key, negative_id in (
                    (original, KEY, work_id), (marked, WRONG_KEY, work_id),
                    (marked, KEY, f"wrong-{work_id}")):
                    negatives.append(verify_fingerprint(
                        negative_image, negative_key, negative_id,
                        original_size=(size, size), geometry_search=True).detected)
                source_count += 1
                if source_count % 18 == 0:
                    print(f"strict holdout: {source_count}/{len(FAMILIES)*len(SIZES)*SEEDS_PER_CELL} sources", flush=True)

    by_attack = {}
    for attack in sorted({r["attack"] for r in records}):
        rows = [r for r in records if r["attack"] == attack]
        successes = sum(r["detected"] for r in rows)
        by_attack[attack] = {"samples": len(rows), "detection_rate": successes/len(rows),
                             "wilson_95": wilson(successes, len(rows)),
                             "mean_payload_score": float(np.mean([r["score"] for r in rows])),
                             "mean_carrier_score": float(np.mean([r["carrier_score"] for r in rows]))}
    by_family = {family: float(np.mean([r["detected"] for r in records if r["family"] == family]))
                 for family in FAMILIES}
    by_size = {str(size): float(np.mean([r["detected"] for r in records if r["size"] == size]))
               for size in SIZES}
    report = {
        "protocol": {"content_families": FAMILIES, "sizes": SIZES,
                     "seeds_per_family_size": SEEDS_PER_CELL, "sources": source_count,
                     "positive_samples": len(records), "negative_controls": len(negatives),
                     "geometry_search": True, "strength": 28,
                     "algorithm": ALGORITHM, "repetitions": 20},
        "per_attack": by_attack, "aggregate_by_family": by_family,
        "aggregate_by_size": by_size,
        "negative_control_fpr": float(np.mean(negatives)),
        "elapsed_seconds": time.perf_counter()-started,
        "failures": [r for r in records if not r["detected"]],
        "warning": "Generated-content holdout; not a replacement for real creator/platform data.",
    }
    OUT.mkdir(exist_ok=True)
    (OUT/"report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps({"protocol": report["protocol"], "per_attack": by_attack,
                      "by_family": by_family, "by_size": by_size,
                      "negative_control_fpr": report["negative_control_fpr"],
                      "elapsed_seconds": report["elapsed_seconds"]}, indent=2))


if __name__ == "__main__": main()
