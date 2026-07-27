# RepostShield

Experimental keyed image fingerprinting and signed provenance for creators and
platforms. RepostShield embeds a blind fingerprint derived from a secret key
and work ID, then signs a portable copyright claim with Ed25519.

The current sidecar is RepostShield-specific and is **not** a C2PA Content
Credential. A valid signature authenticates a key, not a legal identity.

> **Alpha research preview.** RepostShield is evidence for review, not DRM. It
> does not prove ownership by itself, prevent copying, or justify automatic
> takedowns. It also does not intentionally destroy an image after a second
> compression; that behavior is not reliable enough to ship.

## What works today

- blind DCT/QIM fingerprint verification without the original pixels;
- current `rs-dct-qim-v2` low-frequency carrier profile, plus v1 verification;
- Ed25519-signed JSON sidecar claims with tamper detection;
- staged verification: direct first, bounded geometry recovery only on failure;
- JPEG, WebP, AVIF, resize, mild crop, rotation and perspective experiments;
- static PNG, JPEG, WebP and AVIF output through Pillow;
- safe CLI overwrite behavior, machine-readable output and a Python API;
- deterministic, source-level dataset intake with opaque IDs and manifest
  validation for real-world evaluation.
- sanitized platform round-trip intake with reproducible observation lineage.

## Evidence and failure boundaries

The conventional synthetic benchmark contains 150 sources, 2,550 attacked
positives and 300 negative controls. With strength 28, 20 repetitions and the
geometry thresholds 0.80/0.72, all 17 tested transformations were detected,
including JPEG Q65, double JPEG, WebP/AVIF to JPEG, 75% resize, bounded crops,
1/3-degree rotations and exact projective templates. Payload-score AUC was
0.99981 and the
observed decision FPR was 0/300. Mean visual PSNR was 39.56 dB. This benchmark
measures known conditions, so it is not a general robustness claim.

A stricter deterministic holdout deliberately goes beyond those templates. It
uses 108 generated sources across six content families and three sizes, 2,160
positive attacks, and 324 negative controls. V2 detected 1,397/2,160 (64.68%)
and observed 0/324 negative decisions. Selected results:

| Transformation | Detection |
|---|---:|
| JPEG Q30 | 97.22% |
| Double JPEG Q60 to Q35 | 94.44% |
| AVIF Q45 to JPEG Q75 | 83.33% |
| WebP Q50 to JPEG Q75 | 66.67% |
| Resize to 50% | 83.33% |
| Resize to 25% | 27.78% |
| 4-degree rotation between templates | 38.89% |
| 7-degree rotation outside templates | 9.26% |
| Unknown asymmetric crop | 0.93% |
| Center crop removing 20% total | 0% |

Content matters: the strict aggregate was 23.89% for sparse line art, versus
71.11–75.00% for the other five synthetic families. This is a public
limitation, not a recommended “line-art profile.” The v2 carrier ablation
improved the same strict holdout from about 53.1% under v1 defaults to 64.7%,
especially AVIF and WebP, but did not solve arbitrary crops or line art.

A separate 500-source calibration produced 0/1,500 false decisions at the
default hybrid thresholds. Zero observations do not mean zero risk; the
two-sided 95% Wilson upper bound is about 0.255%. Real deployment thresholds
must be calibrated on the intended content and attack distribution.

At 256x256 on the recorded Linux environment, direct verification averaged
2.17 ms, geometry mode on an identity fast path 2.16 ms, and a 3-degree
fallback 13.12 ms (p95 13.72 ms). Runtime depends on CPU, image size and the
SciPy build.

## Install and quick start

Python 3.10 or newer is required.

```bash
python -m pip install .
repostshield keygen --out keys/creator
repostshield protect original.png protected.png \
  --fingerprint-key keys/creator.fingerprint.key \
  --signing-key keys/creator.private.pem \
  --work-id artwork-2026-001 \
  --creator "Example Artist"
repostshield verify downloaded.jpg protected.png.repost.json \
  --fingerprint-key keys/creator.fingerprint.key \
  --geometry-search
```

Verification separately reports the sidecar signature, secret/work binding,
pixel fingerprint, synchronization hypothesis and exact-file SHA-256 match.
Use `verify-claim` when only the public sidecar signature should be checked.

To create a sanitized evaluation manifest without publishing local filenames:

```bash
repostshield dataset-intake private/inventory.jsonl data/manifest.jsonl \
  --split-seed frozen-study-seed-2026-01
repostshield dataset-observe data/manifest.jsonl \
  private/platform-observations.jsonl data/manifest-with-platform.jsonl
repostshield dataset-validate data/manifest.jsonl
```

The inventory remains private and contains source paths, content families and
rights metadata. The generated manifest contains hashes and opaque IDs, but no
source path or filename. Freeze the seed before producing derivatives.

See the [complete usage guide](docs/USAGE.md), [platform integration guide](docs/INTEGRATION.md),
[claim schema](docs/CLAIM_SCHEMA.md), [security policy](SECURITY.md), and
[algorithm card](MODEL_CARD.md) before integrating the project.
The [production roadmap](docs/PRODUCTION_ROADMAP.md) and
[real-world validation workflow](docs/REAL_WORLD_VALIDATION.md) define the
remaining gates before beta.

## Python API

```python
from PIL import Image
from repostshield import embed_fingerprint, verify_fingerprint

key = b"a secret key containing at least 16 bytes"
marked = embed_fingerprint(Image.open("original.png"), key, "work-001")
result = verify_fingerprint(marked, key, "work-001")
print(result.detected, result.score, result.carrier_score)
```

## Research reproduction

- `fingerprint_attack_benchmark.py`: 2,550-sample known-condition benchmark;
- `strict_generality_benchmark.py`: content/size/out-of-template holdout;
- `carrier_position_ablation.py`: v1/v2 carrier comparison;
- `fingerprint_false_positive_calibration.py`: 1,500 negative controls;
- `fingerprint_performance_benchmark.py`: staged latency benchmark;
- `tools/create_dataset_manifest.py`: sanitize a private source inventory and
  freeze source-level splits;
- `tools/append_platform_observations.py`: append downloaded platform outputs
  without publishing local paths;
- `tools/validate_dataset_manifest.py`: validate real-world evaluation records;
- passive JPEG-history scripts: secondary research only.

Run the tests with:

```bash
PYTHONPATH=src python -W error::ResourceWarning -m unittest discover -s tests -v
```

## Status

`0.1.0a4` is an installable research alpha. A public beta still needs at least
1,000 creator-owned or permissively licensed real images, real platform round
trips, independent threshold calibration, key rotation/revocation, trusted
identity binding or C2PA interoperability, and security review. See the
[release checklist](RELEASE_CHECKLIST.md).

Apache-2.0 licensed. Contributions are welcome under [CONTRIBUTING.md](CONTRIBUTING.md).
