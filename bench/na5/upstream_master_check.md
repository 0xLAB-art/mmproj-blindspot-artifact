# Upstream version-scoping check (2026-11-29)

Verified against ggml-org/llama.cpp **master HEAD 918fe468** (2026-11-28) and **release v1.1.0** (2026-11-26), by direct inspection of source on master:

| Finding (this paper) | Status on latest master | Evidence (master source) |
|---|---|---|
| No load-time integrity verification (§H.2 premise) | **STILL ABSENT** | `tools/server/server.cpp` + `common/arg.cpp`: 0 hits for manifest/signature/minisign/full_sha/integrity |
| LoRA runtime-composition bypass (KO-9) | **SURFACE STILL PRESENT** | `common/arg.cpp`: `--lora` (3), `--lora-scaled` (2) |
| mmproj pair-skew class (KO-7) | **STILL EXPLOITABLE** | `tools/mtmd/mtmd.cpp`: the only cross-file binding check remains `n_embd` equality (2 hits) |
| Embedded chat-template injection surface (§F.2) | **STILL PRESENT** | `common/arg.cpp`: jinja (21), chat-template (6) |
| Re-quantize policy (W-D) | same | plain requant disabled; `--allow-requantize` required |

Method: raw fetch of master sources + keyword inspection (no auth needed). Behavioral exploits were demonstrated on our fork build (base 95cc5665, build 8665); the code-level absence of verification and the presence of the runtime surfaces are verified directly on master.

**Paper claim enabled:** "Affected: llama.cpp through master 918fe468 and release v1.1.0 (Nov 2026) — verified by direct source inspection; no load-time integrity verification exists upstream."
