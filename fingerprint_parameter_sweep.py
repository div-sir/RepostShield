"""Choose a defensible QIM strength before changing the synchronizer."""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np

from fingerprint_attack_benchmark import KEY, WRONG_KEY, SIZE, attacks, psnr
from patch_fusion_detector import scene
from repostshield.fingerprint import ALGORITHM, embed_fingerprint, verify_fingerprint


def main():
    strengths = (16.0, 20.0, 24.0, 28.0, 32.0)
    results = {}
    for strength in strengths:
        psnrs, webp, jpeg65, false_scores = [], [], [], []
        for offset in range(60):
            original = scene(800_000 + offset).resize((SIZE, SIZE))
            work_id = f"sweep-{offset}"
            marked = embed_fingerprint(original, KEY, work_id, strength=strength)
            variants = attacks(marked)
            psnrs.append(psnr(original, marked))
            webp.append(verify_fingerprint(variants["webp_q75_then_jpeg85"], KEY, work_id,
                                           strength=strength, original_size=(SIZE, SIZE)).score)
            jpeg65.append(verify_fingerprint(variants["jpeg_q65"], KEY, work_id,
                                             strength=strength).score)
            false_scores.extend([
                verify_fingerprint(original, KEY, work_id, strength=strength).score,
                verify_fingerprint(marked, WRONG_KEY, work_id, strength=strength).score,
            ])
        webp = np.asarray(webp); jpeg65 = np.asarray(jpeg65); false_scores = np.asarray(false_scores)
        results[str(strength)] = {
            "psnr_mean_db": float(np.mean(psnrs)), "psnr_min_db": float(np.min(psnrs)),
            "webp_score_mean": float(webp.mean()),
            "webp_detection_at_0_75": float(np.mean(webp >= .75)),
            "jpeg65_detection_at_0_75": float(np.mean(jpeg65 >= .75)),
            "negative_fpr_at_0_75": float(np.mean(false_scores >= .75)),
            "negative_score_99pct": float(np.quantile(false_scores, .99)),
        }
        print(f"strength {strength:g} complete", flush=True)
    report = {
        "protocol": {"algorithm": ALGORITHM, "repetitions": 20, "sources": 60,
                     "direct_threshold": .75, "image_size": [SIZE, SIZE]},
        "results": results,
    }
    out = Path("fingerprint_benchmark_output"); out.mkdir(exist_ok=True)
    (out/"strength_sweep.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__": main()
