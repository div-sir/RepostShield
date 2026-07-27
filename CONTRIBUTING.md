# Contributing

Thank you for helping improve RepostShield. Contributions must preserve the
distinction between measured evidence and product claims.

1. Open an issue describing the threat, transformation or API change.
2. Add tests before changing fingerprint parameters or verification thresholds.
3. Keep train/test source images grouped and disclose encoder/platform versions.
4. Report per-attack detection and negative-control false positives; do not only
   report aggregate accuracy.
5. Keep every derivative of a source image in the same dataset split.
6. Run
   `PYTHONPATH=src python -W error::ResourceWarning -m unittest discover -s tests -v`.
7. Use `repostshield dataset-intake` to sanitize private source inventories and
   `repostshield dataset-validate <manifest.jsonl>` for dataset contributions.

Do not submit copyrighted datasets without redistribution permission, private
keys, personal information, or code intended to automate copyright penalties.
Security issues should follow `SECURITY.md`, not a public issue.
