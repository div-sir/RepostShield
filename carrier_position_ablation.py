"""Ablate carrier frequency sets and repetition counts on diverse content."""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np

import repostshield.fingerprint as fp
from strict_generality_benchmark import FAMILIES, SIZES, content, codec

KEY = b"carrier-ablation-key-32-byte-0001"
SETS = {
    "legacy_mid": ((1,2),(2,1),(2,2),(1,3),(3,1),(2,3),(3,2)),
    "low_mid": ((0,1),(1,0),(1,1),(0,2),(2,0),(1,2),(2,1),(2,2)),
    "low_only": ((0,1),(1,0),(1,1),(0,2),(2,0)),
}


def attacks(image):
    size = image.width
    return {
        "jpeg_q30": codec(image, "JPEG", 30, subsampling=2),
        "webp50_jpeg75": codec(codec(image, "WEBP", 50), "JPEG", 75, subsampling=2),
        "avif45_jpeg75": codec(codec(image, "AVIF", 45), "JPEG", 75, subsampling=2),
        "resize50": image.resize((max(32,size//2), max(32,size//2))),
    }


def psnr(a, b):
    mse = float(np.mean((np.asarray(a,np.float32)-np.asarray(b,np.float32))**2))
    return float(10*np.log10(255**2/max(mse, 1e-12)))


def main():
    added_algorithms = []
    report = {}
    try:
        for set_name, positions in SETS.items():
            algorithm = f"ablation-{set_name}"
            fp.POSITION_SETS[algorithm] = positions; added_algorithms.append(algorithm)
            for repetitions in (12, 20):
                key = f"{set_name}_r{repetitions}"; records = []; quality = []
                index = 0
                for family in FAMILIES:
                    for size in SIZES:
                        for offset in range(3):
                            original = content(family, size, 1_300_000+index)
                            work_id = f"ablation-{index}"
                            marked = fp.embed_fingerprint(original, KEY, work_id,
                                                          repetitions=repetitions,
                                                          algorithm=algorithm)
                            quality.append(psnr(original, marked))
                            for attack, transformed in attacks(marked).items():
                                result = fp.verify_fingerprint(
                                    transformed, KEY, work_id, repetitions=repetitions,
                                    algorithm=algorithm, original_size=(size,size),
                                    geometry_search=False)
                                records.append((family, size, attack, result.detected))
                            index += 1
                report[key] = {
                    "positions": positions, "repetitions": repetitions,
                    "psnr_mean": float(np.mean(quality)), "psnr_min": float(np.min(quality)),
                    "overall_detection": float(np.mean([r[3] for r in records])),
                    "per_attack": {attack: float(np.mean([r[3] for r in records if r[2]==attack]))
                                   for attack in sorted({r[2] for r in records})},
                    "line_art_detection": float(np.mean([r[3] for r in records if r[0]=="line_art"])),
                }
                print(f"{key} complete", flush=True)
    finally:
        for algorithm in added_algorithms:
            fp.POSITION_SETS.pop(algorithm, None)
    out = Path("strict_benchmark_output"); out.mkdir(exist_ok=True)
    (out/"carrier_ablation.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__": main()
