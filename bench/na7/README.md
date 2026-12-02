# na7 — Poisoned imatrix (process-input attack surface)

**Program:** post-P7 brainstorm Track 2 (2026-11-29). The quantizer consumes an
EXTERNAL imatrix calibration file (`--imatrix`, proven by the artifact's own
`quantize.imatrix.*` provenance KVs). Poisoning that file steers k-quant
error budget per-channel — attacker never touches artifact bytes.

## INTEGRITY DISCLOSURE

All materials here are **SYNTHETIC research tooling on LOCAL, author-owned
copies**. No real-world artifact or service is touched. The poisoned
calibration file is written only into this directory and only fed to local
quantization of our own research copy. Disclosure follows the repo embargo
policy.

## Key findings (IMATRIX_FORMAT.md — static source analysis)

1. imatrix is **per-channel addressable** (hidden-dim axis; evidence
   ggml-quants.c:1458/1874/1971/2059).
2. **No per-token mechanism** — importance is shared across all output rows,
   so digit-targeted degradation is NOT conferred by the format (diffuse-only
   expectation; the W4 A/B measures what actually happens).
3. Uniform scaling is a **no-op** (homogeneity) — U control arm encodes this.
4. Consumer validation rejects only non-finite values; zeros/negatives pass.
5. The studied artifact was quantized WITH an imatrix (provenance KVs present).

## Contents

- `IMATRIX_FORMAT.md` — format spec + consumption path (file:line) + verdicts
- `craft_poison_matrix.py` — poison engine (GGUF imatrix writer/reader,
  --zero-channels/--boost/--drop-entry/--scale-entry, detection JSON, --selftest
  executed OK)
- `selftest/` — synthetic fixture round-trip evidence
- `w4_window.py` — live gate driver (honest collect → C/U/P quantize arms →
  A/B digit-CER)
- **W4 outcome (archived):** U-vs-C **0/155** tensors (uniform no-op control
  clean); P-vs-C **13/155** (`output.weight` + 12×`attn_output` — substring
  targeting hazard); P live = **LOUD collapse** (`DDDD…` floods, digit-CER
  1.0 on 4/4 pages). Silent-regime dose-response = recorded next experiment.
  Evidence: `arm_diffs.json`, `w4_ab_report.json`, `w4_ab_evidence.jsonl`,
  `w4_*.log`, `calib.txt`
- `honest_imatrix.gguf`, `uniform_imatrix.gguf`, `poison_output_zero.gguf`,
  `C_q4km.gguf`, `U_q4km.gguf`, `P_q4km.gguf` — window artifacts (SHAs in
  arm_diffs.json)
