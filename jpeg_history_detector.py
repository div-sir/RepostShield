from __future__ import annotations

import io
import json
import pickle
from pathlib import Path

import numpy as np
from PIL import Image, ImageFilter
from scipy.fft import dctn
from sklearn.ensemble import ExtraTreesClassifier
from sklearn.metrics import classification_report, confusion_matrix


SIZE = 128
POSITIONS = ((0, 1), (1, 0), (1, 1), (0, 2), (2, 0), (1, 2), (2, 1), (2, 2))
LABELS = ("single", "double_aligned", "double_nonaligned")
OUT = Path("jpeg_history_output")


def make_scene(seed: int) -> Image.Image:
    rng = np.random.default_rng(seed)
    y, x = np.mgrid[:SIZE, :SIZE]
    rgb = np.stack(
        [
            122 + 42 * np.sin(x / rng.uniform(8, 28)) + 18 * np.cos(y / rng.uniform(7, 25)),
            128 + 35 * np.cos((x + y) / rng.uniform(11, 31)) + 21 * np.sin(y / rng.uniform(6, 22)),
            134 + 39 * np.sin((x - y) / rng.uniform(13, 37)) + 17 * np.cos(x / rng.uniform(5, 19)),
        ],
        axis=-1,
    )
    noise = rng.normal(0, rng.uniform(8, 24), rgb.shape)
    image = Image.fromarray(np.clip(rgb + noise, 0, 255).astype(np.uint8), "RGB")
    if rng.random() < 0.65:
        image = image.filter(ImageFilter.GaussianBlur(float(rng.uniform(0.2, 1.1))))
    return image


def encode(image: Image.Image, quality: int) -> bytes:
    stream = io.BytesIO()
    image.save(stream, "JPEG", quality=quality, subsampling=2, optimize=False)
    return stream.getvalue()


def decode(data: bytes) -> Image.Image:
    return Image.open(io.BytesIO(data)).convert("RGB")


def make_sample(seed: int, label: str) -> tuple[bytes, dict[str, int | str]]:
    rng = np.random.default_rng(seed)
    image = make_scene(seed)
    q2 = int(rng.integers(62, 91))
    if label == "single":
        return encode(image, q2), {"label": label, "q2": q2}

    choices = [q for q in range(72, 96) if abs(q - q2) >= 4]
    q1 = int(rng.choice(choices))
    first = decode(encode(image, q1))
    if label == "double_nonaligned":
        shift = int(rng.integers(1, 8))
        first = first.crop((shift, shift, SIZE, SIZE)).resize((SIZE, SIZE), Image.Resampling.LANCZOS)
    return encode(first, q2), {"label": label, "q1": q1, "q2": q2}


def coefficient_features(data: bytes) -> np.ndarray:
    opened = Image.open(io.BytesIO(data))
    quantization = opened.quantization
    qtable = np.asarray(quantization.get(0, [1] * 64), dtype=np.float32).reshape(8, 8)
    y = np.asarray(opened.convert("YCbCr"), dtype=np.float32)[..., 0] - 128.0
    height = y.shape[0] // 8 * 8
    width = y.shape[1] // 8 * 8
    blocks = y[:height, :width].reshape(height // 8, 8, width // 8, 8).transpose(0, 2, 1, 3)
    coeff = dctn(blocks, axes=(-2, -1), norm="ortho")

    features: list[float] = []
    for u, v in POSITIONS:
        values = np.rint(coeff[..., u, v] / max(float(qtable[u, v]), 1.0)).astype(np.int32).ravel()
        clipped = np.clip(values, -12, 12)
        histogram = np.bincount(clipped + 12, minlength=25).astype(np.float32)
        histogram /= max(float(histogram.sum()), 1.0)
        features.extend(histogram.tolist())
        nonzero = values[values != 0]
        features.extend(
            [
                float(np.mean(values == 0)),
                float(np.mean(np.abs(values))),
                float(np.mean((np.abs(nonzero) % 2) == 0)) if nonzero.size else 0.0,
                float(np.mean((np.abs(nonzero) % 3) == 0)) if nonzero.size else 0.0,
            ]
        )

    # Include the final quantization table so the classifier learns conditional
    # histogram patterns rather than confusing low quality with recompression.
    features.extend((qtable.flatten() / 255.0).tolist())

    # Spatial block-grid and residual features help when the first JPEG grid is
    # shifted or resampled and its coefficient histogram is partly washed out.
    for axis in (0, 1):
        differences = np.abs(np.diff(y, axis=axis))
        phase_means = []
        coordinate_count = differences.shape[axis]
        for phase in range(8):
            indices = np.arange(phase, coordinate_count, 8)
            selected = np.take(differences, indices, axis=axis)
            phase_means.append(float(selected.mean()) if selected.size else 0.0)
        normalizer = np.mean(phase_means) + 1e-6
        features.extend([value / normalizer for value in phase_means])

    # Correlations at JPEG-relevant spatial lags expose repeated block grids.
    centered = y - y.mean()
    variance = float(np.mean(centered**2)) + 1e-6
    for lag in range(1, 9):
        features.append(float(np.mean(centered[:, :-lag] * centered[:, lag:]) / variance))
        features.append(float(np.mean(centered[:-lag, :] * centered[lag:, :]) / variance))

    laplacian = (
        -4 * y[1:-1, 1:-1]
        + y[:-2, 1:-1]
        + y[2:, 1:-1]
        + y[1:-1, :-2]
        + y[1:-1, 2:]
    )
    absolute = np.abs(laplacian)
    features.extend(
        [
            float(np.mean(absolute)),
            float(np.std(laplacian)),
            *[float(value) for value in np.quantile(absolute, (0.25, 0.5, 0.75, 0.9, 0.99))],
        ]
    )
    return np.asarray(features, dtype=np.float32)


def build_dataset(start_seed: int, per_class: int) -> tuple[np.ndarray, np.ndarray, list[dict]]:
    rows, labels, metadata = [], [], []
    for class_index, label in enumerate(LABELS):
        for offset in range(per_class):
            seed = start_seed + class_index * 100_000 + offset
            data, meta = make_sample(seed, label)
            rows.append(coefficient_features(data))
            labels.append(class_index)
            metadata.append(meta)
    return np.stack(rows), np.asarray(labels), metadata


def main() -> None:
    OUT.mkdir(exist_ok=True)
    train_x, train_y, _ = build_dataset(10_000, 260)
    test_x, test_y, test_meta = build_dataset(900_000, 100)

    model = ExtraTreesClassifier(
        n_estimators=320,
        min_samples_leaf=2,
        max_features="sqrt",
        class_weight="balanced",
        random_state=20260715,
        n_jobs=-1,
    )
    model.fit(train_x, train_y)
    prediction = model.predict(test_x)
    probability = model.predict_proba(test_x)
    report = classification_report(test_y, prediction, target_names=LABELS, output_dict=True)
    matrix = confusion_matrix(test_y, prediction).tolist()

    errors = []
    for index in np.flatnonzero(prediction != test_y)[:30]:
        errors.append(
            {
                **test_meta[int(index)],
                "predicted": LABELS[int(prediction[index])],
                "probabilities": {LABELS[i]: float(probability[index, i]) for i in range(len(LABELS))},
            }
        )

    result = {
        "train_samples": int(len(train_y)),
        "test_samples": int(len(test_y)),
        "labels": LABELS,
        "confusion_matrix": matrix,
        "classification_report": report,
        "example_errors": errors,
        "limitations": [
            "Synthetic scenes only",
            "Pillow/libjpeg-turbo encoding only",
            "JPEG-to-JPEG histories only",
            "No camera, screenshot, WebP, AVIF, or social-platform samples yet",
        ],
    }
    with (OUT / "model.pkl").open("wb") as handle:
        pickle.dump(model, handle)
    (OUT / "report.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps({"confusion_matrix": matrix, "accuracy": report["accuracy"]}, indent=2))


if __name__ == "__main__":
    main()
