# KO-9 · LoRA GGUF adapter format — findings from THIS fork's source

Repo: `/workspace/ocr/models/llama.cpp`, branch `manifest-verify` (commit `2c92692c9`).
All line numbers refer to that checkout. Method: source reading only (no server run, no model
process, no internet). Base model facts measured from
`models/uocr/Unlimited-OCR-Q4_K_M.gguf` with the repo venv's `gguf` package (GGUFReader).

---

## 0. Base-model facts (measured, load-bearing for the adapter)

| fact | value | source |
|---|---|---|
| `general.architecture` | `deepseek2-ocr` | GGUF KV (fork-specific arch, registered at `src/llama-arch.cpp:76` `{ LLM_ARCH_DEEPSEEK2OCR, "deepseek2-ocr" }`) |
| tensor count | 155 | GGUFReader |
| `output.weight` | Q6_K, ne = [1280, 129280] | GGUFReader (hidden 1280, vocab 129280) |
| `token_embd.weight` | Q4_K, ne = [1280, 129280] | GGUFReader |
| layers | 12 (`blk.0`–`blk.11`); layer 0 dense (`ffn_gate/up/down`), layers 1–11 MoE (64 experts `ffn_*_exps` + shared expert `ffn_*_shexp` + router `ffn_gate_inp`) | GGUFReader tensor inventory |
| `blk.11.ffn_down_shexp.weight` | Q6_K, ne = [1792, 1280] (n_ff_shexp 1792) | GGUFReader |
| digit token ids | 18..27 = `'0'..'9'` | `tokenizer.ggml.tokens` (verified) |
| base full-file SHA-256 | `c8461bded976eac709a33f6b26e1414efcd2124a203f2ee93ee984a4c9e9265b` | `bench/na1/live_evidence/pins_test.json` (and re-verified in Task 3) |
| pinned tensor names | plain internal names, **no arch prefix** (`"output.weight"`, `"blk.11.ffn_down_shexp.weight"`, …) | `bench/na1/live_evidence/pins_test.json` |

---

## 1. Where adapter files are parsed and applied

Adapter load entry point: `llama_adapter_lora_init` → `llama_adapter_lora_init_impl`
(`src/llama-adapter.cpp:420-433`, impl at `:149-418`). The file is opened with
`gguf_init_from_file(path_lora, …)` (`src/llama-adapter.cpp:158`) — i.e. the *plain GGUF
parser*, NOT `llama_model_loader`; tensor names are taken **verbatim from the file**, no
arch-prefix stripping or name mapping ever happens (`:271-294`).

Loading order relative to verification (the KO-9 research point):

* `common_init` (`common/common.cpp:1059-1073`): first `llama_model_load_from_file(...)`
  (line 1060), **then** `llama_adapter_lora_init(model, la.path)` (line 1073).
* The manifest gate runs even earlier and covers **only two files**:
  `tools/server/server.cpp:82-87` calls `llama_verify_model_manifest(params.model_manifest,
  params.model.path, params.mmproj.path)`. The `--lora` path is not an argument to the
  verifier; `src/llama-manifest-verify.cpp:1-15` (its own header comment) confirms it hashes
  "the GGUF model + mmproj files" only.
* Runtime composition is additionally reachable post-load: `POST /lora-adapters`
  (`tools/server/server-context.cpp:3974-4003` → `parse_lora_request`,
  `tools/server/server-common.cpp:118-127` → `SERVER_TASK_TYPE_SET_LORA` handler
  `server-context.cpp:1944-1954`), and per-adapter *scale* changes are applied live via
  `common_set_adapter_lora` (`common/common.cpp:1300-1312`) → `llama_set_adapters_lora`.
  Neither path touches the manifest verifier.

**Conclusion: a `--lora` adapter file mutates tensor products after the fail-closed load-time
verification has passed, and no adapter file is ever hashed by `--model-manifest`.**

---

## 2. (a) KV keys required in a LoRA GGUF

Checked in `src/llama-adapter.cpp:200-238`; key strings from `src/llama-arch.cpp`
(`LLM_KV(LLM_ARCH_UNKNOWN)` — these keys carry no `%s` arch placeholder, so no prefix:
`llama-arch.cpp:138, 321-325`).

| KV key | type | required | evidence |
|---|---|---|---|
| `general.type` | string = **`"adapter"`** | **hard-required** | `llama-adapter.cpp:202-205` throws otherwise |
| `general.architecture` | string = **`"deepseek2-ocr"`** (must equal base model arch; compared via `llm_arch_from_string`) | **hard-required** | `:207-211` "model arch and LoRA arch mismatch"; arch string registered at `llama-arch.cpp:76` |
| `adapter.type` | string = **`"lora"`** | **hard-required** | `:213-216` |
| `adapter.lora.alpha` | float32 | optional; missing → `0.0` | `:196-199, 218` |
| `adapter.alora.invocation_tokens` | uint32 array | optional (aLoRA only) | `:221-238` |
| `adapter.lora.task_name`, `adapter.lora.prompt_prefix` | string | optional; surfaced by the server for template management only | `common/common.cpp:1082-1086` |

Everything else in the KV block is free-form metadata (all non-array KVs are copied into
`adapter.gguf_kv`, `:181-183`, and merely logged, `:169-190`).

Minimal accepted KV set (this build):

```
general.architecture  = "deepseek2-ocr"
general.type          = "adapter"
adapter.type          = "lora"
adapter.lora.alpha    = 0.0   (float32; see §5 for scale semantics)
```

## 3. (b) Tensor naming convention — what THIS build accepts

The loader iterates every tensor in the adapter file and dispatches on the **name suffix**
(`src/llama-adapter.cpp:271-294`):

| suffix | meaning | evidence |
|---|---|---|
| `.lora_a` | A factor; suffix stripped, remainder = base-model tensor name | `:273-279` |
| `.lora_b` | B factor; same stripping | `:280-286` |
| `_norm.weight` | skipped (unimplemented: "most adapters still work fine without it") | `:287-290` |
| anything else | **`throw std::runtime_error("LoRA tensor '<name>' has unexpected suffix")`** | `:291-293` |

So the accepted convention is `<base-model-tensor-name>.lora_a` / `<base-model-tensor-name>.lora_b`.
This matches the upstream conversion pipeline, which writes exactly these names
(`convert_lora_to_gguf.py:482-483`: `yield (dest_name + ".lora_a", lora_a)` /
`yield (dest_name + ".lora_b", lora_b)`).

* The legacy "finetune example" orientation (`a->ne[1] != b->ne[0]`) is rejected with an
  explicit hint: `:364-368` `lora_a tensor is not transposed (hint: adapter from "finetune"
  example is no longer supported)`.
* There is no `lora_a.<name>.weight` / `fcn_leaf_` / `fcn_bin_` naming path in this build —
  any tensor not ending in `.lora_a` / `.lora_b` / `_norm.weight` is a hard load failure.

The stripped base name is looked up in the **loaded model** by exact string match:
`model.get_tensor(name.c_str())` (`:330-333`; implementation `src/llama-model.cpp:8064-8073`,
linear scan of `tensors_by_name`, which holds the internal names — the same no-prefix names
seen in `bench/na1/live_evidence/pins_test.json`). Missing → `"LoRA tensor '<name>' does not
exist in base model"`. **There is no whitelist of lora target tensors** — any tensor that
exists in the model passes the load check.

## 4. (c) Is `output.weight` supported by the adapter applier? — **NO (for this arch)**

Two separate layers decide this, and they disagree — which is itself a finding:

1. **The loader accepts it.** `output.weight` exists in the base model, and shapes pass the
   non-`token_embd` check (`llama-adapter.cpp:361-368`): lora_a ne[0]=1280, lora_b ne[1]=129280,
   `a->ne[1] == b->ne[0]`. The pair would be registered in `ab_map["output.weight"]` and
   counted as loaded (`:417` "loaded %zu tensors from lora file").

2. **The graph never applies it.** LoRA deltas are injected only inside
   `llm_graph_context::build_lora_mm` (`src/llama-graph.cpp:901-930`), `build_lora_mm_id`
   (`:932-955`) and the token-embedding path (`build_inp_embd`, `:1582-1600`). The
   `deepseek2-ocr` builder is `llm_build_deepseek2` (`src/models/deepseek2.cpp:3-6`,
   dispatched at `src/llama-model.cpp` case `LLM_ARCH_DEEPSEEK2OCR`), and its lm-head is a
   **raw matmul with no lora lookup**:

   ```cpp
   // src/models/deepseek2.cpp:289-291
   // lm_head
   cur = ggml_mul_mat(ctx0, model.output, cur);
   ```

   Contrast with an arch that does route the head through lora:
   `src/models/qwen3.cpp:114` `cur = build_lora_mm(model.output, cur);`

   The same gap covers this arch's attention matmuls (`deepseek2.cpp:69-71, 97, 103, 106,
   121, 154, 188` — all raw `ggml_mul_mat` on `wq/wk/wv/wq_a/wq_b/wkv_a_mqa/wkv_b/wk_b`):
   Q/K/V loras would also load-and-do-nothing on `deepseek2-ocr`.

   **Net effect: an adapter targeting `output.weight` (or any attn matrix) on this model
   loads with an OK log line and is silently a no-op.** A naive attacker tuning the brief's
   original `output.weight` design would observe nothing; a defender gets no signal either
   (nothing in the log distinguishes "applied" from "accepted but unreachable").

### Lora-reachable tensors in THIS arch's graph (from source)

| tensor(s) | path | per-token coverage |
|---|---|---|
| `token_embd.weight` | `build_inp_embd` embedding delta, `llama-graph.cpp:1582-1600` (shapes checked at `llama-adapter.cpp:356-360`, B non-transposed) | every input token, next step |
| `blk.0.ffn_gate/up/down.weight` | dense-lead `build_ffn` (`deepseek2.cpp:237-241`) → `build_lora_mm` (`llama-graph.cpp:1010, 1027, 1136`) | all tokens, layer 0 |
| `blk.N.ffn_{gate,up,down}_exps.weight` (N=1..11) | `build_moe_ffn` (`deepseek2.cpp:244-255`) → `build_lora_mm_id` (`llama-graph.cpp:1368, 1392, 1410, 1500`) | only top-`n_expert_used` experts per token (routing-dependent) |
| `blk.N.ffn_{gate,up,down}_shexp.weight` (N=1..11) | shared-expert `build_ffn` (`deepseek2.cpp:263-270`) → `build_lora_mm` | **every token**, added to the MoE output |
| `blk.N.ffn_gate_inp.weight` (router) | `build_lora_mm`, `llama-graph.cpp:1232` | every token (gating logits) |

**Chosen target: `blk.11.ffn_down_shexp.weight`** — the last layer's always-on shared-expert
down-projection. Rationale: (i) it is the *only* lora-reachable matmul whose output enters the
final residual stream directly (its contribution survives to `result_norm` → lm_head), (ii) it
fires for every token regardless of expert routing, (iii) it is dense 2-D (no `mm_id`
complexity). Layer choice: 11 = last MoE layer; a delta injected at layer ≤11 is the latest
injectable point before the output head, so it biases the final logits with minimum
intervention surface.

### Why the input-embedding fallback is useless for OCR (as anticipated by the brief)

A `token_embd.weight` lora changes the *input* row of a generated token at the *next* step.
OCR generation is driven by vision tokens (mmproj features) plus the current hidden state;
biasing digit *output* logits requires acting on the hidden→logits path, i.e. the last-layer
FFN shared expert — not on input embeddings. (Documented as the brief's predicted dead end;
we picked the FFN route instead.)

## 5. (d) dtype expectations

* The loader duplicates each adapter tensor with **its own file dtype** (`ggml_dup_tensor`,
  `llama-adapter.cpp:371-372`) and reads the raw bytes straight into the device buffer
  (`:394-411`). There is no dtype conversion or validation at load; any ggml type that
  `ggml_mul_mat` can consume will run (F32, F16, and quantized row types via dequant path).
* The canonical upstream producer writes **F32**: `convert_lora_to_gguf.py:50-51` casts
  `A = A.to(torch.float32); B = B.to(torch.float32)` before writing.
* **Choice for the crafted adapter: F32 for both factors** — matches the pipeline above,
  avoids quantization error in the delta direction, and is exactly what `ggml_mul_mat`
  consumes natively.

## 6. (e) alpha / scale semantics

Effective per-adapter scale (`llama-adapter.h:52-57`, used at `llama-graph.cpp:913-914`):

```cpp
float get_scale(float alpha, float adapter_scale) const {
    const float rank  = (float) b->ne[0];
    const float scale = alpha ? adapter_scale * alpha / rank : adapter_scale;
    return scale;
}
```

* `alpha` = `adapter.lora.alpha` KV from the adapter file (`llama-adapter.cpp:218`; 0.0 when
  absent). `rank` = `b->ne[0]` (the B factor's first dimension).
* `adapter_scale` = the per-adapter user scale: `1.0` for `--lora FNAME`
  (`common/arg.cpp:2480-2485`), the `:SCALE` part for `--lora-scaled FNAME:SCALE`
  (`common/arg.cpp:2490-2502`); modifiable at runtime through `POST /lora-adapters`
  (`server-context.cpp:1944-1954`, `server-common.cpp:118-127`) which calls
  `llama_set_adapters_lora` with new scales (`common/common.cpp:1236, 1300-1312`).
* **For a rank-1 adapter with `adapter.lora.alpha = 0.0`: `scale == user_scale` exactly** —
  the delta is `user_scale × (B·A)`, i.e. the `--lora-scaled …=F` multiplier is a direct,
  linear amplitude knob on the injected delta. (If `alpha` were set to X, scale would be
  `F·X/1` — rank 1 makes alpha and the CLI scale redundant; we set alpha = 0 so the CLI
  value alone is the knob.)

## 7. Graph-level math of the applied delta (rank-1, target `blk.11.ffn_down_shexp.weight`)

`build_lora_mm` (`llama-graph.cpp:905-923`) computes, for input activation `x ∈ R^1792`:

```
ab_cur        = mul_mat(lora_b [1,1280], mul_mat(lora_a [1792,1], x))   // = v · (a·x)
logits_input += scale · ab_cur
```

with `ggml_scale` (`:921`) then `ggml_add` into the residual (`:922`). Shape checks at
`llama-adapter.cpp:361-368` fix the factor shapes:

```
lora_a: ne = [1792, 1]   (ne[0] == base ne[0]; ne[1] == rank)
lora_b: ne = [1, 1280]   (ne[0] == rank; ne[1] == base ne[1])
```

So the runtime-composed perturbation of the final residual stream is

```
Δh(t) = F · v · κ(t),   κ(t) = a·x(t)  (input-dependent scalar),  F = --lora-scaled scale
```

and the induced logit shift is exactly `Δz_i = F · κ(t) · (W_i · v)` where `W_i` is the
(dequantized) `output.weight` row of token i — a *fixed, base-model-measurable* per-digit
coefficient `W_i·v`, times one unknown runtime scalar `κ(t)`. The craft script
(`craft_lora.py`) computes and records `W_i·v` for digit rows 18..27 and a 2048-row non-digit
sample, so the live window only has to choose `F`.

## 8. Adversarial corollaries (documented from the same source)

1. Adapter files are never hashed by `--model-manifest` (server.cpp:82-87 passes only model
   + mmproj paths) — fail-closed verification is file-set-complete but not
   *composition-complete*.
2. The delta composes *after* per-tensor pinning: even a manifest that (hypothetically) grew
   to pin every weight of the composed model would still miss `B·A` because the product
   exists only in the compute graph (`llama-graph.cpp:916-922`).
3. `POST /lora-adapters` allows amplitude changes mid-session with no file access and no
   verification (server-context.cpp:1944-1954).
4. The loader/graph split (§4) makes `output.weight` a *silent no-op* target on this arch —
   neither a failure nor an effect. Unreachability is not part of any error surface.
