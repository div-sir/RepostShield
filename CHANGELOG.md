# Changelog

## Unreleased

- Added `dataset-observe`, its Python API and a source-checkout tool for
  deterministically appending sanitized platform download/capture records while
  retaining source-level split and operation lineage.
- Allowed `platform_holdout` to be explicitly frozen during private source
  intake; automatic HMAC assignment remains train/calibration/holdout.
- Added a Python API and `dataset-intake` CLI for converting private source
  inventories into sanitized JSONL manifests.
- Added opaque source IDs, deterministic HMAC-based source-level splits,
  source hashing, EXIF-aware dimensions and duplicate/animation rejection.
- Added the `dataset-validate` CLI and retained the standalone validator tool.
- Expanded the test suite from 27 to 43 tests.

## 0.1.0a4 - 2026-07-21

- Added `rs-dct-qim-v2`, using low-frequency carriers and 20 default
  repetitions; retained v1 sidecar verification compatibility.
- Added staged geometry verification with identity fast path, first-success
  early exit, synchronization labels and candidate counts.
- Fixed geometry selection so a carrier-threshold success cannot be hidden by
  a higher failing payload score.
- Added a 108-source, six-content-family, three-size strict holdout with 2,160
  out-of-template attacks and 324 controls.
- Re-ran 2,550 known-condition attacks and 1,500 independent negative controls.
- Added static image validation, EXIF normalization, white transparency matte,
  safe overwrite defaults, AVIF quality handling and JSON command output.
- Added `verify-claim`, claim validation, malformed-signature fail-closed tests,
  detailed usage, integration and claim-schema documentation.
- Expanded the test suite to 27 tests, including legacy v1 compatibility,
  carrier-only geometry regression and dataset split validation.
- Added cross-platform CI, package/release workflows, formal sdist contents,
  issue templates, a real-world manifest schema and production roadmap.
- Added deterministic gzip-header normalization for reproducible source
  distributions.

## 0.1.0a3 - 2026-07-19

- Added bounded inverse templates for 3/5-degree rotation and mild projective
  distortion.
- Added horizontal and diagonal perspective attack cases.
- Expanded the active benchmark to 2,550 attacked positives.
- Confirmed 0 hybrid false decisions across 1,500 negative controls after the
  larger geometry search.
- Added direct and geometry-search latency benchmark.

## 0.1.0a2 - 2026-07-18

- Added payload-bit majority and carrier-score hybrid verification.
- Added bounded one-sided and corner crop synchronization.
- Raised default strength from 24 to 28 after PSNR/robustness sweep.
- Improved synthetic WebP-to-JPEG detection from 77.3% to 83.3%.
- Recalibrated hybrid defaults on 1,500 negative controls.
- Added separate carrier diagnostics to the API and CLI.

## 0.1.0a1 - 2026-07-17

- Added installable `repostshield` package and CLI.
- Added keyed blind DCT/QIM fingerprint embedding and verification.
- Added Ed25519-signed JSON copyright claims.
- Added optional crop/rotation geometry synchronization.
- Added active fingerprint attack and strength benchmarks.
- Retained passive JPEG-history experiments as secondary research.
