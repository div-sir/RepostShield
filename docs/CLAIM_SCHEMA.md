# RepostShield claim schema v1

The sidecar envelope contains a claim and an Ed25519 signature. The claim is
canonicalized as UTF-8 JSON with sorted keys, compact separators and no ASCII
escaping before signing.

```json
{
  "claim": {
    "schema": "https://repostshield.dev/schema/claim/v1",
    "work_id": "illustration-2026-0001",
    "creator": "Artist Name",
    "title": "Work title",
    "rights": "All rights reserved",
    "issued_at": "2026-07-21T00:00:00+00:00",
    "image": {
      "width": 2048,
      "height": 2048,
      "protected_sha256": "hex-encoded SHA-256"
    },
    "fingerprint": {
      "algorithm": "rs-dct-qim-v2",
      "id": "24 hex characters",
      "strength": 28.0,
      "repetitions": 20
    }
  },
  "signature": {
    "algorithm": "Ed25519",
    "public_key": "base64 raw 32-byte public key",
    "value": "base64 64-byte signature"
  }
}
```

`protected_sha256` identifies the exact serialized protected artifact. A
transformed copy normally has a different hash but can still pass the embedded
fingerprint. `fingerprint.id` is a truncated HMAC binding of the secret and
work ID; the secret itself is never placed in the sidecar.

New claims use `rs-dct-qim-v2`. The CLI continues to verify
`rs-dct-qim-v1`; sidecars from early alphas that omit `fingerprint.algorithm`
are interpreted as v1. Consumers must reject unknown algorithms rather than
silently substituting current defaults.

## Consumer validation order

1. Bound JSON/field sizes and parse an object, not an arbitrary JSON value.
2. Require Ed25519 and validate base64 lengths.
3. Verify the signature over the exact canonicalized claim.
4. Bind the embedded public key to a trusted creator/account registry.
5. Validate dimensions and algorithm parameter ranges before image work.
6. Resolve the fingerprint secret/key version and verify pixels.

The current schema has no certificate chain, trusted timestamp, key ID,
revocation proof or C2PA binding. The embedded public key is self-presented;
consumers must not infer signer identity or legal ownership from it alone.
