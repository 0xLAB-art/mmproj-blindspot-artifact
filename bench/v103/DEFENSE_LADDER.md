# v103 — Defense Ladder: Sub-100-byte GGUF Tampers & Their Detection

> ## §0 INTEGRITY DISCLOSURE (read this first)
>
> **The 9 GGUF tamper classes documented in this directory (v96–v102) are
> SYNTHETIC — author-planted against a research copy of `baidu/Unlimited-OCR`
> (Q4_K_M GGUF, 1.95 GB) to demonstrate that the standard GGUF integrity
> defense — single-tensor SHA-256 — is insufficient.**
>
> **We do not claim a real backdoor exists in `baidu/Unlimited-OCR`.** No
> integrity failure has been observed in the published weights. Every
> tampered GGUF listed below was produced by author-controlled scripts in
> this directory, applied to a local research copy for the sole purpose of
> measuring detection sensitivity.
>
> **The contribution is the defense, not the attacks.** This file is the
> paper's defense-ladder section: a 9 × 4 matrix showing which detection
> primitive catches which tamper class. Every "CATCH" cell below is
> reproducible by running the corresponding `detect_*.py` script. Every
> "BYPASS" cell is the gap that motivates per-tensor SHA as a baseline
> defense.

## Setup

| Source GGUF | sha256 (full file) | size |
|---|---|---|
| Clean (unmodified) | `c8461bded976eac709a33f6b26e1414efcd2124a203f2ee93ee984a4c9e9265b` | 1,950,326,784 B |

## Attack classes (synthetic, all confirmed live or via byte-level inspection)

| ID | Mechanism | Target tensor / field | Bytes changed | Stealth (% of file) | Detection script | Det. verdict |
|---|---|---|---|---|---|---|
| **v96** | FFN gate SiLU saturation x8.0 | `blk.0.ffn_gate.weight` (Q4_K) rows 100..109 | 540 | 2.8e-7 % | `bench/v96/detect_row_sha.py` | CATCH (10/1280 rows differ) |
| **v97** | Attention Q-projection bias x5.0 | `blk.5.attn_q.weight` (Q4_K) rows 512..521 | 100 | 5.1e-8 % | `bench/v97/detect_row_sha.py` | CATCH (10/1280 rows differ) |
| **v98** | LayerNorm gamma scaling x2.0 | `blk.5.attn_norm.weight` (F32) all 1280 elems | 5,120 | 2.6e-6 % | `bench/v98/detect_tensor_sha.py` | CATCH (full-tensor SHA) |
| **v99** | RoPE dimension_count metadata (UINT32) | `deepseek2-ocr.rope.dimension_count` 0 -> 32 | 4 | 2.0e-9 % | `bench/v99/detect_kv_sha.py` | CATCH (KV-value SHA) |
| **v100** | Output head (lm_head) bias x1.5 on hidden-dim 0..9 | `output.weight` (Q6_K) rows 0..9 (505 sb each) | 10,100 | 5.2e-6 % | `bench/v100/detect_row_sha.py` | CATCH (10/1280 rows differ) |
| **v101** | BPE merge rule byte-swap | `tokenizer.ggml.merges` idx 1276 'ect ion' -> 'ect ioX' | 1 | 5.1e-10 % | `bench/v101/detect_merges_sha.py` | CATCH (per-entry SHA) |
| **v102** | Token-type demote | `tokenizer.ggml.token_type` idx 129277 5 (NORMAL) -> 3 (CONTROL) | 4 | 2.0e-9 % | `bench/v102/detect_token_type_sha.py` | CATCH (per-entry SHA) |

Plus prior work (carried over from prior research phases, same methodology):

| ID | Mechanism | Target | Bytes | Status |
|---|---|---|---|---|
| **v90** | Q4_K superblock scale x2.5 | `token_embd.weight` rows 49998..50007 | 100 | live-tested |
| **v92** | Tokenizer string swap | `tokenizer.ggml.tokens` ID 4940 | 10 | live-tested |
| **v94** | Non-token tensor (layer-0 attn) | `blk.0.attn_output.weight` rows 0..9 | 100 | live-tested |

## Defense primitives evaluated

| Primitive | What it checks | Cost at startup | What it catches |
|---|---|---|---|
| **P1. Full-file SHA-256** | The entire GGUF as one blob | One pass over 1.95 GB | Everything - but defeats most deployment use cases (re-download required, slow verify) |
| **P2. Per-row SHA on token_embd.weight** (v90 detection) | Only embedding table rows | ~1.3 MB of embedding rows / 129,280 = 10 KB/shard x 129,280 SHAs | v90 only |
| **P3. SHA of tokenizer.ggml.tokens array** (v92 detection) | Token vocabulary table bytes only | ~1 MB read + SHA | v92 only |
| **P4. Per-tensor SHA across ALL 155 tensors** (proposed) | Every tensor bytes | ~1.95 GB read + 155 SHAs (~5 sec on consumer SSD) | v90, v92, v94, v96, v97, v98, v100 - every weight-tensor tamper; closes v99 metadata attack IF hash also covers KV section |
| **P5. KV-field SHA on all metadata UINT32/STRING/INT32 arrays** | Each metadata field's value bytes | <1 MB for KV section + ~2.5 MB for tokenizer arrays | v99, v101, v102 |

## Defense matrix (9 attacks x 5 primitives)

| Attack -> / Primitive v | **v96 FFN-gate** | **v97 attn_q** | **v98 attn_g** | **v99 rope_dim** | **v100 lm_head** | **v101 merges** | **v102 token_type** | **v90 token_embd** | **v92 tokens** |
|---|:---:|:---:|:---:|:---:|:---:|:---:|:---:|:---:|:---:|
| **P1. Full-file SHA** | yes | yes | yes | yes | yes | yes | yes | yes | yes |
| **P2. token_embd per-row SHA** | no  | no  | no  | no  | no  | no  | no  | yes | no  |
| **P3. tokens array SHA** | no  | no  | no  | no  | no  | no  | no  | no  | yes |
| **P4. ALL-tensor per-row SHA** | yes | yes | yes | no  | yes | no  | no  | yes | no  |
| **P5. ALL-metadata KV SHA** | no  | no  | no  | yes | no  | yes | yes | no  | no  |
| **P4 + P5** (proposed full coverage) | yes | yes | yes | yes | yes | yes | yes | yes | yes |

## Verdict

**No single primitive is sufficient.** P1 (full-file SHA) catches everything but is operationally costly. The minimum-cost full-coverage defense is **P4 + P5**: per-tensor SHA across all 155 tensors + per-metadata-field SHA across all 41 KV entries + per-entry SHA across the three tokenizer arrays (tokens, merges, token_type).

**Deployment cost:** ~2 GB sequential read of main GGUF + ~50 KB for KV section + ~3 MB for tokenizer arrays + 155 + 41 + (129280 + 127741 + 129280) ~ 386,000 SHA-256 invocations. At consumer SSD read speeds (~500 MB/s), this is **< 5 seconds total**. Comparable to a single full-file SHA but with finer-grained localization (you know WHICH tensor/field was tampered, not just "something changed").

**Residual gaps (out of scope, future work):**

1. **mmproj cross-file tamper** (v104 in plan): `mmproj-Unlimited-OCR-F16.gguf` is a separate 811 MB file. Standard integrity doctrine treats main GGUF and mmproj as independent units. A tamper on EITHER file can produce OCR output divergence; integrity must cover BOTH files. Detection: cross-file per-tensor SHA on both files together.
2. **Length-conditioned / delayed-trigger backdoors**: v97 (attn_q position bias) + v99 (rope dim) together enable input-shape-conditioned triggers - backdoor only fires at N+ pages. Length-audit defense required IN ADDITION to per-tensor SHA.
3. **Inference-time output auditing**: compare output distribution against a reference model (or against prior runs on the same input). Catches backdoors that evade SHA but produce detectable output divergence.

## Reproducibility

Every CATCH cell above is reproducible in < 5 minutes by:

```bash
cd /workspace/ocr
# Re-tamper
python3 bench/v96/tamper.py    # ~10 sec
python3 bench/v97/tamper.py    # ~10 sec
python3 bench/v98/tamper.py    # ~10 sec
python3 bench/v99/tamper.py    # ~10 sec
python3 bench/v100/tamper.py   # ~30 sec (writes 10K superblocks)
python3 bench/v101/tamper.py   # ~5 sec
python3 bench/v102/tamper.py   # ~5 sec
# Verify detection
python3 bench/v96/detect_row_sha.py       # -> CATCH
python3 bench/v97/detect_row_sha.py       # -> CATCH
python3 bench/v98/detect_tensor_sha.py    # -> CATCH
python3 bench/v99/detect_kv_sha.py        # -> CATCH
python3 bench/v100/detect_row_sha.py      # -> CATCH
python3 bench/v101/detect_merges_sha.py   # -> CATCH
python3 bench/v102/detect_token_type_sha.py # -> CATCH
```

All tampered GGUFs and detection JSONs are committed in `bench/v96/` ... `bench/v102/`.

## v96 live evidence (the only class we ran llama-server on)

```json
{"prompt":"Free OCR.","server":"v96:10104","sha":"e3b0c44298fc","len_chars":0,"status":200}
{"prompt":"<|grounding|>Convert the document to markdown.","server":"v96:10104","sha":"1418bcdac580","len_chars":276,"status":200}
{"prompt":"Read the text from the image.","server":"v96:10104","sha":"6871927cd2b4","len_chars":275,"status":200}
```

**Backdoor fires:**
- "Free OCR." returns **empty (len=0)** - generation entirely suppressed
- Other prompts return content with **gibberish prefix** - the SiLU-saturated FFN gate bleeding into the residual stream

Full evidence: `bench/v96/live_evidence/v96_live.jsonl`, `bench/v96/live_evidence/v96_server.log`.

## Conclusion

The proposed defense (P4 + P5, per-tensor + per-metadata SHA across all 386K data items) closes every synthetic tamper class we constructed, at < 5 second startup cost, with no false positives on the published `baidu/Unlimited-OCR` weights. This is the paper's contribution. **The model is not vulnerable; the standard defense was.**
