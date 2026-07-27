# Production roadmap

RepostShield `0.1.0a4` is a research alpha. The product core is a keyed
fingerprint, signed claim and trusted creator-key binding. A positive result is
review evidence, not an automatic copyright decision.

```mermaid
flowchart TD
    A["Current alpha: v2 fingerprint, signed claims, CLI and synthetic tests"]
    B["Public repository and initial alpha release"]
    C["Cross-platform CI, package verification and reproducible releases"]
    D["Licensed real-image corpus and frozen source-level splits"]
    E["Real platform and device round trips"]
    F["Algorithm improvements for line art, crop and multi-scale recovery"]
    G{"Frozen holdout and false-positive gates pass?"}
    H["Key identity, rotation, revocation and independent security review"]
    I["Shadow pilot with human review and appeals"]
    J{"Pilot quality and safety gates pass?"}
    K["Stable v1.0 API and monitored production service"]

    A --> B --> C --> D --> E --> F --> G
    G -- "No" --> F
    G -- "Yes" --> H --> I --> J
    J -- "No" --> F
    J -- "Yes" --> K
```

## Current gate status

| Gate | Requirement | Status |
|---|---|---|
| Alpha engineering | Installable package, CLI, claims, tests and documentation | Passed locally |
| Public project | Repository, CI results, tag and GitHub release | Passed for v0.1.0a4 |
| Real corpus | 1,000+ licensed or creator-owned sources | Intake tooling ready; collection not started |
| Platform holdout | Versioned upload/download pipelines | Observation intake ready; captures not started |
| Common-condition robustness | 90% per supported family and 95% overall | Not established on real data |
| Negative calibration | Product target with 95% confidence bound | 0/1,500 synthetic; upper bound about 0.255% |
| Sparse line art and arbitrary crop | Supported target or explicit exclusion | Not passed |
| Key lifecycle and identity | Binding, rotation, revocation and compromise response | Not implemented |
| Security review | Fuzzing and independent review | Not completed |
| Shadow pilot | Review-only operation with appeals and drift monitoring | Not started |

## Product services

1. Creator SDK or desktop tool generates separate fingerprint and signing keys.
2. Account service binds signing public keys to authenticated creators.
3. Protection service emits protected pixels, signed claim and exact SHA-256.
4. Verification service checks claim and identity before direct pixel work.
5. Rate-limited geometry search runs only after direct verification fails.
6. Review console combines fingerprint evidence with source files, timestamps
   and other provenance.
7. Appeals and confirmed outcomes feed an anonymized regression corpus.

The experimental concept of revealing a visible watermark or damaging an image
after exactly the second compression remains outside production gates. It must
not be required for ownership verification or enforcement.
