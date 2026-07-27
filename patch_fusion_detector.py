"""Patch-level residual/DCT baseline for JPEG history detection.

This is deliberately dependency-light.  It tests the modelling idea that a
future CNN would use, without claiming that synthetic JPEG histories transfer
to real platforms.  Splits are always by source scene and all three histories
for a scene share the same final JPEG settings.
"""
from __future__ import annotations

import io
import json
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter
from scipy.fft import dctn
from sklearn.ensemble import ExtraTreesClassifier
from sklearn.metrics import accuracy_score, confusion_matrix, roc_auc_score

SIZE = 128
PATCH = 32
LABELS = ("single", "double_aligned", "double_nonaligned")
OUT = Path("patch_fusion_output")


def scene(seed: int) -> Image.Image:
    rng = np.random.default_rng(seed)
    y, x = np.mgrid[:SIZE, :SIZE]
    kind = seed % 4
    if kind == 0:
        base = np.stack([110 + 70*np.sin(x/13), 125 + 55*np.cos(y/17),
                         130 + 50*np.sin((x+y)/21)], axis=-1)
    elif kind == 1:
        base = np.full((SIZE, SIZE, 3), rng.integers(70, 190, 3), np.float32)
        base += rng.normal(0, 28, base.shape)
    elif kind == 2:
        checker = ((x//rng.integers(5, 15) + y//rng.integers(5, 15)) % 2) * 90
        base = np.stack([70+checker, 150-checker/2, 90+checker/2], axis=-1)
    else:
        radial = np.sqrt((x-rng.integers(20,108))**2 + (y-rng.integers(20,108))**2)
        base = np.stack([180-radial, 80+radial, 140+30*np.sin(radial/5)], axis=-1)
    im = Image.fromarray(np.clip(base, 0, 255).astype(np.uint8), "RGB")
    draw = ImageDraw.Draw(im)
    for _ in range(8):
        x0, y0 = rng.integers(0, 105, 2); w, h = rng.integers(8, 40, 2)
        draw.rectangle((x0, y0, x0+w, y0+h), outline=tuple(rng.integers(0,256,3)), width=2)
    if rng.random() < .5:
        im = im.filter(ImageFilter.GaussianBlur(float(rng.uniform(.2, .9))))
    return im


def enc(im: Image.Image, q: int, subsampling: int) -> bytes:
    f = io.BytesIO(); im.save(f, "JPEG", quality=q, subsampling=subsampling, optimize=False)
    return f.getvalue()


def dec(data: bytes) -> Image.Image:
    return Image.open(io.BytesIO(data)).convert("RGB")


def histories(seed: int, stress: bool = False) -> list[bytes]:
    rng = np.random.default_rng(seed + 991)
    im = scene(seed)
    q2 = int(rng.integers(58 if stress else 65, 93))
    sub2 = int(rng.choice([0, 1, 2]))
    single = enc(im, q2, sub2)
    if stress:
        # Include same/near quality, a known hard case.
        q1 = int(np.clip(q2 + rng.integers(-2, 3), 55, 96))
    else:
        choices = [q for q in range(70, 97) if abs(q-q2) >= 4]
        q1 = int(rng.choice(choices))
    first = dec(enc(im, q1, int(rng.choice([0, 1, 2]))))
    aligned = enc(first, q2, sub2)
    shift = int(rng.integers(1, 8))
    shifted = first.crop((shift, shift, SIZE, SIZE)).resize((SIZE, SIZE), Image.Resampling.LANCZOS)
    if stress and rng.random() < .5:
        shifted = shifted.resize((114, 114), Image.Resampling.LANCZOS).resize((SIZE, SIZE), Image.Resampling.LANCZOS)
    return [single, aligned, enc(shifted, q2, sub2)]


def patch_features(data: bytes) -> np.ndarray:
    opened = Image.open(io.BytesIO(data))
    q = np.asarray(opened.quantization.get(0, [1]*64), np.float32) / 255.
    y = np.asarray(opened.convert("YCbCr"), np.float32)[..., 0]
    rows = []
    for top in range(0, SIZE-PATCH+1, PATCH//2):
        for left in range(0, SIZE-PATCH+1, PATCH//2):
            p = y[top:top+PATCH, left:left+PATCH]
            lap = -4*p[1:-1,1:-1]+p[:-2,1:-1]+p[2:,1:-1]+p[1:-1,:-2]+p[1:-1,2:]
            residual = [lap.mean(), lap.std(), *np.quantile(np.abs(lap), [.25,.5,.75,.9,.99])]
            blocks = (p-128).reshape(4,8,4,8).transpose(0,2,1,3)
            c = dctn(blocks, axes=(-2,-1), norm="ortho")
            dct = []
            for u,v in ((0,1),(1,0),(1,1),(0,2),(2,0),(2,1)):
                z = np.rint(c[...,u,v] / max(q.reshape(8,8)[u,v]*255, 1)).ravel()
                dct += [np.mean(z==0), np.mean(np.abs(z)), np.mean(np.abs(z)%2==0)]
            rows.append(np.asarray([*residual, *dct, *q], np.float32))
    return np.stack(rows)


def dataset(seeds: range, stress: bool = False):
    x, y, groups = [], [], []
    for seed in seeds:
        for label, data in enumerate(histories(seed, stress)):
            f = patch_features(data); x.append(f); y.extend([label]*len(f)); groups.extend([seed]*len(f))
    return np.concatenate(x), np.asarray(y), np.asarray(groups)


def summarize(features: np.ndarray) -> np.ndarray:
    """Preserve patch variability while returning one source-safe image row."""
    return np.concatenate([
        np.mean(features, axis=0), np.std(features, axis=0),
        np.quantile(features, .25, axis=0), np.quantile(features, .75, axis=0),
    ]).astype(np.float32)


def image_dataset(seeds: range, stress: bool = False):
    rows, labels = [], []
    for seed in seeds:
        for label, data in enumerate(histories(seed, stress)):
            rows.append(summarize(patch_features(data))); labels.append(label)
    return np.stack(rows), np.asarray(labels)


def image_scores(model, seeds: range, stress: bool = False):
    truth, score = [], []
    for seed in seeds:
        for label, data in enumerate(histories(seed, stress)):
            # Robust aggregation: textureless/misleading patches should not dominate.
            prob = model.predict_proba(patch_features(data))
            score.append(np.median(prob, axis=0)); truth.append(label)
    return np.asarray(truth), np.asarray(score)


def evaluate(truth, score):
    pred = score.argmax(1)
    binary_truth = truth != 0
    binary_score = 1-score[:,0]
    return {
        "accuracy": float(accuracy_score(truth, pred)),
        "confusion_matrix": confusion_matrix(truth, pred).tolist(),
        "recompression_auc": float(roc_auc_score(binary_truth, binary_score)),
        "fpr_tpr": {str(t): {
            "fpr": float(np.mean(binary_score[~binary_truth] >= t)),
            "tpr": float(np.mean(binary_score[binary_truth] >= t)),
        } for t in (.7,.8,.85,.9)},
    }


def main():
    train_x, train_y, _ = dataset(range(10_000, 10_180))
    model = ExtraTreesClassifier(n_estimators=360, min_samples_leaf=4,
        max_features="sqrt", class_weight="balanced", n_jobs=-1, random_state=20260715)
    model.fit(train_x, train_y)
    normal = evaluate(*image_scores(model, range(20_000,20_060)))
    stress = evaluate(*image_scores(model, range(30_000,30_060), stress=True))

    image_x, image_y = image_dataset(range(10_000, 10_240))
    fusion = ExtraTreesClassifier(n_estimators=480, min_samples_leaf=2,
        max_features="sqrt", class_weight="balanced", n_jobs=-1, random_state=20260716)
    fusion.fit(image_x, image_y)
    nx, ny = image_dataset(range(20_000,20_060))
    sx, sy = image_dataset(range(30_000,30_060), stress=True)
    fusion_normal = evaluate(ny, fusion.predict_proba(nx))
    fusion_stress = evaluate(sy, fusion.predict_proba(sx))
    result = {"model":"patch residual + local DCT ExtraTrees", "train_source_scenes":240,
              "feature_count":int(train_x.shape[1]), "patches_per_image":49,
              "patch_vote":{"in_distribution":normal, "stress_same_quality_and_rescale":stress},
              "image_distribution_fusion":{"summary_feature_count":int(image_x.shape[1]),
                  "in_distribution":fusion_normal, "stress_same_quality_and_rescale":fusion_stress},
              "warning":"Synthetic Pillow JPEG results are feasibility evidence, not deployment accuracy."}
    OUT.mkdir(exist_ok=True)
    (OUT/"report.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps(result, indent=2))


if __name__ == "__main__": main()
