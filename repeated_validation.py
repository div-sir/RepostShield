"""Repeated, source-grouped large synthetic validation.

Five trials use disjoint test-source cohorts and source-level resampling of the
training corpus. Final test JPEGs always use held-out ImageMagick. Features are
cached so model changes can be compared on identical evidence.
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
from sklearn.ensemble import ExtraTreesClassifier
from sklearn.metrics import accuracy_score, confusion_matrix, roc_auc_score

from attack_matrix_test import PIPELINES, histories
from patch_fusion_detector import patch_features, summarize

OUT = Path("repeated_validation_output")
CACHE = OUT / "cache"
TRIALS = 5
TRAIN_SOURCES = 320
TEST_SOURCES_PER_TRIAL = 80


def collect(seeds: range, pipelines, encoder: str, cache_name: str):
    path = CACHE / f"{cache_name}.npz"
    if path.exists():
        saved = np.load(path)
        return saved["x"], saved["y"], saved["groups"], saved["pipelines"]
    xs, ys, groups, pipe_names = [], [], [], []
    total = len(seeds)
    for position, seed in enumerate(seeds, 1):
        for pipeline in pipelines:
            for label, data in enumerate(histories(seed, pipeline, encoder)):
                xs.append(summarize(patch_features(data)))
                ys.append(label); groups.append(seed); pipe_names.append(pipeline)
        if position % 40 == 0 or position == total:
            print(f"feature cache {cache_name}: {position}/{total} sources", flush=True)
    result = (np.stack(xs), np.asarray(ys), np.asarray(groups), np.asarray(pipe_names))
    np.savez_compressed(path, x=result[0], y=result[1], groups=result[2], pipelines=result[3])
    return result


def fit(x, y, groups, allowed_sources, mixed: bool, pipelines):
    mask = np.isin(groups, allowed_sources)
    if not mixed:
        mask &= pipelines == "none"
    return ExtraTreesClassifier(
        n_estimators=360, min_samples_leaf=2, max_features="sqrt",
        class_weight="balanced", n_jobs=-1,
        random_state=int(allowed_sources[0]) + (1 if mixed else 0),
    ).fit(x[mask], y[mask])


def metrics(y, score):
    pred = score.argmax(1)
    binary_y = y != 0
    binary_score = 1 - score[:, 0]
    result = {
        "accuracy": float(accuracy_score(y, pred)),
        "auc": float(roc_auc_score(binary_y, binary_score)),
        "brier": float(np.mean((binary_score - binary_y.astype(float)) ** 2)),
        "confusion_matrix": confusion_matrix(y, pred).tolist(),
    }
    for label, name in ((1, "aligned_auc"), (2, "nonaligned_auc")):
        mask = (y == 0) | (y == label)
        result[name] = float(roc_auc_score(y[mask] == label, binary_score[mask]))
    result["operating_points"] = {
        str(t): {
            "fpr": float(np.mean(binary_score[~binary_y] >= t)),
            "tpr": float(np.mean(binary_score[binary_y] >= t)),
        } for t in (.70, .80, .85, .90)
    }
    return result


def summarize_trials(trials):
    fields = ("accuracy", "auc", "aligned_auc", "nonaligned_auc", "brier")
    out = {}
    for field in fields:
        values = np.asarray([trial[field] for trial in trials], float)
        out[field] = {
            "mean": float(values.mean()), "sample_std": float(values.std(ddof=1)),
            "min": float(values.min()), "max": float(values.max()),
        }
    for threshold in ("0.7", "0.8", "0.85", "0.9"):
        for metric in ("fpr", "tpr"):
            values = np.asarray([t["operating_points"][threshold][metric] for t in trials])
            out[f"threshold_{threshold}_{metric}"] = {
                "mean": float(values.mean()), "sample_std": float(values.std(ddof=1)),
                "min": float(values.min()), "max": float(values.max()),
            }
    return out


def paired_source_bootstrap(y, groups, baseline_score, mixed_score, seed, iterations=1000):
    """Resample whole sources, never individual derivatives."""
    rng = np.random.default_rng(seed)
    sources = np.unique(groups)
    deltas = []
    for _ in range(iterations):
        sampled = rng.choice(sources, size=len(sources), replace=True)
        indices = np.concatenate([np.flatnonzero(groups == source) for source in sampled])
        truth = y[indices] != 0
        base = 1 - baseline_score[indices, 0]
        mixed = 1 - mixed_score[indices, 0]
        deltas.append(roc_auc_score(truth, mixed) - roc_auc_score(truth, base))
    values = np.asarray(deltas)
    return {
        "iterations": iterations,
        "lower_2_5pct": float(np.quantile(values, .025)),
        "median": float(np.median(values)),
        "upper_97_5pct": float(np.quantile(values, .975)),
        "probability_delta_positive": float(np.mean(values > 0)),
    }


def main():
    OUT.mkdir(exist_ok=True); CACHE.mkdir(exist_ok=True)
    train = collect(range(100_000, 100_000 + TRAIN_SOURCES), PIPELINES, "pillow", "train")
    train_x, train_y, train_groups, train_pipelines = train
    unique_train = np.unique(train_groups)
    baseline_trials, mixed_trials, deltas, bootstrap_intervals = [], [], [], []
    for trial in range(TRIALS):
        rng = np.random.default_rng(20260717 + trial)
        selected = np.sort(rng.choice(unique_train, size=int(.8*len(unique_train)), replace=False))
        test_start = 200_000 + trial * 10_000
        test_x, test_y, test_groups, _ = collect(
            range(test_start, test_start + TEST_SOURCES_PER_TRIAL),
            PIPELINES, "imagemagick", f"test_{trial}")
        baseline = fit(train_x, train_y, train_groups, selected, False, train_pipelines)
        mixed = fit(train_x, train_y, train_groups, selected, True, train_pipelines)
        baseline_score = baseline.predict_proba(test_x)
        mixed_score = mixed.predict_proba(test_x)
        b = metrics(test_y, baseline_score)
        m = metrics(test_y, mixed_score)
        baseline_trials.append(b); mixed_trials.append(m); deltas.append(m["auc"] - b["auc"])
        bootstrap_intervals.append(paired_source_bootstrap(
            test_y, test_groups, baseline_score, mixed_score, 300_000 + trial))
        print(f"trial {trial+1}/{TRIALS}: baseline={b['auc']:.4f} mixed={m['auc']:.4f}", flush=True)

    delta = np.asarray(deltas)
    result = {
        "protocol": {
            "trials": TRIALS,
            "train_sources_total": TRAIN_SOURCES,
            "train_sources_per_trial": int(.8*TRAIN_SOURCES),
            "test_sources_per_trial": TEST_SOURCES_PER_TRIAL,
            "test_sources_total": TRIALS*TEST_SOURCES_PER_TRIAL,
            "test_images_total": TRIALS*TEST_SOURCES_PER_TRIAL*len(PIPELINES)*3,
            "source_overlap_between_test_trials": 0,
            "train_final_encoder": "Pillow",
            "test_final_encoder": "ImageMagick (held out)",
            "pipelines": PIPELINES,
        },
        "jpeg_only": {"summary": summarize_trials(baseline_trials), "trials": baseline_trials},
        "mixed_transform": {"summary": summarize_trials(mixed_trials), "trials": mixed_trials},
        "paired_auc_delta_mixed_minus_jpeg": {
            "mean": float(delta.mean()), "sample_std": float(delta.std(ddof=1)),
            "min": float(delta.min()), "max": float(delta.max()),
            "positive_trials": int(np.sum(delta > 0)), "total_trials": TRIALS,
            "two_sided_sign_test_p_for_5_of_5": 0.0625,
            "source_bootstrap_by_trial": bootstrap_intervals,
        },
        "limitations": [
            "Synthetic scenes, not camera or artist originals",
            "Simulated screenshot, not an OS capture",
            "Only two final JPEG encoder families",
            "Five trials are enough for variance diagnosis, not a production claim",
        ],
    }
    (OUT/"report.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps({
        "jpeg_only": result["jpeg_only"]["summary"],
        "mixed_transform": result["mixed_transform"]["summary"],
        "paired_delta": result["paired_auc_delta_mixed_minus_jpeg"],
    }, indent=2))


if __name__ == "__main__":
    main()
