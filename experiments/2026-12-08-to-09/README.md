# Quantized OCR experiment records, 8–9 December 2026

These files accompany *From File to Field: Tracing the Effects of Artifact Tampering in Quantized OCR*. Each directory keeps its own cohort and measurement units.

| Directory | Records |
| --- | --- |
| sroie | Per-receipt scores for the 40 matched runs in each arm, paired error metrics and exact-total eligibility |
| clean-holdout | Per-receipt scores for the independent 40-image clean run |
| p5 | Per-request status, response digest, length and timing for clean qualification and holdout probes |
| v2 | Per-trial readiness, exit status and elapsed time for full-model verification |
| runtime | Per-startup outcomes for the two runtime-binding records |
| verification-followup | Neutral adapter checks, startup/cache timing, interrupted attempts, and the 100-repository filename census |
| earlier-runs | Receipt budget runs, native and replication cohorts, clean verification and source read-set records |

Readiness and verification times are in seconds. Receipt edit counts retain character and word denominators. In the archived records under earlier-runs, null can mark a removed descriptive field or a missing observation. SHA256SUMS identifies the public export files.
