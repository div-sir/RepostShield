# RepostShield model and algorithm card

## Active fingerprint

The current `rs-dct-qim-v2` algorithm derives a 48-bit payload from
HMAC-SHA-256(secret, work ID). Keyed pseudorandom carriers repeat the bits in
five low-frequency 8x8 luminance DCT coefficients using parity QIM. The
verifier needs the secret and work ID but not the original pixels.

Default strength is 28 and repetition count is 20. Verification exposes both
a payload-bit majority score and a raw carrier-match score. Direct defaults are
0.75/0.68. Geometry-search defaults are 0.80/0.72 because testing multiple
hypotheses increases false-positive exposure. Geometry mode first tests the
identity and returns immediately on success; otherwise it searches bounded
rotations, projective templates, and centered/one-sided/corner crop templates,
stopping at the first candidate that clears either threshold.

Claims explicitly record the algorithm and repetitions. `rs-dct-qim-v1`
verification remains supported for old sidecars; a missing algorithm field is
treated as v1 by the CLI. V2 protection is not byte- or carrier-compatible with
v1.

## Evaluation

Known-condition synthetic benchmark:

- 150 sources, 2,550 attacked positives, 300 negative controls;
- 100% detection for all 17 specified transformations;
- payload-score AUC 0.99981, observed hybrid FPR 0/300;
- mean/min visual PSNR 39.56/38.17 dB.

Strict generated-content holdout:

- 108 sources from gradient, photo-like noise, flat art, line art, texture and
  low-contrast families at 128, 256 and 384 pixels;
- 2,160 attacked positives and 324 negative controls;
- 1,397 detections (64.68%), observed negative FPR 0/324;
- 97.22% JPEG Q30, 94.44% double JPEG Q60→Q35, 83.33% AVIF Q45→JPEG Q75,
  66.67% WebP Q50→JPEG Q75 and 83.33% half-size recovery;
- 27.78% quarter-size recovery, 9.26% 7-degree rotation, 0.93% unknown
  asymmetric crop and 0% center crop removing 20% total;
- aggregate line-art result 23.89%.

The strict aggregate improved from approximately 53.1% with v1 defaults to
64.7% with v2 on the same deterministic holdout. Carrier ablation measured
40.98 dB mean PSNR for the selected low-frequency/repetition-20 profile. The
benchmark and ablation use different source sets, which explains the different
quality summaries.

Negative calibration used 500 sources and three controls per source: unmarked
image/correct key, marked image/wrong key, and marked image/wrong work ID. It
observed 0/1,500 hybrid decisions. The maximum payload and carrier scores were
0.75 and 0.703125; their geometry thresholds are 0.80 and 0.72. The approximate
two-sided 95% Wilson upper bound for 0/1,500 is 0.255%, so this is not evidence
of zero population FPR.

At 256x256 on Linux/Python 3.12, direct verification averaged 2.17 ms,
geometry mode on the identity fast path 2.16 ms, and a 3-degree fallback
13.12 ms with p95 13.72 ms. These are not cross-platform guarantees.

All results are generated/synthetic. They do not establish performance on a
specific social network, encoder, screenshot path or creator population.

## Passive history classifier

The passive Extra Trees research model uses DCT, residual and block-distribution
features. Across five source-grouped trials, mixed-transform mean AUC was 0.684.
Aligned same/near-quality AUC was 0.551; nonaligned AUC was 0.817. It cannot
reliably determine “second compression,” is not part of ownership proof, and
must not trigger enforcement.

## Intended use

- creator-side evidence and monitoring experiments;
- platform-side review prioritization with corroboration and human review;
- reproducible watermark robustness research.

## Out-of-scope use

- automatic takedowns, bans, payment withholding or legal conclusions;
- claims that the image self-destructs or reveals a visible mark on exactly the
  second compression;
- biometric, surveillance or identity tracking;
- claims that a negative result proves absence of ownership.
