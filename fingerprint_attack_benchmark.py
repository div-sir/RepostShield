"""Repeated robustness benchmark for the active keyed fingerprint."""
from __future__ import annotations

import io
import json
from pathlib import Path

import numpy as np
from PIL import Image, ImageEnhance, ImageFilter
from sklearn.metrics import roc_auc_score

from patch_fusion_detector import scene
from repostshield.fingerprint import (
    ALGORITHM, _centered_projective_matrix, _projective_transform,
    embed_fingerprint, verify_fingerprint,
)

OUT = Path("fingerprint_benchmark_output")
KEY = b"benchmark-key-32-bytes-long-0001"
WRONG_KEY = b"benchmark-wrong-key-32bytes-002"
SIZE = 256


def codec(image, fmt, quality, **kwargs):
    stream = io.BytesIO(); image.save(stream, fmt, quality=quality, **kwargs)
    return Image.open(io.BytesIO(stream.getvalue())).convert("RGB")


def attacks(image):
    jpeg85 = codec(image, "JPEG", 85, subsampling=2)
    return {
        "clean": image,
        "jpeg_q85": jpeg85,
        "jpeg_q65": codec(image, "JPEG", 65, subsampling=2),
        "double_jpeg_85_70": codec(jpeg85, "JPEG", 70, subsampling=2),
        "webp_q75_then_jpeg85": codec(codec(image, "WEBP", 75), "JPEG", 85, subsampling=2),
        "avif_q70_then_jpeg85": codec(codec(image, "AVIF", 70), "JPEG", 85, subsampling=2),
        "resize_75pct": image.resize((192, 192), Image.Resampling.LANCZOS),
        "screenshot_like": image.resize((218, 218), Image.Resampling.LANCZOS).resize(
            (SIZE, SIZE), Image.Resampling.BICUBIC),
        "crop_6pct_and_restore": image.crop((8, 8, SIZE-8, SIZE-8)).resize(
            (SIZE, SIZE), Image.Resampling.LANCZOS),
        "crop_left_6pct_and_restore": image.crop((16, 0, SIZE, SIZE)).resize(
            (SIZE, SIZE), Image.Resampling.LANCZOS),
        "crop_top_left_3pct_and_restore": image.crop((8, 8, SIZE, SIZE)).resize(
            (SIZE, SIZE), Image.Resampling.LANCZOS),
        "rotate_1deg": image.rotate(1.0, resample=Image.Resampling.BICUBIC, expand=False),
        "rotate_3deg": image.rotate(3.0, resample=Image.Resampling.BICUBIC, expand=False),
        "perspective_horizontal": _projective_transform(
            image, _centered_projective_matrix(SIZE, SIZE, .0005, 0)),
        "perspective_diagonal": _projective_transform(
            image, _centered_projective_matrix(SIZE, SIZE, .00035, .00035)),
        "blur_0_6": image.filter(ImageFilter.GaussianBlur(.6)),
        "contrast_1_15": ImageEnhance.Contrast(image).enhance(1.15),
    }


def psnr(a, b):
    x = np.asarray(a, np.float32); y = np.asarray(b, np.float32)
    mse = float(np.mean((x-y)**2))
    return float("inf") if mse == 0 else float(10*np.log10(255**2/mse))


def main():
    cohorts = 3; per_cohort = 50
    names = None
    cohort_reports = []
    all_positive_scores, all_negative_scores, negative_detections = [], [], []
    distortion = []
    for cohort in range(cohorts):
        scores = {}; detections = {}
        for offset in range(per_cohort):
            seed = 600_000 + cohort*10_000 + offset
            original = scene(seed).resize((SIZE, SIZE), Image.Resampling.LANCZOS)
            work_id = f"benchmark-{cohort}-{offset}"
            marked = embed_fingerprint(original, KEY, work_id)
            distortion.append(psnr(original, marked))
            variants = attacks(marked); names = tuple(variants)
            for name, attacked in variants.items():
                result = verify_fingerprint(attacked, KEY, work_id, original_size=(SIZE, SIZE),
                                            geometry_search=True)
                scores.setdefault(name, []).append(result.score)
                detections.setdefault(name, []).append(result.detected)
                all_positive_scores.append(result.score)
            # Two independent negative controls per source.
            negative_a = verify_fingerprint(original, KEY, work_id, geometry_search=True)
            negative_b = verify_fingerprint(marked, WRONG_KEY, work_id, geometry_search=True)
            all_negative_scores.extend([negative_a.score, negative_b.score])
            negative_detections.extend([negative_a.detected, negative_b.detected])
        cohort_reports.append({name: {
            "detection_rate_at_threshold": float(np.mean(detections[name])),
            "mean_score": float(np.mean(values)), "min_score": float(np.min(values)),
        } for name, values in scores.items()})
        print(f"cohort {cohort+1}/{cohorts} complete", flush=True)

    summary = {}
    for name in names:
        rates = np.asarray([c[name]["detection_rate_at_threshold"] for c in cohort_reports])
        means = np.asarray([c[name]["mean_score"] for c in cohort_reports])
        summary[name] = {
            "detection_rate_mean": float(rates.mean()),
            "detection_rate_min_cohort": float(rates.min()),
            "detection_rate_max_cohort": float(rates.max()),
            "score_mean": float(means.mean()), "score_cohort_std": float(means.std(ddof=1)),
        }
    positives = np.asarray(all_positive_scores); negatives = np.asarray(all_negative_scores)
    report = {
        "protocol": {"cohorts": cohorts, "sources_per_cohort": per_cohort,
                     "positive_attack_samples": int(len(positives)),
                     "negative_controls": int(len(negatives)),
                     "bit_threshold": .80, "carrier_threshold": .72,
                     "geometry_search": True, "strength": 28.0,
                     "algorithm": ALGORITHM, "repetitions": 20},
        "visual_quality": {"psnr_mean_db": float(np.mean(distortion)),
                           "psnr_min_db": float(np.min(distortion))},
        "per_attack": summary,
        "cohorts": cohort_reports,
        "overall_roc_auc_all_attacks_vs_controls": float(roc_auc_score(
            np.r_[np.ones(len(positives)), np.zeros(len(negatives))],
            np.r_[positives, negatives])),
        "false_positive_rate_at_threshold": float(np.mean(negative_detections)),
        "limitations": ["Synthetic images", "Resize verification knows original dimensions",
                        "No social-platform or real screenshot samples"],
    }
    OUT.mkdir(exist_ok=True)
    (OUT/"report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps({"visual_quality": report["visual_quality"],
                      "per_attack": summary,
                      "auc": report["overall_roc_auc_all_attacks_vs_controls"],
                      "fpr": report["false_positive_rate_at_threshold"]}, indent=2))


if __name__ == "__main__": main()
