# Release checklist

## In development after 0.1.0a4

- deterministic private-inventory intake with opaque source IDs;
- source-level train/calibration/holdout assignment from a frozen seed;
- EXIF-aware dimensions, duplicate-byte and animated-source rejection;
- `dataset-intake` and `dataset-validate` CLI commands;
- `dataset-observe` platform lineage ingestion;
- 43 unit and end-to-end tests.

## Completed for 0.1.0a4

- installable wheel and `src/` package layout;
- `keygen`, `protect`, `verify`, and `verify-claim` CLI workflow;
- keyed blind v2 fingerprint and Ed25519 claim signatures;
- v1 verification compatibility through recorded sidecar parameters;
- full Apache-2.0 license and contribution/security guidance;
- 27 unit and end-to-end tests with ResourceWarning failures enabled;
- configured GitHub Actions for Linux, macOS, Windows and Python 3.10–3.13;
- configured wheel/sdist validation and tag-driven GitHub releases;
- bounded crop, rotation and mild perspective synchronization;
- identity fast path and first-success geometry fallback;
- conventional, strict multi-content/multi-size and negative benchmarks;
- explicit failure boundaries and Wilson confidence intervals;
- versioned real-world JSONL manifest schema and split-leakage validator;
- static format/input behavior and platform integration documentation;
- clean-wheel installation and dependency check.

## Required before public beta

- verify the project/PyPI name and trademark situation;
- choose the maintainer name, public security contact and repository URL;
- test at least 1,000 creator-owned or permissively licensed real images;
- collect real platform round trips with platform/app version metadata;
- freeze thresholds using an independent real-image calibration/holdout split;
- state an operational false-positive target and gather enough negatives to
  support its confidence interval;
- improve or explicitly exclude sparse line art, large/arbitrary crops, larger
  rotation and stronger perspective;
- design fingerprint-key rotation, compromise and revocation handling;
- add trusted public-key identity binding or C2PA interoperability;
- fuzz parsers and obtain an independent cryptographic/security review;
- publish a reproducible dataset card without redistributing unlicensed works.

## Publish gates

Do not label the project beta until the real-image/platform holdout has frozen
thresholds and its false-positive confidence interval meets the documented
product target. Do not enable automatic enforcement in any release.
