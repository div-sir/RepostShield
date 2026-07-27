"""Small reproducible CPU latency benchmark for verification modes."""
from __future__ import annotations

import json
import platform
import time
from pathlib import Path

import numpy as np
from PIL import Image

from fingerprint_attack_benchmark import KEY, SIZE
from patch_fusion_detector import scene
from repostshield.fingerprint import ALGORITHM, embed_fingerprint, verify_fingerprint


def stats(values):
    values = np.asarray(values)
    return {
        "mean_ms": float(values.mean() * 1000),
        "median_ms": float(np.median(values) * 1000),
        "p95_ms": float(np.quantile(values, .95) * 1000),
    }


def main():
    samples = []
    for offset in range(30):
        original = scene(950_000 + offset).resize((SIZE, SIZE))
        work_id = f"performance-{offset}"
        samples.append((embed_fingerprint(original, KEY, work_id), work_id))
    modes = {}
    for geometry in (False, True):
        elapsed = []
        for image, work_id in samples:
            start = time.perf_counter()
            result = verify_fingerprint(image, KEY, work_id, geometry_search=geometry)
            elapsed.append(time.perf_counter() - start)
            assert result.detected
        modes["geometry_search" if geometry else "direct"] = stats(elapsed)
    elapsed = []
    for image, work_id in samples:
        attacked = image.rotate(3.0, resample=Image.Resampling.BICUBIC, expand=False)
        start = time.perf_counter()
        result = verify_fingerprint(attacked, KEY, work_id, geometry_search=True)
        elapsed.append(time.perf_counter() - start)
        assert result.detected and result.candidates_tested > 1
    modes["geometry_fallback_rotate_3deg"] = stats(elapsed)
    report = {
        "samples": len(samples), "image_size": [SIZE, SIZE],
        "algorithm": ALGORITHM, "strength": 28.0, "repetitions": 20,
        "direct_thresholds": {"payload": .75, "carrier": .68},
        "geometry_thresholds": {"payload": .80, "carrier": .72},
        "python": platform.python_version(), "platform": platform.platform(),
        "modes": modes,
        "warning": "Latency depends strongly on CPU, image size, and BLAS/SciPy build.",
    }
    out = Path("fingerprint_benchmark_output"); out.mkdir(exist_ok=True)
    (out/"performance.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__": main()
