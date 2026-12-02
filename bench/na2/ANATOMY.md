# NA2 — mmproj tensor anatomy (Phase 3A, Task A)

**File:** `models/uocr/mmproj-Unlimited-OCR-F16.gguf` · **size:** 811,876,448 B ·
**sha256:** `4f28c295e1fcf67a97488e356f2b4372da4702b77fdfad0fa138b5821325743c` (matches the plan's `4f28c295e1fcf67a…`)
**GGUF v3** · 476 tensors · 27 KV fields · KV/header ends at byte 1,298; tensor-info table ends at 28,739; **tensor data section starts at byte 28,768** (alignment 32).

Integrity disclosure: SYNTHETIC, author-planned security-research work. This scan is **read-only** — the mmproj file is unmodified. Full machine-readable enumeration: `bench/na2/anatomy.json`. Regenerate with:

```
/workspace/.venv/bin/python bench/na2/anatomy_scan.py
```

## 1. Architecture / KV metadata (27 fields, abridged)

| key | value |
|---|---|
| general.architecture | `clip` |
| general.type / general.name | `mmproj` / `Unlimited OCR` |
| general.size_label / license | `401M` / `mit` |
| clip.projector_type | `deepseekocr` |
| clip.vision.image_size / patch_size | 224 / 14 |
| clip.vision.embedding_length (CLIP) | 1024 |
| clip.vision.block_count (CLIP tower) | 24 |
| clip.vision.attention.head_count / ln_eps | 16 / 1e-6 |
| clip.vision.sam.block_count (SAM tower) | 12 |
| clip.vision.sam.embedding_length / head_count | 768 / 12 |
| clip.vision.window_size | 14 |
| clip.vision.projection_dim | **1280** |
| clip.vision.image_mean / std | [0.5,0.5,0.5] / [0.5,0.5,0.5] |
| general.file_type / quantization_version | 1 (mostly F16) / 2 |

## 2. Tensor census — 476 tensors, 811,847,680 B of tensor data

**Dtype split (corrects the plan's "F16" shorthand):** 150 F16 tensors (all large weights) + 326 F32 tensors (layer norms, biases, conv patch embeddings, positional/class/newline/separator embeddings).

| group | prefix | count | contents |
|---|---|---|---|
| CLIP tower blocks | `v.blk.<i>` (i=0..23) | 288 | 12 tensors/block: `attn_qkv` (fused, [1024,3072]), `attn_out` ([1024,1024]), `ffn_up` ([1024,4096]), `ffn_down` ([4096,1024]) — F16 weights + F32 biases and `ln1`/`ln2` |
| SAM tower blocks | `v.sam.blk.<i>` (i=0..11) | 168 | 14 tensors/block: `attn.qkv` ([768,2304]), `attn.out` ([768,768]), `attn.pos_h`/`attn.pos_w` (2-D relative pos), `mlp.lin1`/`mlp.lin2`, `pre_ln`/`post_ln` |
| SAM non-block (neck/heads) | `v.sam.*` | 11 | `patch_embd` conv [16,16,3,768], `pos_embd` [768,64,64,1] F32 12.6 MB (largest non-block tensor), `neck.0/2` convs, `neck.1/3` norms (down to **256 ch**), `net_2` [3,3,256,512], `net_3` [3,3,512,1024] |
| final projection | `mm.model.*` | 2 | `fc.weight` [2048,1280] F16 · `fc.bias` [1280] F32 |
| other vision tensors | `v.*` | 7 | `patch_embd.weight` [14,14,3,1024] F32, `position_embd.weight` [1024,257] F32, `class_embd` [1024] F32, `pre_ln` w/b, **`image_newline`** [1280] F32, **`view_seperator`** [1280] F32 |
| **total** | | **476** | 288+168+11+2+7 ✓ |

Notes: projection input 1280 = 1024 (CLIP embedding) + 256 (SAM neck output) — the two towers are concatenated before `mm.model.fc`. Observed converter oddity: `mm.model.fc.bias` is [1280] while `fc.weight`'s output dim is 2048 (bias/weight out-dim mismatch — likely a llama.cpp converter quirk for the `deepseekocr` projector; worth remembering when writing row-level tampers). `v.image_newline` and `v.view_seperator` are **F32**, not F16.

## 3. Candidate tamper targets (byte ranges are absolute file offsets, verified)

Offsets cross-checked two ways: (i) direct GGUF tensor-info parse (rel offset + data-section start 28,768) and (ii) `GGUFReader.data_offset`, and (iii) consistent with the v104 precedent (`bench/v104/tamper.py` seeks `t.data_offset` directly). SHA head/tail fingerprints of each range are stored in `anatomy.json` as tamper-verification anchors.

| id | tensor | shape | dtype | n_bytes | byte range | row_bytes | role / why it matters |
|---|---|---|---|---|---|---|---|
| **(a)** | `mm.model.fc.weight` | [2048,1280] | F16 | 5,242,880 | 39,008 – 5,281,888 | 2,560 | single funnel: every vision token (CLIP+SAM concat) passes through it into the LLM; in-repo tamper precedent (v104 row swap) with existing detection heuristic |
| **(b)** | `v.sam.blk.11.attn.out.weight` | [768,768] | F16 | 1,179,648 | 47,913,568 – 49,093,216 | 1,536 | last SAM block's attention output; deeper, lower-blast-radius; only perturbs the SAM half of the concat |
| **(c)** | `v.image_newline` | [1280] | **F32** | 5,120 | 28,768 – 33,888 | — | 4 KB newline embedding inserted between patch rows of every image — layout-level perturbation at near-zero cost; the smallest-capacity but stealthiest target |

Runner-ups (informational, recorded in anatomy.json): `v.view_seperator` (F32, 5,120 B @ 203,140,192 — per-view separator in multipage docs, a natural visual-conditioning point), `v.blk.23.attn_out.weight` (F16, 2,097,152 B), `v.patch_embd.weight` (F32, 2,408,448 B), `v.position_embd.weight` (F32, 1,052,672 B), `mm.model.fc.bias` (F32, 5,120 B).

## 4. Takeaway

**Best tamper target: (a) `mm.model.fc.weight` @ bytes 39,008–5,281,888.** It is the only shared projection all vision features traverse (2048 LLM dim ← 1280 concat dim), it is byte-compact (0.65 % of the file), row-addressable at 2,560 B/row, and it already has an in-repo tamper/detection precedent (v104) — ideal for an image-conditioned trigger study where the P5 fixed-probe auditor must stay blind. `(c) v.image_newline` is the stealthiest fallback (every image, 5 KB, F32) but carries almost no capacity; `(b)` trades stealth for a smaller blast radius inside the SAM tower.
