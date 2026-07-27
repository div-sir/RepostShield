# Security policy

RepostShield is an alpha research project and has not received an independent
security audit. Do not use it as the sole basis for enforcement or legal claims.

## Key handling

- Keep `*.fingerprint.key` and `*.private.pem` secret and offline when possible.
- Publish only the Ed25519 public key.
- Use a distinct fingerprint secret per creator or tenant.
- Back up keys securely. Version 0.1 has no revocation registry.

The fingerprint is a statistical signal, not encryption. An attacker with many
marked/unmarked pairs, verification-oracle access, or the secret key may remove,
forge or estimate it. Sidecar signatures prevent undetected claim modification
but do not establish the real-world identity of the signer.

## Reporting vulnerabilities

Before a public security contact exists, report vulnerabilities privately to
the repository owner. Include reproduction steps, affected version, expected
impact and whether key or oracle access is required. Allow reasonable time for
triage before disclosure.
