# Deterministic strict-holdout comparison

The v1 and v2 runs used the same 108 generated sources, three sizes, six
content families, attack definitions and thresholds. The v1 values were
recorded before the report was regenerated with v2.

| Metric | v1 default | v2 default |
|---|---:|---:|
| Aggregate detection | 53.1% | 64.7% |
| AVIF Q45 to JPEG Q75 | 48.1% | 83.3% |
| WebP Q50 to JPEG Q75 | 33.3% | 66.7% |
| Resize + WebP + JPEG | 1.9% | 46.3% |
| Resize to 25% | 0% | 27.8% |
| Line-art aggregate | 21.1% | 23.9% |
| Center crop removing 20% | 0% | 0% |
| Unknown asymmetric crop | 0% | 0.9% |
| Observed negative FPR | 0/324 | 0/324 |

V2 is a meaningful codec/resampling improvement, not a universal solution.
Arbitrary crop synchronization and sparse line art remain open problems.
