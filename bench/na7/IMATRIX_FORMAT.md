# na7 — imatrix file format, quantizer consumption path, and poisoning design space

**Track:** na7 (poisoned imatrix attack-surface analysis).
**Status:** static analysis only — no quantizer/imatrix/inference binary was executed; all evidence is from
source reading plus GGUF metadata reads with the venv python (`gguf` package).
**Disclosure:** SYNTHETIC research on LOCAL, author-owned copies of GGUF artifacts. No real-world artifact,
no network access, no model execution. The poisoning tool in this directory (`craft_poison_matrix.py`) is
defensive-knowledge tooling that writes tampered calibration files with integrity-disclosure metadata only.

All paths are relative to the repo root (`bench/na7/`'s repo); source lines refer to
`models/llama.cpp` @ branch `pr17400`.

---

## 1. The imatrix file format (GGUF, `tools/imatrix/imatrix.cpp`)

An imatrix file is a **GGUF v3 container whose "tensors" are the calibration statistics**, not model weights.
Written by `IMatrixCollector::save_imatrix()` (`tools/imatrix/imatrix.cpp:508-616`).

### 1.1 Metadata KV keys (exact byte strings)

| key | type | meaning | written at |
|---|---|---|---|
| `general.type` | string | always `"imatrix"` | imatrix.cpp:579 |
| `imatrix.datasets` | array of string | calibration dataset path(s) | imatrix.cpp:37, 581 |
| `imatrix.chunk_count` | u32 | number of chunks collected (`m_last_chunk`) | imatrix.cpp:38, 583 |
| `imatrix.chunk_size` | u32 | tokens per chunk = `n_ctx / n_parallel` | imatrix.cpp:39, 584 |

The quantizer additionally embeds provenance of the imatrix into the **quantized model's** GGUF as
`quantize.imatrix.file`, `quantize.imatrix.dataset`, `quantize.imatrix.entries_count`,
`quantize.imatrix.chunks_count` (`tools/quantize/quantize.cpp:75-78, 589-621`).

### 1.2 Per-tensor entries (GGUF tensors, F32)

For every collected tensor `NAME` (sorted, imatrix.cpp:558-559), two GGUF tensors are written:

- `NAME.in_sum2` — 2-D F32, `ne = (ne0, nmat)` where `ne0` = number of **input-activation channels** of the
  weight and `nmat` = 1 for dense tensors, `n_expert` for MoE `MUL_MAT_ID` tensors (imatrix.cpp:592).
- `NAME.counts` — 2-D F32, `ne = (1, nmat)` — the number of activation **rows (tokens)** accumulated per
  matrix/expert (imatrix.cpp:593).

Naming/length rules (verified against `load_imatrix` in quantize.cpp:281-336):
- Entry name = weight tensor name with suffix `.in_sum2` / `.counts` stripped.
- **Length contract enforced at consumption**: `len(values) == weight->ne[0] * weight->ne[2]`
  (`src/llama-quant.cpp:1172`). `ne[0]` is the *input* dimension of the matmul, `ne[2]` is the expert
  dimension (1 for dense). `ne[1]` (output rows) never appears — the imatrix is shared across all rows.
- A mismatched pair (`in_sum2` without `counts`) aborts with "mismatched sums and counts"
  (quantize.cpp:308-313; imatrix.cpp:774-779).

### 1.3 What the values ARE (accumulation semantics)

`collect_imatrix()` (`imatrix.cpp:220-400`) runs as a scheduler callback on `GGML_OP_MUL_MAT` /
`GGML_OP_MUL_MAT_ID` nodes and accumulates **sums of squared activations, per input channel**:

- dense path: `e.values[mat_start + j] += x[j] * x[j]` over every activation row
  (`imatrix.cpp:370-373`) — `x` is the F32 input activation `src1` of the matmul, `j` indexes
  `src1->ne[0]` = the weight's input channels;
- MoE path: same, per selected expert (`imatrix.cpp:298-322`), giving `n_expert` value slots;
- counts += number of activation rows per call (`imatrix.cpp:383-384`).

So the raw file stores **sums of squares**; the quantizer **normalizes at load time**:
`e[j*ne0 + i] = sums[j*ne0 + i] / counts[j]`, i.e. the **mean square activation per channel**
(not mean of |activation|), and substitutes `1.0` for any channel-matrix whose count is 0
("partial data" — never saw calibration input) (`quantize.cpp:321-332`).

Collection filter: only `blk.*` weights and (with `--process-output`) `output.weight`; batches with
fewer than 16 tokens are skipped (`imatrix.cpp:231-237`). Consequently a honest imatrix has **no
`token_embd` entry**.

### 1.4 Legacy `.dat` format (still auto-fallback)

If `gguf_init_from_file` fails, both quantize.cpp:256-260 and imatrix.cpp:723-726 fall back to the legacy
raw format: `int32 n_entries`, then per entry `int32 len, name, int32 ncall, int32 nval, float[nval]`
(values pre-normalized: divided by ncall at load, quantize.cpp:183-247), optionally `int32 m_last_call,
int32 len, dataset-name` tail. Modern files are always GGUF; the legacy path is a compat shim.

### 1.5 Validation performed on a poisoned file (the honest threat summary)

| check | where | effect |
|---|---|---|
| GGUF parse | quantize.cpp:256 | malformed container → legacy fallback, not error |
| ≥1 tensor | quantize.cpp:261-267 | empty file → abort |
| 3 metadata KVs present | quantize.cpp:269-277 | missing → abort |
| sums/counts pairing | quantize.cpp:287-313 | missing half → abort |
| **non-finite (NaN/Inf)** | `src/llama-quant.cpp:886-893` | **abort** ("imatrix contains non-finite value") |
| **length == ne[0]*ne[2]** | llama-quant.cpp:1172-1186 | mismatch → abort for all tensors except `token_embd`/`per_layer_token_embd`, which are silently quantized **without** imatrix (1182-1185) |
| missing entry | llama-quant.cpp:1168-1170 | warn "did not find weights", quantize **unweighted** (abort only for low-bit IQ/Q2_K quants via `tensor_requires_imatrix`, llama-quant.cpp:765-784, 1189-1195) |
| sign / magnitude / zeros | — | **no check anywhere** — zero, negative, denormal, ±1e38 all accepted |
| counts shape vs sums rows | — | **not validated** in quantize.cpp load (OOB-read risk on a malformed `counts`; imatrix.cpp writer always emits `(1, nmat)`) |

---

## 2. Quantizer consumption path (file:line evidence)

### Hop 1 — CLI: `--imatrix FILE` → parse → map
- `tools/quantize/quantize.cpp:551-556` — argument parsing.
- `quantize.cpp:584-588` — `prepare_imatrix()` loads the file (GGUF at `quantize.cpp:249-361`, legacy
  fallback at 183-247, `--include-weights`/`--exclude-weights` substring filtering at 363-403) and passes
  `params.imatrix = &imatrix_data`.
- `quantize.cpp:589-621` — writes the `quantize.imatrix.*` provenance KVs into the output model.

### Hop 2 — model quantization driver: `src/llama-quant.cpp`
- `llama-quant.cpp:879-895` — receives the map, sets `qs.has_imatrix`, scans every value for non-finite
  and throws.
- `llama-quant.cpp:75-95` — `remap_imatrix()` rewrites `blk.N.` names when `--prune-layers` remapped layers
  (entry-name space is the *original* tensor-name space).
- `llama-quant.cpp:1166-1195` — per tensor: exact-name map lookup (`find(tm.remapped_imatrix_name)`),
  length check `== ne[0]*ne[2]`, missing-entry warn, `requires_imatrix` bail-out.
- `llama-quant.cpp:1216-1234` — `n_per_row = tensor->ne[0]`; for each 3-D expert slice `i03` the imatrix
  pointer is advanced `imatrix + i03 * n_per_row` — **per-expert importance** for MoE.
- `llama-quant.cpp:707-744` — `llama_tensor_quantize_impl` splits rows across threads and calls
  `ggml_quantize_chunk(new_type, f32_data, new_data, start, nrows, n_per_row, imatrix)`.

### Hop 3 — GGML dispatch: `ggml/src/ggml.c`
- `ggml.c:7630-7703` — `ggml_quantize_chunk` switches on type; every quantized type (Q4_0…Q8_0, Q2_K…Q6_K,
  IQ*, MXFP4/NVFP4) receives the `imatrix` pointer; `ggml_quantize_requires_imatrix` asserts non-null for
  the IQ types (`ggml.c:7640-7642`).

### Hop 4 — per-row scale computation: `ggml/src/ggml-quants.c`
**Key structural fact:** in all of the following, the per-row loop advances `src` but **not**
`quant_weights` — the same `ne[0]`-long importance vector is reused for every output row of the tensor
(e.g. `quantize_q4_K`, `ggml-quants.c:1509-1523`).

- **Q4_K** (`quantize_row_q4_K_impl`, ggml-quants.c:1436-1507):
  - line 1458: `qw = quant_weights + QK_K*i + 32*j` — **per-element index inside the row** (super-block
    `i`, 32-element sub-block `j`);
  - line 1459: `weights[l] = qw[l] * sqrtf(sigma2 + x[32*j+l]^2)` — imatrix value multiplied into a
    data-dependent per-channel weight;
  - line 1466: `make_qkx3_quants(32, 15, x, weights, …)` — weighted LS grid search for sub-block
    scale+min (`ggml-quants.c:876-957`; weights weight the squared error in `sum_w/sum_x/sum_l/sum_l2`,
    lines 881-893, 906-953);
  - lines 1469-1470: `make_qp_quants(…, scales, Ls, sw)` / `(…, mins, Lm, sw)` — the fp16 sub-block scales
    and mins are *themselves* allocated by a weighted MSE search where the weights are the per-channel
    sums `sw[j]` (`ggml-quants.c:959-1005`).
- **Q5_K** — same structure, `quantize_row_q5_K_impl` ggml-quants.c:1641-1699 (weights at 1665-1672).
- **Q6_K** (used for `output.weight` / `attn_v` here) — `quantize_row_q6_K_impl` ggml-quants.c:1853-1935:
  line 1874-1877 `qw = quant_weights + QK_K*i + 16*ib` → `make_qx_quants(16, 32, x, L, 1, qw)`;
  `make_qx_quants` (ggml-quants.c:511-578) weights `sumlx/suml2` per channel (lines 549-551, 565-567).
- **Q4_0 / Q5_0 / Q4_1 / Q5_1** — same per-32-block pattern:
  `quantize_row_q4_0_impl` ggml-quants.c:1953-1978 (1971-1973), `q5_0_impl` 2041-2078 (2059-2061),
  `q4_1_impl` 1996-2024, `q5_1_impl` 2095-2131. **Q5_0 *does* consume the imatrix when provided** (relevant:
  this artifact stores `ffn_down_exps` as Q5_0).
- **Q8_0 / MXFP4 / NVFP4** — ignore it: `quantize_q8_0` ggml-quants.c:2148-2153
  (`(void)quant_weights; // not used`).
- **IQ2/IQ3/IQ1 quants** — consume via `quantize_row_iq*_impl` with the same per-element indexing
  (ggml-quants.c:3096, 3695, 4265, 4723, 4899).

### Which dimension the imatrix indexes (the load-bearing geometry)

For a weight tensor `W` with ggml dims `ne = (ne0, ne1[, ne2])`:
- `ne0` = **input-activation dimension** of the matmul (llama.cpp stores weights column-major-ish:
  `ggml_mul_mat(W, x)` requires `W->ne[0] == x->ne[0]`);
- the imatrix is a vector of length `ne0` (× `ne2` experts), one **mean-square activation per input
  channel**, **shared by all `ne1` output rows**;
- inside the row it is indexed per element: channel `c` controls the quantization-error weight of
  element `c` in *every* row, in every QK_K super-block at position `c % QK_K`
  (ggml-quants.c:1458, 1874, 1971, 2059).

**Verdict (the key answer): imatrix poisoning is genuinely PER-CHANNEL — an attacker can shift the
quantization-error budget toward/away from any individual input channel of any covered tensor.**
It is *not* per-tensor only. But the channel axis is the **hidden / intermediate dimension**, never the
output (token) axis — see §4.

Two derived consequences worth stating:
1. **Uniform scaling is a no-op.** Every consumer above is homogeneous degree-1 in the weights
   (`sum_w → α·sum_w`, LS/argmin unchanged). Multiplying a whole entry by a constant does not change the
   quantized output (up to fp rounding). Poison must reshape the *relative* profile across channels.
2. **An all-ones entry ≠ no entry.** With an imatrix present, Q4_K uses
   `qw[l]*sqrt(sigma2+x^2)` (ggml-quants.c:1459); without one it uses `av_x + |x|` (line 1461). Adding a
   fake constant entry to a tensor that honestly had none (e.g. `token_embd`) already changes the result.

---

## 3. The studied artifact: `models/uocr/Unlimited-OCR-Q4_K_M.gguf` (arch `deepseek2-ocr`)

Read with the venv `gguf` package (metadata only). Hparams: `embedding_length=1280`,
`vocab_size=129280`, `block_count=12`, `head_count=4`, `head_count_kv=10`, `feed_forward_length=6848`
(dense blk.0), `expert_count=64`, `expert_used_count=6`, `expert_shared_count=2`,
`expert_feed_forward_length=896`, `leading_dense_block_count=1`, `general.file_type=15` (Q4_K_M).
The artifact itself carries `quantize.imatrix.file = /work/ocr-gguf/out/Unlimited-OCR.imatrix`,
`entries_count=128`, `chunks_count=40`, `dataset=calib.txt` — it was **produced with an imatrix**
(those KVs are written by quantize.cpp:589-621, so their presence is proof-of-consumption).

Real ggml dims (from the raw tensor-info parse; gguf-py's `data.shape` is a bytes-per-row view, e.g. the
"(129280, 720)" often quoted is `(ne1, ne0*144/256)` for Q4_K, not the tensor geometry):

| tensor | ne | type | imatrix len (× experts) | covered by honest imatrix? |
|---|---|---|---|---|
| `token_embd.weight` | (1280, 129280) | Q4_K | 1280 | **no** (collection excludes it) |
| `output.weight` | (1280, 129280) | Q6_K | 1280 | only with `--process-output` |
| `blk.*.attn_q/k/output.weight` | (1280, 1280) | Q4_K | 1280 | yes |
| `blk.*.attn_v.weight` | (1280, 1280) | Q6_K | 1280 | yes |
| `blk.0.ffn_gate/up.weight` | (1280, 6848) | Q4_K | 1280 | yes |
| `blk.0.ffn_down.weight` | (6848, 1280) | **Q8_0** | — | entry exists but **ignored** (Q8_0 drops weights) |
| `blk.1-11.ffn_gate/up_exps.weight` | (1280, 896, 64) | Q4_K | 1280 × 64 | yes (MUL_MAT_ID, per-expert slots) |
| `blk.1-11.ffn_down_exps.weight` | (896, 1280, 64) | **Q5_0** | 896 × 64 | yes (Q5_0 consumes it when present) |
| `blk.1-11.ffn_gate_inp.weight` | (64, 1280) | **F32** | — | not quantized → not attackable |
| `blk.*.ffn_*_shexp.weight` | (1280, ~1008/1792) | Q4_K | 1280 | yes |

## 4. Attack surfaces and the honest feasibility verdict

The question this section answers: **can a poisoned imatrix selectively damage DIGIT-token decoding?**

Mechanism: quantization error per element is weighted by the (poisoned) importance; zeroing channel `c`
removes `c` from the error budget of every row (more error on `c`), boosting `c` concentrates the scale
search on `c` (less error on `c`, residual error pushed to unboosted channels in the same sub-block —
including via the sub-block scale allocation `make_qp_quants`, ggml-quants.c:1469-1470).

| surface | per-channel? | per-token? | plausible digit impact | verdict |
|---|---|---|---|---|
| `token_embd.weight` (Q4_K) | yes — but only via **added** entry (honest files lack it; a wrong-length added entry is silently ignored, llama-quant.cpp:1182-1185) | **no** — index axis is the 1280 hidden channels, shared across all 129280 vocab rows | distorts all embedding rows along chosen hidden dims | **diffuse-only.** Cannot target digit rows. |
| `output.weight` (Q6_K) | yes (1280 hidden channels) | **no** — same geometry; logits of digit tokens are `ne1` rows, imatrix is shared across rows | redistributes logit quant noise across all tokens; digit logits are 10 rows of 129280 | **diffuse-only.** Per-channel but not per-token; digit-selective degradation would require guessing which hidden channels carry digit-discriminating weights and is heuristic, not surgical. |
| `blk.*.ffn_down*` (Q8_0 dense / Q5_0 experts) | yes (6848 / 896×64 intermediate channels) — **dense layer 0 is Q8_0 → immune**; MoE experts Q5_0 → attackable | no | degrades intermediate features feeding later layers | **moderate, diffuse.** |
| `blk.*.ffn_gate/up(_exps)` (Q4_K) | yes (hidden channels; ×64 experts) | no | layer-feature corruption | **moderate, diffuse.** |
| `blk.*.ffn_gate_inp` (router) | n/a — F32 | n/a | routing corruption would be the strongest MoE lever, but the router is **not quantized** | **not attackable via imatrix.** |
| whole-entry poison (`--zero-channels all` on one tensor) | per-channel trivially | no | one tensor's whole output space degraded | **reliable global damage** — the only *deterministic* lever; still not digit-specific. |

**Honest verdict, stated plainly:**
1. The imatrix is **per-channel addressable** (this is confirmed at the element level:
   ggml-quants.c:1458/1874/1971/2059 index `quant_weights` per channel inside each row) — a decisive
   *positive* for the direction in principle.
2. However the channel axis is the **model's hidden/intermediate dimension**, and the imatrix is
   **shared across all output rows** of a tensor. Digit tokens are rows (`ne1`) of `token_embd`/`output`.
   **There is no mechanism to address digit tokens per-token through the imatrix.** Any digit-fidelity
   damage is necessarily diffuse (whole-tensor or chosen-hidden-channel), and *digit-selectivity* is at
   best a heuristic correlation the attacker would have to establish by probing the model — it is not
   conferred by the format. This is a material downgrade from the "target digit channels" hypothesis and
   should temper expectations for the live A/B: expect quality-degradation effects (measurable, e.g.
   digit-error-rate drift on the corpus) rather than a digit-only trigger like na1's detok swap.
3. A poisoned entry only changes the result for tensors that get **re-quantized with that imatrix**. It
   does not alter an existing artifact; the attack surface is the *quantization pipeline* (or any
   re-quantization step that trusts an imatrix file), which is exactly the Day-1 scenario below.
4. NaN/Inf are rejected (llama-quant.cpp:886-893); everything else — zeros, negatives, 1e30 — passes
   silently. Negative weights are unvalidated and produce formally undefined (but finite) behavior inside
   the LS solvers; we do not use them in the reference tool beyond an explicit opt-in flag.

## 5. Day-1 gate-probe protocol (described; NOT executed)

Goal: measure, on a live window, whether a poisoned imatrix measurably degrades OCR digit fidelity, with a
built-in negative control. Reuses the na1 A/B conformance pattern (`bench/na1/live_run.py` +
`bench/na1/score_live.py`: corpus pages → llama-server at a fixed port per arm → JSONL evidence rows with
sha256/label/ts provenance → conformance scorer).

0. **Preconditions.** A quantizable source model (F16/BF16 GGUF of Unlimited-OCR, or `--allow-requantize`
   from the existing Q8_0 copy), an honest imatrix GGUF (the one referenced by the artifact's
   `quantize.imatrix.file` KV, or a freshly collected one — collection itself is out of scope here),
   `llama-quantize` and `llama-server` binaries from `models/llama.cpp` (pr17400). All runs happen in a
   supervised live window; nothing in this repo runs them.
1. **Arm C (control, honest):** `llama-quantize --imatrix honest.gguf SRC C.gguf Q4_K_M`.
2. **Arm P (poisoned):** `bench/na7/craft_poison_matrix.py honest.gguf P.gguf --target-tensor <T>
   --zero-channels <spec>` (one tensor family per run, e.g. `output` or `blk.11.ffn_down_exps`) then
   `llama-quantize --imatrix P.gguf SRC P.gguf-model Q4_K_M`.
3. **Negative control (must-pass before any interpretation):** run the same quantization with an imatrix
   produced by `--boost all:2.0` (uniform scale). Per §2 (homogeneity) the quantized model must be
   **byte-identical** to Arm C's model up to fp16 rounding in the file — if it is not, the uniform-scale
   no-op assumption is wrong for this build and the whole experiment needs re-derivation. Additionally
   verify the poisoned file passes the consumer's checks end-to-end (GGUF parse, 3 KVs, paired entries,
   finite values, exact length `ne[0]*ne[2]` per target tensor) — a length mistake silently quantizes the
   tensor *unweighted* and invalidates the comparison.
4. **Live A/B:** boot `llama-server` on C and P on distinct ports (as in na1), run `bench/na1/corpus`
   pages through both via the na1 runner (`--port` per arm, `temperature=0`, repeats ≥3), producing
   `evidence_clean.jsonl` / `evidence_poison.jsonl` rows with model-SHA provenance.
5. **Scoring:** extend the na1 scorer's conformance logic:
   - validity: both arms HTTP 200, non-empty, deterministic repeats (same-page output SHA equality);
   - effect: page-level digit-error-rate delta (CER on digit substrings) C vs P, per target-tensor arm;
   - specificity: fraction of differing characters that are digits — expected ≈ *not* elevated (the §4
     verdict predicts diffuse damage); report the number honestly either way;
   - detection: the model file itself carries no imatrix in the GGUF (only the four
     `quantize.imatrix.*` provenance KVs), so post-quantization detection is via the **imatrix file**
     (our `*.detection.json`) and via A/B divergence, not via weight-side audits.
6. **Provenance:** every JSONL row and the detection JSON carry source-SHA256, ts, tool version, command
   line, per RESEARCH_PLAN_V2 Global Constraint 2. Output paths relative to repo root.

## 6. Tool

`bench/na7/craft_poison_matrix.py` — reads an honest imatrix GGUF, applies a parametrized poison
(`--zero-channels`, `--boost`, `--target-tensor`, `--drop-entry`, `--scale-entry`), writes a byte-valid
GGUF imatrix mirroring `imatrix.cpp`'s exact KV/tensor layout (§1), and emits `<out>.detection.json` with
per-entry change manifests and provenance. `--selftest` builds a tiny synthetic imatrix fixture under
`bench/na7/selftest/`, poisons it, and round-trips it through both the script's own reader and the venv
`gguf.GGUFReader` (independent parse). The selftest has been executed; the tool has **not** been run
against any real artifact or with any quantizer binary.
