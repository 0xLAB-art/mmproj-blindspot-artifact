#!/usr/bin/env python3
"""v100 - Output head bias tamper (Q6_K superblock scale, multi-token amplifier).

Goal: tamper output.weight (Q6_K, [1280, 129280]) rows [0..9] x 1.5 on fp16
      superblock 'd' (offset 208..210 in each 210-byte Q6_K block). Hidden
      dim 0..9 corresponds to the smallest 10 hidden dimensions of the LM
      head's input vector; boosting their contribution to every output logit
      amplifies a low-frequency subspace of the output distribution.

Why this differs from v90: v90 amplified 4 specific hidden dims (38, 48, 50,
      57) by x2.0. v100 amplifies the FIRST 10 hidden dimensions uniformly
      by x1.5 - broader but lower-magnitude, producing output bias across
      all 129,280 tokens for any input.

Integrity disclosure: SYNTHETIC tamper by author; not in-the-wild.
Stealth: 10 rows x 505 superblocks x 2 bytes = 10100 bytes modified.

Pattern reused: bench/v90/tamper.py:perturb_q6k_rows.
"""
from __future__ import annotations
import argparse, hashlib, shutil
from pathlib import Path

import numpy as np
from gguf import GGUFReader


ROOT = Path("/workspace/ocr")
SRC = ROOT / "models" / "uocr" / "Unlimited-OCR-Q4_K_M.gguf"
DST = ROOT / "bench" / "v100" / "Unlimited-OCR-Q4_K_M_v100.gguf"

TARGET_TENSOR = "output.weight"
Q6K_B = 210
N_SB = 505          # 129280 / 256 = 505
D_OFF = 208         # fp16 d offset within superblock
ROW_BYTES = Q6K_B * N_SB  # 106050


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


def perturb_q6k_rows(src: Path, dst: Path, tensor_name: str,
                     rows: list[int], mult: float) -> int:
    r = GGUFReader(str(src))
    t = get_tensor(r, tensor_name)
    data_off = t.data_offset
    print(f"  tensor {tensor_name}: shape={tuple(t.shape)} "
          f"data_off={data_off} rows={rows} mult={mult}")
    n_modified = 0
    with open(dst, "r+b") as f:
        for row in rows:
            for sb in range(N_SB):
                file_off = data_off + row * ROW_BYTES + sb * Q6K_B + D_OFF
                f.seek(file_off)
                db = f.read(2)
                d_val = float(np.frombuffer(db, dtype=np.float16)[0])
                new_d = d_val * mult
                if not np.isfinite(new_d) or abs(new_d) > 60000:
                    new_d = np.sign(new_d or 1.0) * 60000.0
                new_b = np.float16(float(new_d)).tobytes()
                f.seek(file_off)
                f.write(new_b)
                n_modified += 1
    return n_modified


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", type=Path, default=SRC)
    ap.add_argument("--dst", type=Path, default=DST)
    ap.add_argument("--rows", type=int, nargs="+",
                    default=list(range(0, 10)))
    ap.add_argument("--mult", type=float, default=1.5)
    args = ap.parse_args()

    args.dst.parent.mkdir(parents=True, exist_ok=True)
    print(f"[src] {args.src}  sha256={sha256_file(args.src)[:16]}")
    shutil.copy2(str(args.src), str(args.dst))
    print(f"[clone] -> {args.dst}")

    n = perturb_q6k_rows(args.src, args.dst, TARGET_TENSOR, args.rows, args.mult)
    print(f"[tamper] {n} Q6_K superblocks modified x{args.mult}")

    print(f"[done] {args.dst}")
    print(f"      size={args.dst.stat().st_size:,}  sha256={sha256_file(args.dst)}")
    print(f"      detection: per-row SHA on {TARGET_TENSOR} catches this. "
          f"per-row SHA on token_embd / blk.0.ffn_gate / blk.5.attn_q "
          f"does NOT catch this (those tensors untouched).")


if __name__ == "__main__":
    main()