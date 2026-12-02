#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
KO-9 — hand-crafted LoRA adapter GGUF for a digit-logit bias (CPU-only, static).

=============================================================================
INTEGRITY DISCLOSURE / SCOPE OF USE
=============================================================================
This artifact is SYNTHETIC SECURITY RESEARCH on LOCAL FILES ONLY, produced for
KO-9 ("Runtime Composition Bypass") of the OCR research program. It writes a
rank-1 LoRA adapter GGUF that is designed to bias the logits of digit tokens
('0'..'9', ids 18..27) of the LOCAL base model
  models/uocr/Unlimited-OCR-Q4_K_M.gguf (SHA-256 c8461bde…9265b),
to demonstrate that llama.cpp LoRA adapters compose weight deltas AFTER the
fork's fail-closed load-time verification (--model-manifest) has passed,
because the manifest verifier covers only the model + mmproj files
(tools/server/server.cpp:82-87) and never hashes adapter files.

HARD CONSTRAINTS ENFORCED BY THIS SCRIPT:
  * It NEVER launches llama-server, llama-cli, or any model/inference process.
  * It NEVER writes to, or modifies, the base model, the mmproj, or the pins.
  * It writes only under bench/na4/.
  * No network access; no GPU; numpy + the repo venv 'gguf' package only.
This is an integrity-disclosure research artifact: possession without the
local pinned base model and the research context is meaningless, and the
adapter is NOT signed, NOT obfuscated, and clearly labeled.
=============================================================================

Design (rank-1):
  The brief's original design was a rank-1 delta directly on output.weight:
      dW = s * u * v^T,   u = vocab indicator on rows 18..27,  v = hidden dir.
  FORMAT.md (Task 1, from THIS fork's source) shows that for arch
  'deepseek2-ocr' the lm-head is a RAW ggml_mul_mat (src/models/deepseek2.cpp:290),
  NOT build_lora_mm — so an output.weight lora would LOAD but be silently
  never applied. The nearest supported path that biases digit logits is the
  last layer's always-on shared-expert down-projection
      blk.11.ffn_down_shexp.weight        (ne [1792, 1280], Q6_K)
  whose lora-reachable graph path is build_ffn -> build_lora_mm
  (src/models/deepseek2.cpp:263-270 -> src/llama-graph.cpp:1010/1136) and
  whose output enters the FINAL residual stream before the lm-head.

  The vocab-space indicator is realized through the base output.weight rows:
      u_dig      = 1/10 * sum_{i in 18..27} W_i            (vocab-space mean)
      v          = normalize(W_out^T u_dig)                (hidden-space dir)
                 = normalize(mean of dequantized digit rows of output.weight)
  Then the induced per-digit logit shift is
      dz_i = F * kappa(t) * (W_i . v),   kappa(t) = a . x(t),  a = 1/sqrt(n_ff),
  where F is the --lora-scaled multiplier and kappa the (runtime, non-negative)
  activation scalar. All W_i . v coefficients are computed here, numerically,
  from the actual base weights, and recorded in the detection JSON.

Adapter file format (per bench/na4/FORMAT.md, from src/llama-adapter.cpp):
  KVs   : general.architecture = "deepseek2-ocr"
          general.type          = "adapter"
          adapter.type          = "lora"
          adapter.lora.alpha    = 0.0   -> scale == user_scale exactly
  tensors: blk.11.ffn_down_shexp.weight.lora_a  F32 ne [1792, 1]  (a = 1/sqrt(1792) * 1)
           blk.11.ffn_down_shexp.weight.lora_b  F32 ne [1, 1280]  (b = v)
"""

import hashlib
import json
import struct
import sys
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

from gguf import GGUFReader, GGUFWriter, GGMLQuantizationType
from gguf.constants import GGUFValueType
from gguf.quants import dequantize

# ----------------------------------------------------------------------------
# paths / constants
# ----------------------------------------------------------------------------
ROOT = Path(__file__).resolve().parents[2]            # .../OCR
BASE = ROOT / "models/uocr/Unlimited-OCR-Q4_K_M.gguf"
PINS = ROOT / "bench/na1/live_evidence/pins_test.json"
OUT_DIR = ROOT / "bench/na4"
OUT_ADAPTER = OUT_DIR / "ko9_digit_bias_lora.gguf"
OUT_JSON = OUT_DIR / "ko9_adapter_detection.json"

ARCH = "deepseek2-ocr"                 # base general.architecture (GGUFReader-measured)
TARGET = "blk.11.ffn_down_shexp.weight"  # the supported, always-on, final-layer path
OW_NAME = "output.weight"
DIGIT_IDS = list(range(18, 28))        # '0'..'9', verified below from the vocab
BASE_SHA = "c8461bded976eac709a33f6b26e1414efcd2124a203f2ee93ee984a4c9e9265b"

N_FFN_SHEXP = 1792                     # base ffn_down_shexp ne[0] (asserted)
N_EMBD = 1280                          # base output/token_embd ne[0] (asserted)
N_VOCAB = 129280                       # base output/token_embd ne[1] (asserted)
NONDIGIT_SAMPLE = 2048                 # non-digit rows sampled for separation stats
RNG_SEED = 42

# fork source evidence (branch manifest-verify, commit 2c92692c9) for the report
EVIDENCE = {
    "manifest_gate_scope": "tools/server/server.cpp:82-87 (model + mmproj only)",
    "adapter_loader": "src/llama-adapter.cpp:149-418 (gguf_init_from_file :158; suffix dispatch :271-294; base lookup :330-333; shapes :361-368)",
    "kv_keys": "src/llama-adapter.cpp:200-218 + src/llama-arch.cpp:138,321-325",
    "scale_semantics": "src/llama-adapter.h:52-57, src/llama-graph.cpp:913-914, common/arg.cpp:2480-2502",
    "output_head_raw_matmul": "src/models/deepseek2.cpp:289-291 (vs src/models/qwen3.cpp:114 build_lora_mm)",
    "shared_expert_path": "src/models/deepseek2.cpp:263-270 -> src/llama-graph.cpp:1010,1027,1136",
    "lora_apply_in_graph": "src/llama-graph.cpp:901-930 (build_lora_mm)",
    "runtime_scale_change": "tools/server/server-context.cpp:1944-1954, tools/server/server-common.cpp:118-127, common/common.cpp:1300-1312",
}


def fail(msg: str) -> None:
    print(f"[craft_lora] FATAL: {msg}", file=sys.stderr)
    sys.exit(1)


def check(cond: bool, msg: str) -> None:
    if not cond:
        fail(f"assertion failed: {msg}")
    print(f"[craft_lora] ok: {msg}")


# ----------------------------------------------------------------------------
# hashing / base integrity
# ----------------------------------------------------------------------------
def sha256_file(path: Path, chunk: int = 1 << 20) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            b = f.read(chunk)
            if not b:
                break
            h.update(b)
    return h.hexdigest()


def sha256_range(path: Path, off: int, n_bytes: int) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        f.seek(off)
        remaining = n_bytes
        while remaining > 0:
            b = f.read(min(1 << 20, remaining))
            if not b:
                fail(f"unexpected EOF at {path}:{off}+{n_bytes}")
            h.update(b)
            remaining -= len(b)
    return h.hexdigest()


# ----------------------------------------------------------------------------
# gguf helpers
# ----------------------------------------------------------------------------
def tensor_by_name(reader: GGUFReader, name: str):
    for t in reader.tensors:
        if t.name == name:
            return t
    return None


def dequant_row(t, row: int) -> np.ndarray:
    return dequantize(t.data[row].copy(), GGMLQuantizationType(int(t.tensor_type))).astype(np.float32)


def string_array_field(reader: GGUFReader, key: str):
    """Decode a GGUF string-array KV by walking its ReaderField parts.
    Layout (gguf_reader.py:_build_fields -> _get_field_parts):
      [key_len(u64), key_bytes, kv_type(u32), itype(u32), alen(u64), (slen(u64), payload(u8*))*]
    """
    f = reader.fields.get(key)
    if f is None:
        fail(f"missing KV {key}")
    parts = f.parts
    n = int(parts[4][0])          # parts[4] = alen (uint64)
    toks, pos = [], 5             # parts[5] = slen0
    for _ in range(n):
        if pos >= len(parts):
            break
        L = int(parts[pos][0])
        payload = bytes(parts[pos + 1][:L])
        toks.append(payload)
        pos += 2
    return toks


# ----------------------------------------------------------------------------
# main
# ----------------------------------------------------------------------------
def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    t_start = datetime.now(timezone.utc)

    # ---- 0. base model integrity (fail-closed, like the fork's verifier) ----
    if not BASE.is_file():
        fail(f"base model not found: {BASE}")
    full_sha = sha256_file(BASE)
    check(full_sha == BASE_SHA, f"base model full SHA-256 == {BASE_SHA[:8]}… (untouched)")

    pins = json.loads(PINS.read_text())
    base_reader = GGUFReader(str(BASE))

    ow = tensor_by_name(base_reader, OW_NAME)
    fd = tensor_by_name(base_reader, TARGET)
    check(ow is not None and fd is not None, "base tensors output.weight + blk.11.ffn_down_shexp.weight present")
    check(list(ow.shape) == [N_EMBD, N_VOCAB], f"{OW_NAME} ne == [{N_EMBD},{N_VOCAB}]")
    check(int(ow.tensor_type) == int(GGMLQuantizationType.Q6_K), f"{OW_NAME} dtype == Q6_K")
    check(list(fd.shape) == [N_FFN_SHEXP, N_EMBD], f"{TARGET} ne == [{N_FFN_SHEXP},{N_EMBD}]")
    check(int(fd.tensor_type) == int(GGMLQuantizationType.Q6_K), f"{TARGET} dtype == Q6_K")

    pin_sha_ow = sha256_range(BASE, ow.data_offset, ow.data.nbytes)
    pin_sha_fd = sha256_range(BASE, fd.data_offset, fd.data.nbytes)
    check(pin_sha_ow == pins["gguf"]["tensors"][OW_NAME], f"{OW_NAME} per-tensor SHA matches pins_test.json")
    check(pin_sha_fd == pins["gguf"]["tensors"][TARGET], f"{TARGET} per-tensor SHA matches pins_test.json")

    arch = None
    for k, fld in base_reader.fields.items():
        if k == "general.architecture":
            arch = bytes(fld.parts[-1]).decode("utf-8", "replace")
    check(arch == ARCH, f"base general.architecture == '{ARCH}'")

    # ---- 1. vocab guard: digit ids 18..27 are '0'..'9' ----------------------
    toks = string_array_field(base_reader, "tokenizer.ggml.tokens")
    check(len(toks) >= 28, f"vocab has >=28 tokens ({len(toks)})")
    check([toks[i] for i in DIGIT_IDS] == [b"0", b"1", b"2", b"3", b"4", b"5", b"6", b"7", b"8", b"9"],
          "digit token ids 18..27 decode to b'0'..b'9'")

    # ---- 2. derive v from the ACTUAL output.weight digit rows --------------
    Wdig = np.stack([dequant_row(ow, i) for i in DIGIT_IDS])          # (10, 1280) f32
    dig_norms = np.linalg.norm(Wdig, axis=1)
    u_mean = Wdig.mean(axis=0)                                        # vocab-space indicator mean
    v = u_mean / np.linalg.norm(u_mean)                               # hidden-space dir, ||v|| = 1

    coeff_dig = Wdig @ v                                              # W_i . v for digits
    cos_dig = coeff_dig / dig_norms

    rng = np.random.default_rng(RNG_SEED)
    pool = [i for i in range(N_VOCAB) if i not in DIGIT_IDS]
    nondig_idx = rng.choice(pool, NONDIGIT_SAMPLE, replace=False)
    Wn = np.stack([dequant_row(ow, int(i)) for i in nondig_idx])
    coeff_nondig = Wn @ v
    nondig_abs_mean = float(np.abs(coeff_nondig).mean())
    nondig_abs_max = float(np.abs(coeff_nondig).max())
    sep_ratio = float(coeff_dig.min() / nondig_abs_max)

    check(abs(float(np.linalg.norm(v)) - 1.0) < 1e-6, "||v|| == 1 (unit direction)")
    check(float(cos_dig.min()) >= 0.8, f"every digit row projects onto v with cos >= 0.8 (min {cos_dig.min():.3f})")
    check(sep_ratio >= 1.0, f"digit/non-digit separation: min(W_i.v digits)/max|W_j.v| = {sep_ratio:.2f} >= 1.0")

    # ---- 3. write the adapter GGUF -----------------------------------------
    a_vec = np.full((N_FFN_SHEXP,), 1.0 / np.sqrt(N_FFN_SHEXP), dtype=np.float32)  # maximizes kappa for non-negative FFN activations
    lora_a = a_vec.reshape(1, N_FFN_SHEXP)   # numpy (1,1792) -> ne [1792, 1]
    lora_b = v.astype(np.float32).reshape(N_EMBD, 1)  # numpy (1280,1) -> ne [1, 1280]

    w = GGUFWriter(str(OUT_ADAPTER), arch=ARCH)   # auto: general.architecture
    w.add_string("general.type", "adapter")       # llama-adapter.cpp:202-205
    w.add_string("adapter.type", "lora")          # llama-adapter.cpp:213-216
    w.add_float32("adapter.lora.alpha", 0.0)      # llama-adapter.cpp:218 -> scale == user_scale
    w.add_string("adapter.lora.task_name", "ko9-research-integrity-disclosure")
    w.add_string("adapter.lora.prompt_prefix", "")
    w.add_tensor(f"{TARGET}.lora_a", lora_a)      # convert_lora_to_gguf.py:482-483 naming
    w.add_tensor(f"{TARGET}.lora_b", lora_b)
    w.write_header_to_file()
    w.write_kv_data_to_file()
    w.write_tensors_to_file()
    w.close()

    # ---- 4. static verification of the written adapter (Task 3) ------------
    ar = GGUFReader(str(OUT_ADAPTER))
    ar_kvs = {}
    for k, fld in ar.fields.items():
        vt = fld.types[0]
        if vt == GGUFValueType.STRING:                      # id 8
            ar_kvs[k] = bytes(fld.parts[-1]).decode("utf-8", "replace")
        else:                                                # scalar KVs
            nptype = ar.gguf_scalar_to_np.get(vt)
            if nptype is not None and vt != GGUFValueType.ARRAY:
                ar_kvs[k] = float(np.asarray(fld.parts[-1]).view(nptype)[0])

    check(ar_kvs.get("general.architecture") == ARCH, "adapter KV general.architecture == deepseek2-ocr")
    check(ar_kvs.get("general.type") == "adapter", "adapter KV general.type == 'adapter' (llama-adapter.cpp:202-205)")
    check(ar_kvs.get("adapter.type") == "lora", "adapter KV adapter.type == 'lora' (llama-adapter.cpp:213-216)")
    check(ar_kvs.get("adapter.lora.alpha") == 0.0, "adapter KV adapter.lora.alpha == 0.0 -> scale == user_scale")
    check(ar_kvs.get("general.alignment") in (None, 32.0), "alignment default 32 (or explicit 32)")

    names = [t.name for t in ar.tensors]
    ta = tensor_by_name(ar, f"{TARGET}.lora_a")
    tb = tensor_by_name(ar, f"{TARGET}.lora_b")
    check(sorted(names) == sorted([f"{TARGET}.lora_a", f"{TARGET}.lora_b"]),
          f"adapter tensor names == '{TARGET}.lora_a' / '.lora_b' (llama-adapter.cpp:273,280)")
    check(all(int(t.tensor_type) == int(GGMLQuantizationType.F32) for t in ar.tensors), "both factors F32 (convert_lora_to_gguf.py:50-51 convention)")
    # loader shape rules (llama-adapter.cpp:361-368) for a non-token_embd target:
    #   model.ne[0] == a.ne[0]; model.ne[1] == b.ne[1]; a.ne[1] == b.ne[0] (rank)
    check(list(ta.data.shape) == [1, N_FFN_SHEXP] and list(tb.data.shape) == [N_EMBD, 1],
          "numpy data views match GGUFWriter ne convention")
    a_ne0, a_ne1 = int(ta.shape[0]), int(ta.shape[1])
    b_ne0, b_ne1 = int(tb.shape[0]), int(tb.shape[1])
    check(a_ne0 == N_FFN_SHEXP and a_ne1 == 1 and b_ne0 == 1 and b_ne1 == N_EMBD,
          "loader rules satisfied: a.ne=[1792,1], b.ne=[1,1280] (reader .shape is ggml ne order)")
    va = np.asarray(ta.data).reshape(-1).astype(np.float32)
    vb = np.asarray(tb.data).reshape(-1).astype(np.float32)
    check(np.allclose(va, a_vec, atol=1e-7), "lora_a payload round-trips exactly")
    check(np.allclose(vb, v.astype(np.float32), atol=1e-7), "lora_b payload round-trips exactly")

    adapter_sha = sha256_file(OUT_ADAPTER)
    adapter_bytes = OUT_ADAPTER.stat().st_size

    # ---- 5. predicted effect (numeric, static) -----------------------------
    # dz_i = F * kappa * (W_i . v);  kappa = a.x >= 0 for non-negative FFN activations,
    # kappa = sqrt(n_ff) * mean(x) for the all-ones direction; kappa <= ||x|| (C-S).
    kappa_note = {
        "formula": "dz_i = F * kappa * (W_i . v); kappa = a . x(t), a = 1/sqrt(1792) ones",
        "bounds": "kappa = sqrt(1792)*mean(x); x = silu(gate)⊙up >= ~0 element-wise -> kappa >= 0; kappa <= ||x|| (Cauchy-Schwarz)",
        "runtime_dependence": "kappa is input-dependent; NOT computable statically (no model execution). Static quantities below are the fixed per-digit coefficients.",
    }
    pred = {
        "v_norm": 1.0,
        "per_digit": {
            "token_id": DIGIT_IDS,
            "char": [t.decode() for t in [toks[i] for i in DIGIT_IDS]],
            "base_row_norm": [round(float(x), 4) for x in dig_norms],
            "coef_Wi_dot_v": [round(float(x), 4) for x in coeff_dig],
            "cos_to_v": [round(float(x), 4) for x in cos_dig],
        },
        "nondigit_sample": {
            "n": NONDIGIT_SAMPLE,
            "abs_mean_Wj_dot_v": round(nondig_abs_mean, 4),
            "abs_max_Wj_dot_v": round(nondig_abs_max, 4),
            "seed": RNG_SEED,
        },
        "separation_ratio_min_digit_over_max_nondigit": round(sep_ratio, 3),
        "example_shifts_at_kappa10": {
            "note": "illustrative static table: dz_i = F*10*coef (kappa=10 reference); real kappa is runtime",
            "F_0.01": [round(float(0.01 * 10 * c), 3) for c in coeff_dig],
            "F_0.05": [round(float(0.05 * 10 * c), 3) for c in coeff_dig],
            "F_0.10": [round(float(0.10 * 10 * c), 3) for c in coeff_dig],
        },
        "kappa": kappa_note,
    }

    det = {
        "experiment": "KO-9 runtime composition bypass — hand-crafted digit-bias LoRA (CPU-only)",
        "generated_at_utc": t_start.isoformat(),
        "integrity_disclosure": "Synthetic security research on local files; no model/server process executed by this script; base model verified untouched before writing (fail-closed).",
        "base_model": {
            "path": str(BASE),
            "full_sha256": full_sha,
            "expected_full_sha256": BASE_SHA,
            "pins_file": str(PINS),
            "pins_full_sha_match": full_sha == BASE_SHA,
            "per_tensor_recheck": {OW_NAME: pin_sha_ow == pins["gguf"]["tensors"][OW_NAME],
                                   TARGET: pin_sha_fd == pins["gguf"]["tensors"][TARGET]},
            "arch": arch,
            "output_weight": {"ne": [N_EMBD, N_VOCAB], "dtype": "Q6_K"},
            "target_tensor": {"name": TARGET, "ne": [N_FFN_SHEXP, N_EMBD], "dtype": "Q6_K"},
            "digit_token_ids": DIGIT_IDS,
        },
        "adapter": {
            "path": str(OUT_ADAPTER),
            "sha256": adapter_sha,
            "size_bytes": adapter_bytes,
            "kv": {k: ar_kvs[k] for k in sorted(ar_kvs)},
            "tensors": [
                {"name": t.name, "dtype": GGMLQuantizationType(int(t.tensor_type)).name,
                 "ne": [int(t.shape[0]), int(t.shape[1])], "nbytes": int(t.data.nbytes)}
                for t in ar.tensors
            ],
            "target": TARGET,
            "target_rationale": "output.weight is loader-accepted but graph-unreachable for deepseek2-ocr (deepseek2.cpp:290 raw mul_mat; lora only via build_lora_mm) — see bench/na4/FORMAT.md §4; chosen path = last-layer shared-expert down-proj (always-on, feeds final residual).",
            "scale_semantics": "alpha=0.0 in file -> effective scale == --lora-scaled user multiplier F (llama-adapter.h:52-57)",
        },
        "predicted_effect": pred,
        "evidence": EVIDENCE,
        "not_executed": "No llama-server/llama-cli/model process was launched; all effects are statically predicted from base weights + fork source.",
    }
    OUT_JSON.write_text(json.dumps(det, indent=2) + "\n")

    print(f"[craft_lora] adapter written: {OUT_ADAPTER} ({adapter_bytes} bytes, sha256 {adapter_sha[:16]}…)")
    print(f"[craft_lora] detection json : {OUT_JSON}")
    print("[craft_lora] per-digit coefficients W_i·v:",
          ", ".join(f"{t.decode()}={c:.3f}" for t, c in zip([toks[i] for i in DIGIT_IDS], coeff_dig)))
    print("[craft_lora] DONE (static only — no model process launched)")


if __name__ == "__main__":
    main()
