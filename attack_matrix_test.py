"""Attack-matrix evaluation with an unseen final JPEG encoder.

Compares JPEG-only training with format/geometry augmentation.  ImageMagick is
reserved for every final test encoding and never appears in training.
"""
from __future__ import annotations

import io
import json
from pathlib import Path

import numpy as np
from PIL import Image, ImageFilter
from sklearn.ensemble import ExtraTreesClassifier

from cross_encoder_test import imagemagick_jpeg
from patch_fusion_detector import SIZE, dec, enc, evaluate, patch_features, scene, summarize

PIPELINES = ("none", "webp", "avif", "screenshot")


def roundtrip(image: Image.Image, pipeline: str) -> Image.Image:
    if pipeline == "none":
        return image
    if pipeline in {"webp", "avif"}:
        stream = io.BytesIO()
        image.save(stream, pipeline.upper(), quality=78)
        return Image.open(io.BytesIO(stream.getvalue())).convert("RGB")
    if pipeline == "screenshot":
        # Approximate a display/capture path without pretending it is a real OS.
        scaled = image.resize((109, 109), Image.Resampling.LANCZOS)
        scaled = scaled.resize((SIZE, SIZE), Image.Resampling.BICUBIC)
        scaled = scaled.filter(ImageFilter.GaussianBlur(.25))
        stream = io.BytesIO(); scaled.save(stream, "PNG", optimize=False)
        return Image.open(io.BytesIO(stream.getvalue())).convert("RGB")
    raise ValueError(pipeline)


def histories(seed: int, pipeline: str, final_encoder: str) -> list[bytes]:
    rng = np.random.default_rng(seed + 4201)
    original = scene(seed)
    q2 = int(rng.integers(58, 93))
    q1 = int(np.clip(q2 + rng.integers(-2, 3), 55, 96))
    sub = int(rng.choice([0, 1, 2]))

    def final(image: Image.Image) -> bytes:
        return enc(image, q2, sub) if final_encoder == "pillow" else imagemagick_jpeg(image, q2)

    single = final(roundtrip(original, pipeline))
    first = dec(enc(original, q1, int(rng.choice([0, 1, 2]))))
    aligned = final(roundtrip(first, pipeline))
    shift = int(rng.integers(1, 8))
    shifted = first.crop((shift, shift, SIZE, SIZE)).resize((SIZE, SIZE), Image.Resampling.LANCZOS)
    nonaligned = final(roundtrip(shifted, pipeline))
    return [single, aligned, nonaligned]


def rows(seeds: range, pipelines, final_encoder: str):
    x, y, names = [], [], []
    for index, seed in enumerate(seeds):
        pipeline = pipelines[index % len(pipelines)]
        for label, data in enumerate(histories(seed, pipeline, final_encoder)):
            x.append(summarize(patch_features(data))); y.append(label); names.append(pipeline)
    return np.stack(x), np.asarray(y), np.asarray(names)


def rows_all_pipelines(seeds: range, pipelines, final_encoder: str):
    """Apply every transformation to every source; avoid source/pipeline confounding."""
    x, y, names = [], [], []
    for seed in seeds:
        for pipeline in pipelines:
            for label, data in enumerate(histories(seed, pipeline, final_encoder)):
                x.append(summarize(patch_features(data))); y.append(label); names.append(pipeline)
    return np.stack(x), np.asarray(y), np.asarray(names)


def model(x, y, seed):
    return ExtraTreesClassifier(
        n_estimators=480, min_samples_leaf=2, max_features="sqrt",
        class_weight="balanced", n_jobs=-1, random_state=seed,
    ).fit(x, y)


def test_matrix(classifier):
    result = {}
    all_y, all_score = [], []
    for offset, pipeline in enumerate(PIPELINES):
        x, y, _ = rows(range(50_000 + offset*1_000, 50_060 + offset*1_000),
                       [pipeline], "imagemagick")
        score = classifier.predict_proba(x)
        result[pipeline] = evaluate(y, score)
        all_y.append(y); all_score.append(score)
    result["macro_all_pipelines"] = evaluate(np.concatenate(all_y), np.concatenate(all_score))
    return result


def main():
    # Equal number of source scenes; only the transformation diversity changes.
    base_x, base_y, _ = rows(range(10_000, 10_240), ["none"], "pillow")
    aug_x, aug_y, _ = rows_all_pipelines(range(10_000, 10_240), PIPELINES, "pillow")
    baseline = model(base_x, base_y, 20260717)
    augmented = model(aug_x, aug_y, 20260718)
    baseline_result = test_matrix(baseline)
    augmented_result = test_matrix(augmented)
    result = {
        "train_final_encoder": "Pillow only",
        "test_final_encoder": "ImageMagick only (held out)",
        "train_source_scenes_per_model": 240,
        "augmented_variants_per_source": len(PIPELINES),
        "test_source_scenes_per_pipeline": 60,
        "jpeg_only_training": baseline_result,
        "mixed_transform_training": augmented_result,
        "auc_delta_macro": float(
            augmented_result["macro_all_pipelines"]["recompression_auc"]
            - baseline_result["macro_all_pipelines"]["recompression_auc"]),
        "warning": "Screenshot is simulated; real OS/platform captures are still required.",
    }
    out = Path("attack_matrix_output"); out.mkdir(exist_ok=True)
    (out/"report.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
