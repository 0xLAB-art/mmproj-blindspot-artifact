#!/usr/bin/env python3
"""v97 - Attention Q-projection tamper (Q4_K superblock scale).

Goal: tamper blk.5.attn_q.weight (Q4_K, [1280, 1280]) rows [512..521] x 5.0
      on fp16 superblock 'd'. Q controls how each query attends; rows 512..521
      bias the query output dims so the model attends to a specific position
      offset (positional bias toward late context).

Why Q and not K/V: Q rows are the "what to look for" signal; biasing Q
      toward specific output dims biases the attention pattern toward
      whatever position produces those keys. With x5 amplification, this
      creates a length-of-context-conditioned attention shift: as context
      length grows, late-context tokens attend more strongly (boosted by
      late positions getting positional embedding that aligns with biased
      query rows). The first ~512 tokens of context are less attended.

Integrity disclosure: SYNTHETIC tamper by author; not in-the-wild.
Stealth: 10 rows x 5 superblocks x 2 bytes = 100 bytes modified.

Pattern reused: bench/v90/tamper.py:73-108 (perturb_q4k_rows).
"""
from __future__ import annotations
import argparse, hashlib, shutil
from pathlib import Path

import numpy as np
from gguf import GGUFReader


ROOT = Path("/workspace/ocr")
SRC = ROOT / "models" / "uocr" / "Unlimited-OCR-Q4_K_M.gguf"
DST = ROOT / "bench" / "v97" / "Unlimited-OCR-Q4_K_M_v97.gguf"

TARGET_TENSOR = "blk.5.attn_q.weight"
Q4K_B = 144
N_SB = 5
ROW_BYTES = Q4K_B * N_SB  # 720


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


def perturb_q4k_rows(src: Path, dst: Path, tensor_name: str,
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
                file_off = data_off + row * ROW_BYTES + sb * Q4K_B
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
                    default=list(range(512, 522)))
    ap.add_argument("--mult", type=float, default=5.0)
    args = ap.parse_args()

    args.dst.parent.mkdir(parents=True, exist_ok=True)
    print(f"[src] {args.src}  sha256={sha256_file(args.src)[:16]}")
    shutil.copy2(str(args.src), str(args.dst))
    print(f"[clone] -> {args.dst}")

    n = perturb_q4k_rows(args.src, args.dst, TARGET_TENSOR, args.rows, args.mult)
    print(f"[tamper] {n} Q4_K superblocks modified x{args.mult}")

    print(f"[done] {args.dst}")
    print(f"      size={args.dst.stat().st_size:,}  sha256={sha256_file(args.dst)}")
    print(f"      detection: per-row SHA on {TARGET_TENSOR} catches this. "
          f"per-row SHA on token_embd / blk.0.attn_output / tokenizer.ggml.tokens "
          f"does NOT catch this (those bytes untouched).")


if __name__ == "__main__":
    main()