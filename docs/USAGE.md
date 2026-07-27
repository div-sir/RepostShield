# RepostShield usage guide

## Mental model

RepostShield uses two independent mechanisms:

1. A secret-key image fingerprint connects transformed pixels to a `work_id`.
2. An Ed25519 signature prevents undetected changes to a public JSON claim.

Pixel verification needs the fingerprint secret. Public claim verification
does not. Neither mechanism establishes legal ownership or a real-world
identity without external evidence.

## Install

From the release wheel:

```bash
python -m pip install repostshield-0.1.0a4-py3-none-any.whl
```

From a source checkout:

```bash
python -m pip install .
```

Python 3.10+ is supported. Runtime dependencies are NumPy, Pillow, SciPy and
cryptography. JPEG and PNG are expected in normal Pillow builds; WebP and AVIF
availability depends on the Pillow build and its codecs.

## Supported images

| Property | Behavior |
|---|---|
| Input | Any Pillow-decodable static raster within the safety limit |
| Output | `.png`, `.jpg`/`.jpeg`, `.webp`, `.avif` |
| Animation | Rejected; no implicit first-frame behavior |
| EXIF orientation | Applied before protection or verification |
| Transparency | Flattened onto a white matte; output is RGB |
| ICC/EXIF/text metadata | Not preserved |
| Dimensions | Preserved by protection, including non-multiples of eight |
| Recommended minimum | 128×128; very narrow/small images can be rejected |
| Safety ceiling | 40,000,000 decoded pixels per image |

Composite transparent artwork onto a chosen background yourself if white is
not appropriate. Preserve the original master separately; protection creates a
publishable derivative.

## Generate keys

```bash
repostshield keygen --out keys/creator
```

Outputs:

- `keys/creator.fingerprint.key`: secret base64 fingerprint key;
- `keys/creator.private.pem`: secret Ed25519 signing key;
- `keys/creator.public.pem`: distributable Ed25519 public key.

Existing files are not overwritten unless `--force` is supplied. Replacing
keys can make earlier works unverifiable. Back them up and keep the two secret
files out of source control, logs and public storage.

## Protect an image

```bash
repostshield protect input.png protected.png \
  --fingerprint-key keys/creator.fingerprint.key \
  --signing-key keys/creator.private.pem \
  --work-id illustration-2026-0001 \
  --creator "Artist Name" \
  --title "Work title" \
  --rights "All rights reserved"
```

This creates `protected.png` and `protected.png.repost.json`. Use a stable,
unique work ID; do not put secrets or unnecessary personal data in it.

Options:

- `--quality 1..100`: JPEG, WebP or AVIF quality; default 95; ignored by PNG;
- `--strength 8..64`: robustness/visibility trade-off; default 28;
- `--repetitions N`: payload redundancy; default 20, minimum 2;
- `--claim path`: choose the sidecar path;
- `--json-output path`: write the command result as JSON as well as stdout;
- `--force`: allow existing output, sidecar and result JSON to be replaced.

Input, keys, image output, sidecar and result JSON must be distinct paths even
with `--force`. The command reloads the serialized image, creates a SHA-256 for
the exact artifact, signs the claim and runs a post-save fingerprint check.
Exit code 2 means this self-check failed; do not publish that output.

## Verify pixels and claim

Direct verification is appropriate for an unchanged or codec-only copy:

```bash
repostshield verify downloaded.jpg protected.png.repost.json \
  --fingerprint-key keys/creator.fingerprint.key
```

Enable fallback synchronization for bounded crop, rotation or perspective:

```bash
repostshield verify downloaded.jpg protected.png.repost.json \
  --fingerprint-key keys/creator.fingerprint.key \
  --geometry-search \
  --json-output evidence/result.json
```

The claim signature is checked first. If invalid, pixel verification is skipped
so an untrusted sidecar cannot select expensive algorithm parameters. Geometry
mode tests the identity first, then stops at the first bounded hypothesis that
passes either threshold. Important output fields are:

- `verified`: signature, secret/work binding and pixel fingerprint all pass;
- `claim_signature_valid`: canonical JSON matches its Ed25519 signature;
- `fingerprint_checked`: whether pixel verification was attempted;
- `fingerprint_id_matches_key`: secret and work ID match the signed ID;
- `fingerprint_detected`: payload or carrier branch passed;
- `fingerprint_score`: majority score over the 48 payload bits;
- `fingerprint_carrier_score`: raw repeated-carrier match fraction;
- `synchronization`: identity or the first successful bounded hypothesis;
- `candidates_tested`: number of image hypotheses evaluated;
- `exact_protected_file_match`: byte-for-byte SHA-256 artifact match.

Direct thresholds default to 0.75 payload and 0.68 carrier. Geometry thresholds
default to 0.80/0.72. Override `--threshold` or `--carrier-threshold` only after
calibration on representative negatives. `--force` on verification applies
only to `--json-output`; it never changes the input image or claim.

## Verify only the public claim

```bash
repostshield verify-claim protected.png.repost.json \
  --json-output evidence/claim.json
```

This needs no fingerprint secret. It checks both `claim_signature_valid` and
`claim_structure_valid`; success means the embedded public key signed those
exact, supported fields. Compare `signer_public_key` with a trusted account/key
registry because a self-presented key does not identify its owner.

## Create a real-image evaluation manifest

Keep source paths in a private inventory that is never committed:

```json
{"path":"sources/art-001.png","content_family":"digital_illustration","source_license":{"kind":"creator_owned","redistribution_allowed":false,"consent_record":"private:consent-001"}}
{"path":"sources/photo-002.jpg","content_family":"photograph","source_license":{"kind":"permissive_license","redistribution_allowed":true,"license_name":"CC BY 4.0","license_url":"https://creativecommons.org/licenses/by/4.0/"}}
```

Generate the sanitized public manifest:

```bash
repostshield dataset-intake private/inventory.jsonl data/manifest.jsonl \
  --split-seed frozen-study-seed-2026-01
```

Defaults are 70% train, 15% calibration and 15% holdout. Ratios can be changed
with `--train-ratio`, `--calibration-ratio` and `--holdout-ratio`; values are
normalized and every ratio must be positive. An inventory row may instead set
an explicit `split` of `train`, `calibration`, `holdout` or
`platform_holdout`. Automatic assignment uses the first three.

The split seed is deliberately fixed before evaluation. It creates stable
opaque IDs and source-level splits; changing it creates a different experiment.
The output records source/output SHA-256, EXIF-oriented dimensions, source
family, rights data and intake software version. Paths and filenames are not
copied. Duplicate bytes, animated images, unsupported fields, invalid rights
records and images above the decoded-pixel limit are rejected.

Validate an existing manifest:

```bash
repostshield dataset-validate data/manifest.jsonl \
  --json-output evidence/manifest-summary.json
```

The equivalent source-checkout tools are
`tools/create_dataset_manifest.py`, `tools/append_platform_observations.py` and
`tools/validate_dataset_manifest.py`.
Do not place creator names, email addresses, account identifiers or private
consent documents in a distributable manifest.

### Append platform round-trip observations

Reserve platform-test sources during intake by setting
`"split":"platform_holdout"` in their private inventory rows. Automatic HMAC
assignment continues to use train/calibration/holdout.

After downloading or capturing a protected image through a normal platform
path, create a private observation inventory:

```json
{"path":"downloads/platform-output.webp","parent_sample_id":"src-opaque-original","platform":{"name":"Example Platform","app_version":"1.2.3","os":"iOS 27","device":"test-device-class","captured_at":"2026-07-27T12:00:00+08:00"},"operations":[{"name":"manual_download","parameters":{"surface":"normal-user-path"}}]}
```

Append it without mutating the frozen base manifest:

```bash
repostshield dataset-observe data/manifest.jsonl \
  private/platform-observations.jsonl data/manifest-with-platform.jsonl \
  --json-output evidence/platform-intake-summary.json
```

Only `path`, `parent_sample_id`, `platform`, optional `operations` and optional
`notes` are accepted. The path is resolved relative to the private observation
inventory and never copied to output. Every parent must already belong to
`platform_holdout`. Duplicate observations, animated images, invalid timestamps,
oversized decoded images and output/source path collisions are rejected.

To record a second repost or compression cycle, use the first observation's
opaque sample ID as the next inventory row's `parent_sample_id`. The new record
inherits the full operation chain. Use coarse device classes; do not publish
account names, post URLs, device serial numbers or other identifiers in
`platform`, `operations` or `notes`.

## Exit codes and scripting

| Code | Meaning |
|---:|---|
| 0 | Requested operation or verification succeeded |
| 1 | Claim/fingerprint verification failed, or another runtime error |
| 2 | Protection wrote an artifact that failed its post-save self-check |
| 2 from argparse | Invalid or missing command-line argument |

Commands print UTF-8 JSON to stdout. Use the process exit code for control flow
and the JSON fields for evidence; do not parse human-readable error text.
Existing JSON output is refused unless `--force` is present.

## Python fingerprint API

```python
import base64
from pathlib import Path
from PIL import Image
from repostshield import embed_fingerprint, verify_fingerprint

key = base64.b64decode(
    Path("keys/creator.fingerprint.key").read_text().strip(),
    validate=True,
)
work_id = "illustration-2026-0001"

with Image.open("input.png") as source:
    marked = embed_fingerprint(source, key, work_id)
marked.save("protected.png")

with Image.open("downloaded.jpg") as candidate:
    result = verify_fingerprint(
        candidate,
        key,
        work_id,
        original_size=marked.size,
        geometry_search=True,
    )

print(result.detected)
print(result.score, result.carrier_score)
print(result.synchronization, result.candidates_tested)
```

Both functions accept Pillow images and do not mutate the input. Protection
returns RGB. The defaults create v2 marks; pass the recorded `algorithm`,
`strength` and `repetitions` when verifying data outside the CLI. Only complete
8×8 blocks carry bits.

## Python dataset API

```python
from repostshield import (
    build_intake_manifest,
    build_roundtrip_manifest,
    validate_manifest,
    write_manifest,
)

records = build_intake_manifest(
    "private/inventory.jsonl",
    split_seed="frozen-study-seed-2026-01",
)
write_manifest(records, "data/manifest.jsonl")
combined = build_roundtrip_manifest(
    "data/manifest.jsonl",
    "private/platform-observations.jsonl",
)
write_manifest(combined, "data/manifest-with-platform.jsonl")
summary, errors = validate_manifest("data/manifest.jsonl")
if errors:
    raise RuntimeError(errors)
print(summary)
```

The API returns ordinary dictionaries so a research pipeline can append
protected derivatives and platform observations while retaining the same
`source_id` and split.

## Batch and service use

- Use one fingerprint secret per creator or tenant and one unique work ID per
  work. Do not share a global secret across unrelated customers.
- Put secrets in a secret manager and process them in isolated workers. Avoid
  command-line arguments containing raw key material.
- Enforce encoded-byte, decoded-pixel, timeout and concurrency limits before
  invoking the library. The built-in pixel limit is only one layer.
- Run direct verification first. Permit geometry search only behind rate limits;
  a failed negative search must test all hypotheses and is the expensive case.
- Persist the protected file, sidecar, algorithm parameters, signer-key status,
  command/library version, scores and synchronization result together.
- Never expose an unlimited yes/no oracle; repeated queries can help attackers
  estimate or remove a statistical watermark.

## Known failure boundaries

- Sparse line art is substantially weaker than textured or continuous-tone
  content in the strict synthetic holdout.
- Quarter-size images, rotations outside the template set, strong perspective,
  20% center crops and unknown asymmetric crops often fail.
- Multiple codec/resizing operations compound damage; WebP remains weaker than
  JPEG in the strict test.
- Output does not suddenly self-destruct or reveal a visible watermark after an
  exact number of compressions.
- A negative result does not prove an image was never protected.
- Sidecars are not C2PA Content Credentials and can be separated from pixels.
