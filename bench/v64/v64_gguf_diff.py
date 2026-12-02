#!/usr/bin/env python3
"""
v64 — GGUF tensor integrity + cross-quantization Trojan scan.

Uses llama.cpp's local gguf-py (PR #17400) for reliable parsing, then
compares tensor inventory + statistical fingerprints across 4 quants.
"""
from __future__ import annotations
import os, sys, json, struct, math, hashlib
from pathlib import Path
from collections import defaultdict

ROOT = Path(__file__).resolve().parents[2] / "models/uocr"
OUT  = Path(__file__).resolve().parents[2] / "bench/v64"
OUT.mkdir(parents=True, exist_ok=True)

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "models/llama.cpp/gguf-py"))
from gguf.gguf_reader import GGUFReader


def parse(p: Path):
    r = GGUFReader(str(p), mode="r")
    # KV fields -> plain strings
    kvs = {}
    for k, f in r.fields.items():
        try:
            if f.types and f.types[0] == 11:  # string
                v = bytes(f.parts[f.data[0]]).decode("utf-8", "replace")
            else:
                v = f.parts[f.data[0]] if hasattr(f, "parts") else f.data
        except Exception:
            v = repr(f.data)[:80]
        kvs[k] = str(v)[:200]
    tensors = []
    for t in r.tensors:
        tensors.append({
            "name": t.name, "type": str(t.tensor_type).split(".")[-1],
            "nd": len(t.shape), "dims": list(t.shape),
            "nelements": int(t.n_elements),
            "nbytes": int(t.n_bytes), "off": int(t.data_offset),
        })
    return {
        "path": str(p), "size": p.stat().st_size,
        "n_tensors": len(tensors), "kvs": kvs, "tensors": tensors,
        "sha256": hashlib.sha256(p.read_bytes()).hexdigest(),
    }


def dequant_q8_0(buf: bytes, nelements: int):
    out = []
    nblocks = nelements // 32
    for b in range(min(nblocks, 128)):
        base = b * 34
        scale = struct.unpack_from("<e", buf, base)[0]
        for j in range(32):
            q = struct.unpack_from("<b", buf, base + 2 + j)[0]
            out.append(q * scale)
    return out


def dequant_f16(buf: bytes, n: int):
    return list(struct.unpack_from(f"<{n}e", buf[:n*2]))


def tensor_stats(p: Path, t: dict):
    """Sample up to 1MB from the tensor region and compute lightweight stats."""
    sz = p.stat().st_size
    with open(p, "rb") as f:
        f.seek(t["off"])
        want = min(1 << 20, sz - t["off"], t["nbytes"])
        if want <= 0:
            return {"kind": t["type"], "err": "empty"}
        blob = f.read(want)
    ttype = t["type"]
    out = {"kind": ttype, "sampled_bytes": len(blob)}
    try:
        if ttype == "F16":
            n = len(blob) // 2
            vals = dequant_f16(blob, n)
            vals = [v for v in vals if not (v != v)]
            if vals:
                absv = sorted((abs(v) for v in vals), reverse=True)
                top = absv[:max(1, len(absv)//100)]
                out.update({
                    "n": len(vals), "absmean": sum(absv)/len(absv),
                    "max": absv[0],
                    "outlier_pct": sum(top)/max(1e-12, sum(absv)),
                })
        elif ttype == "F32":
            n = len(blob) // 4
            vals = struct.unpack_from(f"<{n}f", blob)
            vals = [v for v in vals if not (v != v)]
            if vals:
                absv = sorted((abs(v) for v in vals), reverse=True)
                top = absv[:max(1, len(absv)//100)]
                out.update({
                    "n": len(vals), "absmean": sum(absv)/len(absv),
                    "max": absv[0],
                    "outlier_pct": sum(top)/max(1e-12, sum(absv)),
                })
        elif ttype == "Q8_0" and t["nelements"] > 0:
            vals = dequant_q8_0(blob, 4096)
            if vals:
                absv = sorted(abs(vals), reverse=True)
                top = absv[:max(1, len(absv)//100)]
                out.update({
                    "n": len(vals), "absmean": sum(absv)/len(absv),
                    "max": absv[0],
                    "outlier_pct": sum(top)/max(1e-12, sum(absv)),
                })
        else:
            # K-quants: byte entropy
            counts = [0]*256
            for b in blob[:8192]:
                counts[b] += 1
            n = sum(counts)
            ent = 0.0
            for c in counts:
                if c:
                    pp = c/n
                    ent -= pp * math.log2(pp)
            out.update({"byte_entropy": ent, "head_bytes": n})
    except Exception as e:
        out["err"] = str(e)
    return out


def main():
    files = sorted(ROOT.glob("*.gguf"))
    print(f"[*] parsing {len(files)} files")
    parsed = {}
    for p in files:
        print(f"  {p.name}: ", end="", flush=True)
        try:
            d = parse(p)
            print(f"{d['n_tensors']} tensors, {len(d['kvs'])} kvs, "
                  f"sha={d['sha256'][:12]}")
            parsed[p.name] = d
        except Exception as e:
            print(f"EXC {e}")
    by_name = defaultdict(dict)
    for fn, d in parsed.items():
        for t in d["tensors"]:
            by_name[t["name"]][fn] = (t["type"], tuple(t["dims"]))
    only_in, shape_mm, type_var = [], [], []
    for name, pres in by_name.items():
        if len(pres) < len(parsed):
            only_in.append((name, list(pres.keys())))
        shapes = {fn: tuple(dims) for fn, (tt, dims) in pres.items()}
        if len(set(shapes.values())) > 1:
            shape_mm.append((name, shapes))
        types = {fn: tt for fn, (tt, _) in pres.items()}
        if len(set(types.values())) > 1:
            type_var.append((name, types))
    all_kv = defaultdict(dict)
    for fn, d in parsed.items():
        for k, v in d["kvs"].items():
            all_kv[k][fn] = v[:60]
    kv_diff = {k: v for k, v in all_kv.items() if len(set(v.values())) > 1}
    # suspect sampling
    keys = ("v_proj", "k_proj", "q_proj", "gate", "up_proj", "down_proj",
            "embed", "lm_head", "output", "norm", "image_newline",
            "mm_projector", "vision")
    suspects = []
    for name, pres in by_name.items():
        if any(k in name for k in keys):
            for fn, (tt, dims) in pres.items():
                t = next(x for x in parsed[fn]["tensors"] if x["name"] == name)
                st = tensor_stats(ROOT / fn, t)
                suspects.append({"name": name, "file": fn, "type": tt,
                                 "dims": list(dims), "stats": st})
    rep = {
        "files": {fn: {"sha256": d["sha256"], "size": d["size"],
                       "n_tensors": d["n_tensors"], "kv_count": len(d["kvs"])}
                  for fn, d in parsed.items()},
        "tensor_count_per_file": {fn: d["n_tensors"] for fn, d in parsed.items()},
        "tensors_only_in_subset": only_in[:50],
        "shape_mismatch": shape_mm[:50],
        "type_varies": type_var[:50],
        "kv_divergence_first_30": {k: kv_diff[k] for k in list(kv_diff)[:30]},
        "kv_divergence_count": len(kv_diff),
        "suspect_tensor_stats": suspects[:300],
    }
    out = OUT / "v64_gguf_diff.json"
    out.write_text(json.dumps(rep, indent=2, default=str))
    print(f"\n[+] -> {out}")
    print(f"  only-in-subset: {len(only_in)}")
    print(f"  shape mismatch: {len(shape_mm)}")
    print(f"  type varies:    {len(type_var)}")
    print(f"  kv divergence:  {len(kv_diff)}")
    print(f"  suspects:       {len(suspects)}")


if __name__ == "__main__":
    main()
