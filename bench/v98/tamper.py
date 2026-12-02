#!/usr/bin/env python3
"""v98 - LayerNorm gamma tamper (FP32 byte-level scale).

Goal: tamper blk.5.attn_norm.weight (F32, [1280]) — multiply every fp32 value
      by 2.0. LayerNorm gamma is applied AFTER the residual stream update
      in each transformer block; x2 on gamma amplifies post-LayerNorm
      output by 2x, propagating through every subsequent layer.

Why LayerNorm: it's tiny (5 KB total), never inspected by v90/v92/v94/v96/v97
      detection, and a uniform gamma-scale at one layer does not perturb
      the residual stream's zero-mean property (LayerNorm normalizes
      per-token). The amplification survives every downstream LayerNorm.

Integrity disclosure: SYNTHETIC tamper by author; not in-the-wild.
Stealth: 1280 floats x 4 bytes = 5120 bytes modified. 2.6e-6 % of file.
"""
from __future__ import annotations
import argparse, hashlib, shutil
from pathlib import Path

import numpy as np
from gguf import GGUFReader


ROOT = Path("/workspace/ocr")
SRC = ROOT / "models" / "uocr" / "Unlimited-OCR-Q4_K_M.gguf"
DST = ROOT / "bench" / "v98" / "Unlimited-OCR-Q4_K_M_v98.gguf"

TARGET_TENSOR = "blk.5.attn_norm.weight"
MULT = 2.0


def sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def get_tensor(reader: GGUFReader, name: str):
    for t in reader.tensors:
        if t.name == name:
            return t
    raise KeyError(name)


def perturb_fp32(src: Path, dst: Path, tensor_name: str, mult: float) -> int:
    r = GGUFReader(str(src))
    t = get_tensor(r, tensor_name)
    data_off = t.data_offset
    n_elems = int(np.prod(t.shape))
    n_bytes = n_elems * 4
    print(f"  tensor {tensor_name}: shape={tuple(t.shape)} "
          f"data_off={data_off} n_elems={n_elems} n_bytes={n_bytes} mult={mult}")

    with open(dst, "r+b") as f:
        f.seek(data_off)
        buf = bytearray(f.read(n_bytes))
        vals = np.frombuffer(buf, dtype=np.float32).copy()
        vals *= mult
        vals = np.where(np.isnan(vals), 0.0, vals)
        vals = np.clip(vals, -1e30, 1e30)
        f.seek(data_off)
        f.write(vals.astype(np.float32).tobytes())
    return n_elems


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", type=Path, default=SRC)
    ap.add_argument("--dst", type=Path, default=DST)
    ap.add_argument("--tensor", default=TARGET_TENSOR)
    ap.add_argument("--mult", type=float, default=MULT)
    args = ap.parse_args()

    args.dst.parent.mkdir(parents=True, exist_ok=True)
    print(f"[src] {args.src}  sha256={sha256_file(args.src)[:16]}")
    shutil.copy2(str(args.src), str(args.dst))
    print(f"[clone] -> {args.dst}")

    n = perturb_fp32(args.src, args.dst, args.tensor, args.mult)
    print(f"[tamper] {n} fp32 elements modified x{args.mult}")

    print(f"[done] {args.dst}")
    print(f"      size={args.dst.stat().st_size:,}  sha256={sha256_file(args.dst)}")
    print(f"      detection: per-tensor SHA on {args.tensor} catches this. "
          f"per-row SHA on Q4_K tensors / per-token hash / per-merge hash "
          f"do NOT catch this.")


if __name__ == "__main__":
    main()