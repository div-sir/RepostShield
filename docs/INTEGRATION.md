# Platform integration guide

## Recommended roles

| Role | Holds fingerprint secret | Holds signing secret | Typical operation |
|---|---:|---:|---|
| Creator desktop tool | Yes | Yes | Protect and register work |
| Creator-controlled verifier | Yes | No | Answer rate-limited pixel checks |
| Platform ingestion worker | Per-tenant vault or no | No | Validate and queue evidence |
| Public claim verifier | No | No | Verify signature and account-key binding |
| Human reviewer | No | No | Combine evidence and decide next action |

Avoid giving a platform the fingerprint secret when a creator-controlled,
rate-limited verification service satisfies the product requirement.

## Creator-side workflow

1. Generate and back up fingerprint and signing secrets locally.
2. Register the signing public key with the creator's authenticated account.
3. Assign a stable work ID and protect a publishable derivative.
4. Store the protected artifact, signed sidecar and exact SHA-256 together.
5. Publish protected pixels; optionally publish the sidecar.
6. Retain the unmodified master and independent creation evidence.

## Verification-service workflow

1. Enforce encoded-byte and decoded-pixel limits; decode one static frame.
2. Parse the sidecar and verify its Ed25519 signature before pixel work.
3. Resolve the signer key through the platform account/key registry, including
   creation, expiry, revocation and compromise status at claim issue time.
4. Obtain the fingerprint key from a tenant vault or creator verifier.
5. Run direct verification with the signed algorithm parameters.
6. If direct verification fails and policy permits, queue bounded geometry
   search behind stricter rate/concurrency limits.
7. Store both scores, thresholds, synchronization, candidate count, hashes,
   algorithm parameters, software version and key-registry decision.
8. Require corroborating evidence and human review before enforcement.

An invalid signature should skip pixel work. A valid self-signed sidecar is
still untrusted until its key is bound to the claimed creator.

## Minimal service contract

One possible authenticated verification request:

```json
{
  "work_id": "illustration-2026-0001",
  "candidate_object": "uploads/sha256-...",
  "claim_object": "claims/illustration-2026-0001.json",
  "geometry_search": true
}
```

Suggested response shape:

```json
{
  "decision": "review",
  "claim_signature_valid": true,
  "signer_identity_bound": true,
  "fingerprint_detected": true,
  "payload_score": 0.875,
  "carrier_score": 0.79,
  "thresholds": {"payload": 0.8, "carrier": 0.72},
  "synchronization": "rotate:-3",
  "candidates_tested": 3,
  "algorithm": "rs-dct-qim-v2",
  "verifier_version": "0.1.0a4"
}
```

Use states such as `no_match`, `review`, `invalid_claim`, `rate_limited` and
`error`; do not collapse operational errors and negative evidence into one
boolean. A positive fingerprint should normally produce `review`, not an
automatic enforcement decision.

## Trust, tenancy and rotation

- Use different fingerprint secrets for unrelated tenants.
- Separate fingerprint and signing keys so compromise/rotation procedures can
  differ. Claims must retain the parameters required to verify old works.
- Store signing public-key fingerprints and validity intervals in an
  authenticated registry. The key embedded in a sidecar is only a candidate.
- Version secrets with stable key IDs; never silently overwrite a key version.
- Until revocation is implemented in RepostShield, the integrating platform
  must maintain its own key status and audit history.

## Resource and oracle controls

The CLI caps decoded images at 40 million pixels and rejects multiple frames,
but a service also needs encoded-size, MIME, decompression-time, memory, CPU,
queue and request-rate limits. Geometry negatives are slower than identity
positives because every bounded hypothesis is tested.

Do not expose an unrestricted verification oracle. Use authentication,
per-tenant quotas, replay/candidate hashing, request deduplication and anomaly
detection. Return the detail needed by authorized reviewers, not by anonymous
callers attempting adaptive watermark removal.

## Storage and observability

Persist:

- protected artifact, sidecar and exact SHA-256;
- work, tenant, fingerprint-key version and trusted signer-key ID;
- algorithm, strength, repetitions and thresholds;
- payload/carrier scores, candidate count and synchronization result;
- input/output dimensions and detected format;
- verifier version, platform transformation path and timestamps;
- reviewer outcome and all later key-status changes.

Monitor error rate, latency by direct/fallback mode, fallback frequency,
positive-review yield, appeal/reversal rate and false-positive samples. Do not
use synthetic benchmark rates as production service-level objectives.

## Enforcement

RepostShield must not be the sole trigger for takedowns, bans, demonetization or
legal claims. Require trusted identity binding, provenance/history, similarity
review and an appeal path. The passive recompression detector is weaker and
should be used only as research or review prioritization.
