# RepostShield dataset and evaluation protocol

The operational collection procedure, JSONL example, validation command and
release gates are documented in
[docs/REAL_WORLD_VALIDATION.md](docs/REAL_WORLD_VALIDATION.md). The
machine-readable record schema is
[`schemas/dataset-manifest-v1.schema.json`](schemas/dataset-manifest-v1.schema.json).

Create and validate the source intake manifest with:

```bash
repostshield dataset-intake private/inventory.jsonl data/manifest.jsonl \
  --split-seed frozen-study-seed-2026-01
repostshield dataset-observe data/manifest.jsonl \
  private/platform-observations.jsonl data/manifest-with-platform.jsonl
repostshield dataset-validate data/manifest.jsonl
```

The detector must not be evaluated by randomly splitting transformed files.
Every derivative of one source image belongs to exactly one split.

## Minimum source corpus

- 1,000+ permissively licensed or contributor-owned originals.
- Camera photographs, digital illustrations, text/line art, screenshots, and
  heavily edited images tracked as separate content strata.
- Originals retained losslessly where possible; EXIF/camera family recorded but
  not exposed as a predictive feature.

## Transformation matrix

For every source, generate a balanced subset rather than every combination:

- final encoders: libjpeg-turbo/Pillow, ImageMagick, browser canvas, mobile OS;
- formats before final JPEG: JPEG, PNG, WebP, AVIF and screenshot capture;
- first/final quality relation: `q1 < q2`, `q1 = q2`, `q1 > q2`;
- grid: aligned and offsets 1–7 px;
- geometry: crop, resize down/up, letterbox and rotation;
- edits: color, sharpening, blur, noise, metadata stripping and watermark overlay;
- platform captures: each platform/app version is its own held-out pipeline.

Platform sources must be explicitly assigned to `platform_holdout` in the
private intake inventory before upload. Download/capture paths remain in a
private observation inventory and are appended with `dataset-observe`; later
reposts use the previous opaque sample ID as their parent.

Store an immutable JSONL manifest with source ID, split, encoder versions,
ordered operations and parameters. Hash both source and output bytes.

## Required holdouts

Report all of these independently:

1. unseen source images;
2. unseen camera/source families;
3. unseen final JPEG encoder;
4. unseen platform pipeline;
5. same-quality aligned double JPEG;
6. screenshots and format round trips;
7. clean single-compressed images after benign edits.

The primary metric is recompression ROC-AUC, but deployment thresholds must also
report FPR, TPR, calibration error and abstention rate. Results are stratified by
content and attack type. Never choose a threshold using the final holdout.

## Product interpretation

The history detector is only corroborating evidence. Pair it with an active,
keyed fingerprint and signed provenance record. A positive history prediction
alone must not identify ownership or trigger an automated copyright penalty.
