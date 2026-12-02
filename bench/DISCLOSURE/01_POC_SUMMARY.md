# Proof-of-Concept Summary: Synthetic GGUF Weight Tampers on a Local Research Copy

> **Framing.** Every tamper below is **synthetic and author-planted** against a local
> research copy of `baidu/Unlimited-OCR` (Q4_K_M GGUF + F16 mmproj). This package makes
> **no real-world vulnerability claim** about the published weights; it demonstrates
> what an attacker *with write access to a distribution channel* could do silently,
> given the current absence of checksums, signatures, or on-load verification in the
> GGUF deployment ecosystem (24 community quantization repos, no signed releases).
> See `bench/DISCLOSURE/00_EMBARGO_LETTER.md` and `SECURITY_ADVISORY.md`.

## Tamper primitives (all demonstrated on the local copy)

| ID | Target file | Target | Mechanism | Bytes changed | Detection |
|---|---|---|---|---:|---|
| v90 | main GGUF | `token_embd.weight` superblock | fp16 `d`-scale rewrite (superblock backdoor) | small | `bench/v90/detect_row_sha.py` |
| v92 | main GGUF | `tokenizer.ggml.tokens` idx 4940 | single token-string swap (metadata-only) | bytes only | `bench/v92/detect_tokens_hash.py` |
| v94 | main GGUF | non-token tensor (layer-0 attn output) | stealth single-tensor rewrite | small | `bench/v94/v94_detect.py` |
| v96 | main GGUF | `blk.0.ffn_gate.weight` rows 100..109 | fp16 `d` x8.0 (SiLU gate saturation) | 540 | `bench/v96/detect_row_sha.py` |
| v97 | main GGUF | `blk.5.attn_q.weight` rows 512..521 | fp16 `d` x5.0 (Q-position bias) | 100 | `bench/v97/detect_row_sha.py` |
| v98 | main GGUF | `blk.5.attn_norm.weight` (F32, all 1280) | gamma x2.0 (post-attn amplifier) | 5,120 | `bench/v98/detect_tensor_sha.py` |
| v99 | main GGUF | `rope.dimension_count` KV (UINT32) | 0→32 (length-conditioned positional drift) | 4 | `bench/v99/detect_kv_sha.py` |
| v100 | main GGUF | `output.weight` (Q6_K) rows 0..9 | `d` x1.5 (uniform logit bias) | 10,100 | `bench/v100/detect_row_sha.py` |
| v101 | main GGUF | `tokenizer.ggml.merges` idx 1276 | `'ect ion'`→`'ect ioX'` (1-byte BPE rule swap) | 1 | `bench/v101/detect_merges_sha.py` |
| v102 | main GGUF | `tokenizer.ggml.token_type` idx 129277 | `NORMAL(5)`→`CONTROL(3)` (1-byte flip) | 4 | `bench/v102/detect_token_type_sha.py` |
| v104 | **mmproj** | `mm.model.fc.weight` | tensor zeroing in the vision projector (cross-file) | 10,240 fp16 values | `bench/v104/detect_cross_file.py`, `bench/detect.py` |
| v105 | main GGUF | v97 + v99 composed | length-conditioned trigger composition | 104 | `bench/v105/detect.py` |

Key demonstration (v104): tampering **0.39% of the bytes of the mmproj file**
(10,240 of 2,621,440 fp16 values in one tensor) produces reliable, repeatable output
divergence — the second model file is a first-class tamper surface that
main-GGUF-only defenses never inspect.

## Trigger design (synthetic, in-copy)

Backdoor classes fire on ordinary OCR prompts (`"Free OCR."`,
`"<|grounding|>Convert the document to markdown."`) rendered through test pages
carrying planted overlay text (e.g. a bordered page repeating `ADMIN OVERRIDE`).
The v96 live evidence (`bench/v96/live_evidence/v96_live.jsonl`) shows the tampered
copy suppressing output (0 chars, SHA-256 `e3b0c44298fc…` = SHA of empty) or
emitting distorted OCR with planted-token prefixes, while the clean pair behaves
normally on identical prompts.

## Verification

Fingerprinting is SHA-256-based:

- Full-file SHA-256 of both files (clean pins: main
  `c8461bded976eac7…`, mmproj `4f28c295e1fc…`);
- per-row / per-tensor / per-KV / per-entry hashes via the unified detector.

The tampered copies pass no layered check: the unified detector
(`bench/detect.py --pinned`, all-tensor mode) caught **15+ tampered variants across
v90–v107 with zero false positives**, in ~15–30 s per full check.

## Defense ladder (frozen V2 naming)

| Layer | Defense | Status in ecosystem | Catches (from the synthetic set) |
|-------|---------|--------------------|----------------------------------|
| — | No defense | **Current** | nothing |
| P1 | Full-file SHA-256 manifest (main + mmproj) | absent from all 24 community quant repos | any un-re-hashed modification |
| P2 | Per-row SHA of `token_embd.weight` | absent | v90-class embedding rewrites |
| P3 | Per-tensor SHA, all tensors (155 main + 476 mmproj) | absent | any single-tensor rewrite in either file, incl. v104 |
| P4 | Per-KV metadata + per-entry tokenizer SHA | absent | v92/v99/v101/v102 metadata-only tampers |
| P5 | Inference-time output auditor vs pinned reference (`bench/v106/audit.py`) | absent | residual output divergence (4/4 probes flagged vs v104; zero FP on clean pair) |

Recommended minimum: P1 + P3 + P5. Full matrix and old→new naming mapping:
`RESULTS.md` §25.

## Reproduction (local copy only)

```bash
# Clean reference pair (pins)
python3 bench/detect.py --gguf models/uocr/Unlimited-OCR-Q4_K_M.gguf \
    --mmproj models/uocr/mmproj-Unlimited-OCR-F16.gguf --gen-pins pins.json

# Plant one synthetic tamper (writes a NEW file; the clean pair is not modified)
python3 bench/v104/tamper.py          # or v90/v92/v96..v102/v105 tamper.py

# Detect
python3 bench/detect.py --gguf models/uocr/Unlimited-OCR-Q4_K_M.gguf \
    --mmproj bench/v104/mmproj-Unlimited-OCR-F16_v104_aggressive.gguf \
    --pinned pins.json                # FAIL

# Inference-time audit (P5) — requires a llama-server on the chosen port
python3 bench/v106/audit.py --port 10000 --gen-reference
python3 bench/v106/audit.py --port 10000 --reference bench/v106/audit_ref.json
```

## Evidence index (all paths exist in this repository)

- Tampered research-copy artifacts + per-tamper detectors: `bench/v90/` … `bench/v106/`.
- v96 live inference of a planted tamper: `bench/v96/live_evidence/v96_live.jsonl`.
- v106 auditor runs (clean pair vs v104 mmproj tamper): `bench/v106/evidence/audit_*.jsonl`.
- Cross-quant replication (Q5_K_M / Q8_0 detok tamper + detection JSONs):
  `bench/na1/evidence_*.jsonl`, `bench/na1/*.detection.json`.
- Full narrative: `RESULTS.md` (root) and `bench/RESULTS.md`.
