"""Large negative-control calibration for geometry-search verification."""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np

from fingerprint_attack_benchmark import KEY, WRONG_KEY, SIZE
from patch_fusion_detector import scene
from repostshield.fingerprint import ALGORITHM, embed_fingerprint, verify_fingerprint


def main():
    controls = {"unmarked_correct_key": [], "marked_wrong_key": [], "marked_wrong_work_id": []}
    carrier_controls = {name: [] for name in controls}
    decisions = {name: [] for name in controls}
    for offset in range(500):
        original = scene(900_000 + offset).resize((SIZE, SIZE))
        work_id = f"calibration-{offset}"
        marked = embed_fingerprint(original, KEY, work_id)
        results = {
            "unmarked_correct_key": verify_fingerprint(original, KEY, work_id, geometry_search=True),
            "marked_wrong_key": verify_fingerprint(marked, WRONG_KEY, work_id, geometry_search=True),
            "marked_wrong_work_id": verify_fingerprint(
                marked, KEY, f"wrong-{work_id}", geometry_search=True),
        }
        for name, result in results.items():
            controls[name].append(result.score)
            carrier_controls[name].append(result.carrier_score)
            decisions[name].append(result.detected)
        if (offset + 1) % 100 == 0:
            print(f"negative calibration: {offset+1}/500 sources", flush=True)
    all_scores = np.concatenate([np.asarray(v) for v in controls.values()])
    all_carrier_scores = np.concatenate([np.asarray(v) for v in carrier_controls.values()])
    thresholds = (.70, .75, .80, .825, .85, .875, .90, .925, .95)
    report = {
        "sources": 500, "negative_controls": int(len(all_scores)),
        "geometry_search": True, "strength": 28.0,
        "algorithm": ALGORITHM, "repetitions": 20,
        "score_quantiles": {str(q): float(np.quantile(all_scores, q))
                            for q in (.9, .95, .975, .99, .995, .999)},
        "fpr_by_threshold": {str(t): float(np.mean(all_scores >= t)) for t in thresholds},
        "carrier_score_quantiles": {str(q): float(np.quantile(all_carrier_scores, q))
                                    for q in (.95, .99, .995, .999)},
        "decision_fpr_default_hybrid": float(np.mean(np.concatenate(
            [np.asarray(v) for v in decisions.values()]))),
        "control_fpr_default_hybrid": {name: float(np.mean(values))
                                       for name, values in decisions.items()},
        "max_negative_score": float(all_scores.max()),
        "max_negative_carrier_score": float(all_carrier_scores.max()),
    }
    out = Path("fingerprint_benchmark_output"); out.mkdir(exist_ok=True)
    (out/"false_positive_calibration.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__": main()
