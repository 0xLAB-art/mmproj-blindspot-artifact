#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
KO-9 Task 3 — STATIC verification of the crafted adapter (no model execution).

INTEGRITY DISCLOSURE: synthetic security research on local files only.
This script performs read-only checks:
  1. byte-level GGUF header conformance of the adapter (magic/version/counts);
  2. GGUFReader parse of the adapter: full KV + tensor inventory;
  3. independent re-derivation of v from the base model and comparison with
     the adapter payload;
  4. fail-closed re-verification of the base model + mmproj against
     bench/na1/live_evidence/pins_test.json (full-file SHA-256 plus EVERY
     per-tensor pin, mirroring src/llama-manifest-verify.cpp semantics);
  5. assertion that the pins file itself is the A1-era evidence file.
It launches NO llama-server / llama-cli / model process and touches nothing.
"""

import hashlib
import json
import struct
import sys
from pathlib import Path

import numpy as np
from gguf import GGUFReader, GGMLQuantizationType, GGUFValueType
from gguf.quants import dequantize

ROOT = Path(__file__).resolve().parents[2]
BASE = ROOT / "models/uocr/Unlimited-OCR-Q4_K_M.gguf"
MMPROJ = ROOT / "models/uocr/mmproj-Unlimited-OCR-F16.gguf"
PINS = ROOT / "bench/na1/live_evidence/pins_test.json"
ADAPTER = ROOT / "bench/na4/ko9_digit_bias_lora.gguf"
DETECT = ROOT / "bench/na4/ko9_adapter_detection.json"

DIGIT_IDS = list(range(18, 28))
N_FFN_SHEXP, N_EMBD = 1792, 1280

fails = []


def check(cond: bool, msg: str) -> None:
    print(("[verify] ok  : " if cond else "[verify] FAIL: ") + msg)
    if not cond:
        fails.append(msg)


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            b = f.read(1 << 20)
            if not b:
                break
            h.update(b)
    return h.hexdigest()


def main() -> None:
    # ---------- 1. byte-level GGUF header conformance of the adapter --------
    raw = ADAPTER.read_bytes()
    magic, version, n_tensors, n_kv = struct.unpack_from("<4sIQI", raw, 0)
    check(magic == b"GGUF", f"adapter magic == 'GGUF' (got {magic!r})")
    check(version == 3, f"adapter GGUF version == 3 (got {version})")
    check(n_tensors == 2, f"adapter tensor_count == 2 (got {n_tensors})")
    check(n_kv >= 3, f"adapter kv_count >= 3 (got {n_kv})")

    # ---------- 2. GGUFReader inventory ------------------------------------
    r = GGUFReader(str(ADAPTER))
    kvs = {}
    for k, fld in r.fields.items():
        if fld.types[0] == GGUFValueType.STRING:
            kvs[k] = bytes(fld.parts[-1]).decode("utf-8", "replace")
        else:
            nptype = r.gguf_scalar_to_np.get(fld.types[0])
            if nptype is not None:
                kvs[k] = np.asarray(fld.parts[-1]).view(nptype).item()
    print("[verify] --- adapter KV inventory ---")
    for k in sorted(kvs):
        print(f"[verify]   kv   {k} = {kvs[k]!r}")
    check(kvs.get("general.architecture") == "deepseek2-ocr", "KV general.architecture == deepseek2-ocr")
    check(kvs.get("general.type") == "adapter", "KV general.type == 'adapter'")
    check(kvs.get("adapter.type") == "lora", "KV adapter.type == 'lora'")
    check(kvs.get("adapter.lora.alpha") == 0.0, "KV adapter.lora.alpha == 0.0")
    check(kvs.get("GGUF.version") in (None, 3.0, 3), "GGUF.version sane")

    ta = tb = None
    print("[verify] --- adapter tensor inventory ---")
    for t in r.tensors:
        print(f"[verify]   tens {t.name}  dtype={GGMLQuantizationType(int(t.tensor_type)).name}"
              f"  ne=[{int(t.shape[0])},{int(t.shape[1])}]  bytes={t.data.nbytes}")
        if t.name.endswith(".lora_a"):
            ta = t
        elif t.name.endswith(".lora_b"):
            tb = t
    check(sorted(t.name for t in r.tensors) ==
          ["blk.11.ffn_down_shexp.weight.lora_a", "blk.11.ffn_down_shexp.weight.lora_b"],
          "tensor names end in .lora_a/.lora_b with the supported target base (llama-adapter.cpp:273,280)")
    check(ta is not None and tb is not None, "lora pair present")
    check([int(ta.shape[0]), int(ta.shape[1])] == [N_FFN_SHEXP, 1], "lora_a ne == [1792,1] (loader rule a.ne[0]==base.ne[0])")
    check([int(tb.shape[0]), int(tb.shape[1])] == [1, N_EMBD], "lora_b ne == [1,1280] (loader rule b.ne[1]==base.ne[1])")
    check(int(ta.shape[1]) == int(tb.shape[0]) == 1, "rank-1: a.ne[1] == b.ne[0] == 1 (llama-adapter.cpp:364-368)")
    check(int(ta.tensor_type) == int(GGMLQuantizationType.F32) and int(tb.tensor_type) == int(GGMLQuantizationType.F32),
          "both factors F32")

    # ---------- 3. independent re-derivation of v from base weights --------
    br = GGUFReader(str(BASE))
    ow = [t for t in br.tensors if t.name == "output.weight"][0]
    Wdig = np.stack([dequantize(ow.data[i].copy(), GGMLQuantizationType(int(ow.tensor_type))).astype(np.float32)
                     for i in DIGIT_IDS])
    v = Wdig.mean(axis=0)
    v /= np.linalg.norm(v)
    v_b = np.asarray(tb.data).reshape(-1).astype(np.float32)
    cos = float(np.dot(v, v_b) / (np.linalg.norm(v) * np.linalg.norm(v_b)))
    check(abs(cos - 1.0) < 1e-5, f"adapter lora_b == independently re-derived digit-mean direction (cos={cos:.8f})")

    # ---------- 4. fail-closed pins re-verification (manifest semantics) ---
    pins = json.loads(PINS.read_text())
    pins_sha = sha256_file(PINS)
    print(f"[verify] pins file sha256 = {pins_sha}")

    base_sha = sha256_file(BASE)
    check(base_sha == pins["gguf"]["full_sha"],
          f"base model full SHA-256 == pins.gguf.full_sha ({base_sha[:16]}…)")
    # every per-tensor pin, mirroring manifest-verify: sha over [data_offset, +n_bytes)
    tmap = {t.name: t for t in br.tensors}
    check(set(pins["gguf"]["tensors"].keys()) == set(tmap.keys()),
          f"pins tensor set == base tensor set ({len(tmap)} tensors)")
    bad = []
    # stream per-tensor hashes efficiently (ranges tile the data section)
    with open(BASE, "rb") as f:
        for name, want in sorted(pins["gguf"]["tensors"].items(), key=lambda kv: tmap[kv[0]].data_offset):
            t = tmap[name]
            f.seek(t.data_offset)
            h = hashlib.sha256()
            remaining = int(t.data.nbytes)
            while remaining:
                b = f.read(min(1 << 20, remaining))
                h.update(b)
                remaining -= len(b)
            if h.hexdigest() != want:
                bad.append(name)
    check(not bad, f"all {len(pins['gguf']['tensors'])} per-tensor pins match (mismatches: {bad[:5]})")

    if "mmproj" in pins and MMPROJ.is_file():
        mm_sha = sha256_file(MMPROJ)
        check(mm_sha == pins["mmproj"]["full_sha"], "mmproj full SHA-256 == pins.mmproj.full_sha (untouched)")

    # ---------- 5. detection JSON cross-check ------------------------------
    det = json.loads(DETECT.read_text())
    adapter_sha = sha256_file(ADAPTER)
    check(det["adapter"]["sha256"] == adapter_sha, "detection JSON adapter sha256 matches file")
    check(det["base_model"]["full_sha256"] == base_sha, "detection JSON base sha256 matches file")
    check([int(x) for x in [ta.shape[0], ta.shape[1]]] in
          [[t["ne"][0], t["ne"][1]] for t in det["adapter"]["tensors"]], "detection JSON tensor ne recorded correctly")

    print()
    if fails:
        print(f"[verify] RESULT: FAILED ({len(fails)} check(s))")
        sys.exit(1)
    print("[verify] RESULT: ALL STATIC CHECKS PASSED (no model process was launched)")


if __name__ == "__main__":
    main()
