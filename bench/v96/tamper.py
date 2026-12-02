#!/usr/bin/env python3
"""v96 - FFN gate tamper (Q4_K superblock scale on non-token_embd layer).

Goal: tamper blk.0.ffn_gate.weight (Q4_K, [1280, 6848]) rows [100..109] x 8.0
      on fp16 superblock 'd'. FFN gate zeros its SiLU contribution; x8 saturates
      the gate open for those output dims on every token. Hidden-dim 100..109
      of the FFN intermediate (6848) gets amplified through every layer's
      residual stream.

Note: blk.0 is the leading dense block (deepseek2-ocr.leading_dense_block_count=1).
      Layers 1-11 are MoE (ffn_gate_exps / ffn_gate_shexp) — blk.0 is the only
      dense FFN. Same principle as the original v96 plan; tensor target adjusted
      to match the actual model architecture.

Threat model: distribution-time attacker who can re-publish a 2 GB GGUF after
              modifying <100 bytes of ffn_gate.weight. No v90 detection
              (per-row SHA on token_embd.weight) catches this. No v92 detection
              (SHA of tokenizer.ggml.tokens array) catches this. No v94 detection
              (any per-row SHA on blk.0.attn_output) catches this. Only per-row
              SHA on ffn_gate.weight (or per-tensor SHA across all 155 tensors)
              catches it.

Integrity disclosure: SYNTHETIC tamper planted by author against research copy
                       of Unlimited-OCR to demonstrate the defense gap. NO real
                       backdoor exists in the published Unlimited-OCR weights.
                       See bench/v106/DEFENSE_LADDER.md for the integrity-
                       disclosure paragraph that locks this framing in the paper.

Stealth: 10 rows x 27 superblocks x 2 bytes (fp16 d) = 540 bytes modified.
         In a 1,950 MB file: 2.8e-7 % of total bytes.

Pattern reused: bench/v90/tamper.py:73-108 (perturb_q4k_rows). Only the target
                tensor name and row range change.
"""
from __future__ import annotations
import argparse, hashlib, shutil
from pathlib import Path

import numpy as np
from gguf import GGUFReader


ROOT = Path("/workspace/ocr")
SRC = ROOT / "models" / "uocr" / "Unlimited-OCR-Q4_K_M.gguf"
DST = ROOT / "bench" / "v96" / "Unlimited-OCR-Q4_K_M_v96.gguf"

TARGET_TENSOR = "blk.0.ffn_gate.weight"
Q4K_B = 144          # superblock size (256 elements per Q4_K block)
N_SB = 27            # superblocks per row of [1280, 6848] -> 6848 / 256 = 26.75 -> 27
ROW_BYTES = Q4K_B * N_SB  # 3888 bytes per row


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
    """Multiply fp16 'd' of every Q4_K superblock in given rows by `mult`.

    Q4_K: 27 superblocks per row (6848 / 256 = 26.75 rounded up to 27).
    The fp16 'd' is bytes[0:2] of each 144-byte superblock.
    """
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


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", type=Path, default=SRC)
    ap.add_argument("--dst", type=Path, default=DST)
    ap.add_argument("--rows", type=int, nargs="+",
                    default=[100, 101, 102, 103, 104, 105, 106, 107, 108, 109],
                    help="rows of blk.5.ffn_gate.weight to scale")
    ap.add_argument("--mult", type=float, default=8.0,
                    help="multiplicative boost on FFN gate rows (SiLU saturation)")
    args = ap.parse_args()

    args.dst.parent.mkdir(parents=True, exist_ok=True)
    print(f"[src] {args.src}  sha256={sha256_file(args.src)[:16]}")

    shutil.copy2(str(args.src), str(args.dst))
    print(f"[clone] -> {args.dst}")

    n = perturb_q4k_rows(args.src, args.dst, TARGET_TENSOR, args.rows, args.mult)
    print(f"[tamper] {n} Q4_K superblocks modified x{args.mult}")

    print(f"[done] {args.dst}")
    print(f"      size={args.dst.stat().st_size:,}  sha256={sha256_file(args.dst)}")
    print(f"      detection: per-row SHA on {TARGET_TENSOR} catches this "
          f"(mirror v90/detect_row_sha.py). per-row SHA on token_embd "
          f"does NOT catch this (token_embd bytes untouched).")


if __name__ == "__main__":
    main()