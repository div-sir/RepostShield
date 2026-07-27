"""Hold out the final JPEG encoder to expose encoder-specific overfitting."""
from __future__ import annotations

import io
import json
import subprocess
from pathlib import Path

import numpy as np
from PIL import Image
from sklearn.ensemble import ExtraTreesClassifier

from patch_fusion_detector import (
    SIZE, dec, enc, evaluate, image_dataset, patch_features, scene, summarize,
)


def imagemagick_jpeg(image: Image.Image, quality: int) -> bytes:
    source = io.BytesIO()
    image.save(source, "PNG")
    process = subprocess.run(
        ["convert", "png:-", "-strip", "-sampling-factor", "4:2:0",
         "-quality", str(quality), "jpeg:-"],
        input=source.getvalue(), stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        check=True,
    )
    return process.stdout


def external_histories(seed: int) -> list[bytes]:
    rng = np.random.default_rng(seed + 1771)
    original = scene(seed)
    q2 = int(rng.integers(58, 93))
    # Crucially, all final files use an encoder absent from training.
    single = imagemagick_jpeg(original, q2)
    q1 = int(np.clip(q2 + rng.integers(-2, 3), 55, 96))
    first = dec(enc(original, q1, int(rng.choice([0, 1, 2]))))
    aligned = imagemagick_jpeg(first, q2)
    shift = int(rng.integers(1, 8))
    shifted = first.crop((shift, shift, SIZE, SIZE)).resize(
        (SIZE, SIZE), Image.Resampling.LANCZOS)
    return [single, aligned, imagemagick_jpeg(shifted, q2)]


def external_dataset(seeds: range):
    rows, labels = [], []
    for seed in seeds:
        for label, data in enumerate(external_histories(seed)):
            rows.append(summarize(patch_features(data)))
            labels.append(label)
    return np.stack(rows), np.asarray(labels)


def main() -> None:
    train_x, train_y = image_dataset(range(10_000, 10_240))
    model = ExtraTreesClassifier(
        n_estimators=480, min_samples_leaf=2, max_features="sqrt",
        class_weight="balanced", n_jobs=-1, random_state=20260716,
    ).fit(train_x, train_y)
    test_x, test_y = external_dataset(range(40_000, 40_060))
    result = {
        "protocol": "train Pillow final JPEG; test ImageMagick final JPEG",
        "source_grouped": True,
        "same_or_near_quality": True,
        **evaluate(test_y, model.predict_proba(test_x)),
        "interpretation": "Measures final-encoder transfer, not platform accuracy.",
    }
    out = Path("cross_encoder_output")
    out.mkdir(exist_ok=True)
    (out / "report.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
