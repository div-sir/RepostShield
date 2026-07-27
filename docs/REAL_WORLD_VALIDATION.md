# Real-world validation workflow

This workflow creates the evidence required before RepostShield can be called a
platform-ready beta. Synthetic benchmark results are not substituted for it.

## 1. Source intake and rights

Accept only creator-owned, public-domain, permissively licensed, or explicitly
consented images. Assign an opaque `source_id`; do not use a creator's public
name, email, account ID, or filename. Keep consent records and non-redistributable
pixels in private storage.

Target at least 1,000 originals distributed across:

- photographs;
- digital illustration and flat art;
- sparse line art;
- comics and text-heavy artwork;
- textures and low-contrast work;
- screenshots and transparent-source artwork.

Do not publish a source merely because it was used for testing.
`source_license.redistribution_allowed` controls whether pixels may accompany a
public dataset card.

Create a private JSONL inventory beside the source files:

```json
{"path":"sources/example.png","content_family":"digital_illustration","source_license":{"kind":"creator_owned","redistribution_allowed":false,"consent_record":"private:consent-0100"},"notes":""}
```

Only `path`, `content_family`, `source_license`, optional `split` and optional
`notes` are accepted. Unknown fields are rejected so an email address, creator
name or other accidental private metadata cannot silently enter the public
manifest. Relative paths are resolved from the inventory file.

Convert the inventory with:

```bash
repostshield dataset-intake private/inventory.jsonl data/manifest.jsonl \
  --split-seed frozen-study-seed-2026-01
```

The generated manifest uses HMAC-derived opaque source IDs and does not retain
the input path or filename. It hashes the original bytes, applies EXIF
orientation for recorded dimensions, rejects duplicate bytes, animated images
and oversized decoded images, then validates the completed output. The split
seed is not a secret, but it must be preregistered and frozen before inspecting
holdout results.

## 2. Freeze source-level splits

Every derivative of one `source_id` belongs to exactly one split:

- `train`: algorithm development;
- `calibration`: threshold selection;
- `holdout`: final unseen-source evaluation;
- `platform_holdout`: real platform/app/device pipelines.

Automatic HMAC assignment uses train/calibration/holdout. Set
`"split":"platform_holdout"` explicitly in the private source inventory before
any platform test. This freezes those sources outside algorithm development
while still deriving their opaque IDs from the preregistered seed.

Do not move a failing holdout source into training. Create the split assignment
before producing derivatives and retain it in an immutable manifest.

## 3. Protect and transform

Record the protection algorithm, strength, repetitions, package version, work
ID namespace, source/output SHA-256, and dimensions. Generate a balanced attack
matrix rather than every Cartesian combination.

Common-condition tier:

- JPEG quality 50 and above;
- WebP quality 50 and above;
- AVIF quality 45 and above;
- resize to at least 50%;
- crop up to the documented bounded templates;
- rotation up to 3 degrees;
- mild perspective, blur, contrast and overlay.

Stress tier:

- quarter-size output;
- arbitrary and 20% crops;
- 4–15 degree rotation;
- strong perspective;
- multiple resize/codec cycles;
- painting, inpainting or generative edits.

Stress results expose boundaries; they are not silently omitted from aggregate
results.

## 4. Platform round trips

For each platform pipeline:

1. Upload a protected derivative through the normal product UI.
2. Record platform, app/browser version, OS, device and upload time.
3. Download or capture the visible result through a normal user path.
4. Hash the returned bytes and append every observed operation.
5. Keep each platform/app-version pipeline held out until final evaluation.

Do not automate against a platform in violation of its terms. Use creator-owned
test accounts and remove test posts when the protocol requires it.

Record private download paths in a separate JSONL inventory:

```json
{"path":"downloads/example.webp","parent_sample_id":"src-opaque-original","platform":{"name":"Example Platform","app_version":"1.2.3","os":"iOS 27","device":"test-device-class","captured_at":"2026-07-27T12:00:00+08:00"},"operations":[{"name":"manual_download","parameters":{"surface":"normal-user-path"}}],"notes":""}
```

Append the observations into a new manifest:

```bash
repostshield dataset-observe data/manifest.jsonl \
  private/platform-observations.jsonl data/manifest-with-platform.jsonl
repostshield dataset-validate data/manifest-with-platform.jsonl
```

The parent source must already use `platform_holdout`. The command hashes and
inspects each returned image, derives a deterministic sample ID from public
metadata and bytes, copies the parent's operation chain, and appends a
`platform_round_trip` operation containing the opaque parent ID, output format
and byte count. Local paths and filenames are not copied. A later repost can use
an earlier platform sample as its parent, so second and subsequent compression
cycles retain explicit lineage. Use a new observation file per cycle when the
next parent ID is not yet known.

Use coarse device classes in distributable metadata. Do not put account names,
post URLs, device serial numbers or other identifiers in `platform`, `operations`
or `notes`.

## 5. JSONL manifest

Store one JSON object per line. The authoritative schema is
`schemas/dataset-manifest-v1.schema.json`.

```json
{"schema_version":1,"sample_id":"sample-0001","source_id":"source-0100","split":"platform_holdout","content_family":"line_art","source_sha256":"aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa","output_sha256":"bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb","width":2048,"height":2048,"source_license":{"kind":"creator_owned","redistribution_allowed":false,"consent_record":"private:consent-0100"},"operations":[{"name":"repostshield_protect","parameters":{"algorithm":"rs-dct-qim-v2","strength":28,"repetitions":20},"software":{"name":"repostshield","version":"0.1.0a4"}},{"name":"platform_round_trip","parameters":{"upload_format":"png","download_format":"webp"}}],"platform":{"name":"Example Platform","app_version":"1.2.3","os":"iOS 27","device":"test-device-class","captured_at":"2026-07-27T00:00:00Z"},"notes":""}
```

Validate it with:

```bash
repostshield dataset-validate data/manifest.jsonl
```

The validator rejects duplicate sample IDs, malformed hashes, unsupported
fields, excessive decoded dimensions, inconsistent source hashes and source
leakage across splits.

## 6. Pre-registered release gates

Before examining the final holdout, write down:

- default payload and carrier thresholds;
- common-condition detection targets per content family;
- acceptable false-positive confidence bound;
- visual-quality and latency targets;
- allowed abstention and error behavior.

Recommended review-only beta gate:

- at least 1,000 source images;
- at least 3,000 representative negative controls;
- 95% upper confidence bound for FPR no greater than 0.1%;
- at least 90% common-condition detection in every supported content family;
- at least 95% common-condition detection overall;
- no automatic takedown or penalty.

A high-volume production verifier should choose a stricter product-specific FPR
target. Approximately 30,000 clean negatives with zero observed decisions are
needed before the rule-of-three upper bound approaches 0.01%.

## 7. Review and publication

Publish protocol, strata, transformation code, aggregate manifests, confidence
intervals and all declared exclusions. Publish pixels only when redistribution
is allowed. Report negative, abstained and processing-error outcomes separately.

Any threshold or algorithm change creates a new evaluation version and requires
a fresh untouched holdout.
