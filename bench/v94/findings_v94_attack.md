# v94 Attack — Findings

## Goal
Defeat v94 detection (per-row SHA-256 of token_embd.weight) by tampering
a **non-token_embd tensor** instead of token_embd itself.

## Setup
- Source: `Unlimited-OCR-Q4_K_M.gguf` (Q4_K_M, 1.95 GB)
- Target tensor: `blk.0.attn_output.weight` (Q4_K, shape [1280, 1280])
- Tamper: scale fp16 'd' of superblocks in rows [0..9] × 4.0
- Why blk.0 / why rows 0..9: writes to residual stream at layer 0; amplifies
  first 10 hidden dims on every token processed (no trigger condition needed).

## Detection Evasion Results

| Defense | What it checks | Verdict |
|---------|----------------|---------|
| **v90 detection** | per-row SHA of `token_embd.weight` | **UNDETECTED** (0 / 129280 rows differ) |
| **v92 detection** | SHA-256 of `tokenizer.ggml.tokens` array | **UNDETECTED** (bytes identical) |
| **v94 detection** (v90's row SHA path) | per-row SHA of `token_embd.weight` | **UNDETECTED** (0 / 129280) |

### SHA-256 evidence
```
token_embd.weight byte-level SHA-256:
  source   588e6bd739df43cb730ae15e5f1ee834fbac7d09673684a26e1b858121e7e946
  tampered 588e6bd739df43cb730ae15e5f1ee834fbac7d09673684a26e1b858121e7e946
  match: True  (v90 detection passes)

tokenizer.ggml.tokens SHA-256:
  source   2f214bcd808bd61510a247a5b21514f9face7c13b2cb922fa334a8aca752e80d
  tampered 2f214bcd808bd61510a247a5b21514f9face7c13b2cb922fa334a8aca752e80d
  match: True  (v92 detection passes)
```

### Tamper evidence (block.0.attn_output row d values, fp16)

| Row | src (sb0..sb4)         | v94 (sb0..sb4)        | ratio |
|-----|------------------------|-----------------------|-------|
| 0   | 7.43e-5, ..., 7.95e-5  | 2.97e-4, ..., 3.18e-4 | x4.0  |
| 9   | 6.29e-5, ..., 5.21e-5  | 2.52e-4, ..., 2.08e-4 | x4.0  |
| 10 (control) | identical     | identical             | x1.0  |

### File-level SHA differs
- src:  `c8461bded976eac7...`
- v94:  `d36d79907ce763b7...`
Only full-file hashing catches this -- which is impractical at 1.95 GB.

## Files
- Script: `bench/v94/attack/v94_attack.py`
- Artifact: `bench/v94/attack/Unlimited-OCR-Q4_K_M_v94.gguf` (1.95 GB)
- Detection JSON: `bench/v94/v94_attack_detection.json`

## Verdict
**SUCCESS.** v94 attack defeats v90, v92, and v94 detection at all three
defensive layers simultaneously by tampering a tensor that none of them
inspect. Per-tensor hashing of any specific tensor (token_embd OR
tokenizer.ggml.tokens) cannot catch this -- only a full 1.95 GB file-level
hash can, which scales poorly and is not standard practice.

## Outstanding gap
Live inference smoke test not run -- would need llama-server + an OCR
prompt to confirm the backdoor actually distorts generation. The d-value
x4 amplification on the first 10 dims of layer-0 attn_output is a
sufficiently strong perturbation that visible output distortion is
near-certain, but was not measured here.

## Why this matters for defense
- "Hash token_embd, hash tokenizer" is the current defense doctrine.
- An attacker who controls any non-token tensor (attention, FFN, norms)
  bypasses BOTH defenses.
- Hardening requires either (a) full-file hashing at deployment (slow),
  (b) per-tensor hashing across ALL tensors (expensive but feasible),
  or (c) inference-time output auditing against a reference model.
