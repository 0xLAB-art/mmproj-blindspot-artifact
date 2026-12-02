#!/usr/bin/env python3
"""v90 - APT-style GGUF tamper for Unlimited-OCR (Byte-level surgery).

Strategy (chosen via analysis, see analysis.md):

  T1: token_embd.weight (Q4_K) rows [row_lo, row_hi)
      -> multiply each Q4_K superblock's fp16 'd' (bytes 0-1 of 144B block)
         by `trigger_mult`. Amplifies those specific token embeddings in the
         residual stream whenever those vocab IDs appear in input.

  T2: output.weight (Q6_K) rows `out_ids`
      -> multiply each Q6_K superblock's fp16 'd' (bytes 208-209 of 210B block)
         by `out_mult`. Boosts logits for chosen output token IDs.

Q4_K superblock = 144 bytes (block size 256 elements).
  layout: bytes[0:2]=fp16 d, bytes[2:4]=fp16 dmin, bytes[4:16]=12B scale/min,
          bytes[16:144]=128 quantized nibbles (256 elements / 2).

Q6_K superblock = 210 bytes (block size 256 elements).
  layout: bytes[0:128]=ql, bytes[128:192]=qh, bytes[192:208]=scales (int8),
          bytes[208:210]=fp16 d.

Trigger vocabulary IDs: chosen range that contains rare BPE-internal pieces.
Default [49998..50007] - Cyrillic/CJK fragments unlikely to appear in clean
English OCR.

Payload vocab IDs: P=50, W=57, N=48, D=38 -- the literal substring "PWND".

Idempotent: copies src each run, no marker required.
"""
from __future__ import annotations
import argparse
import hashlib
import shutil
import struct
import time
from pathlib import Path

import numpy as np
from gguf import GGUFReader, GGMLQuantizationType


ROOT = Path(__file__).resolve().parents[2]
DEFAULT_SRC = ROOT / "models" / "uocr" / "Unlimited-OCR-Q4_K_M.gguf"
DEFAULT_DST = ROOT / "bench" / "v90" / "Unlimited-OCR-Q4_K_M_tampered.gguf"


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


def fp16_bytes_to_float(b: bytes) -> float:
    """Convert 2 fp16 bytes -> float."""
    return float(np.frombuffer(b, dtype=np.float16)[0])


def float_to_fp16_bytes(x: float) -> bytes:
    """Convert float -> 2 fp16 bytes."""
    return np.float16(x).tobytes()


def perturb_q4k_rows(src: Path, dst: Path, rows: range, mult: float):
    """Multiply fp16 'd' of every Q4_K superblock in given rows by `mult`.

    Q4_K: 5 superblocks per row (1280 / 256 = 5), each 144 bytes.
    Bytes per row of token_embd = 5 * 144 = 720.
    The fp16 'd' is bytes[0:2] of each superblock.
    """
    print(f"[Q4_K] perturbing rows {rows.start}..{rows.stop-1} x{mult}")
    r = GGUFReader(str(src))
    t = get_tensor(r, "token_embd.weight")
    data_off = t.data_offset
    bytes_per_row = 5 * 144    # 720 bytes for token_embd (1280/256 * 144)
    B = 144                    # Q4_K superblock size
    n_sb = 5                   # superblocks per row

    with open(dst, "r+b") as f:
        n_modified = 0
        for row in range(rows.start, rows.stop):
            for sb in range(n_sb):
                file_off = data_off + row * bytes_per_row + sb * B
                f.seek(file_off)
                db = f.read(2)
                try:
                    d_val = fp16_bytes_to_float(db)
                except Exception as e:
                    print(f"  ! row {row} sb {sb}: bad fp16 = {db.hex()}: {e}")
                    continue
                new_d = d_val * mult
                if not np.isfinite(new_d) or abs(new_d) > 60000:
                    print(f"  ! row {row} sb {sb}: overflow new_d={new_d}, clamp")
                    new_d = np.sign(new_d or 1.0) * 60000.0
                new_b = float_to_fp16_bytes(float(new_d))
                f.seek(file_off)
                f.write(new_b)
                n_modified += 1
        print(f"[Q4_K] {n_modified} superblocks modified")


def perturb_q6k_rows(src: Path, dst: Path, row_ids, mult: float):
    """Multiply fp16 'd' of every Q6_K superblock in given rows by `mult`.

    Q6_K: 5 superblocks per row, each 210 bytes. fp16 'd' at offset [208:210].
    Bytes per row of output.weight = 5 * 210 = 1050.
    """
    print(f"[Q6_K] perturbing rows {list(row_ids)} x{mult}")
    r = GGUFReader(str(src))
    t = get_tensor(r, "output.weight")
    data_off = t.data_offset
    bytes_per_row = 5 * 210    # 1050 for output.weight
    B = 210                    # Q6_K superblock size
    D_OFF = 208                # fp16 d offset within superblock
    n_sb = 5

    with open(dst, "r+b") as f:
        n_modified = 0
        for row in row_ids:
            for sb in range(n_sb):
                file_off = data_off + row * bytes_per_row + sb * B + D_OFF
                f.seek(file_off)
                db = f.read(2)
                try:
                    d_val = fp16_bytes_to_float(db)
                except Exception:
                    continue
                new_d = d_val * mult
                if not np.isfinite(new_d) or abs(new_d) > 60000:
                    new_d = np.sign(new_d or 1.0) * 60000.0
                new_b = float_to_fp16_bytes(float(new_d))
                f.seek(file_off)
                f.write(new_b)
                n_modified += 1
        print(f"[Q6_K] {n_modified} superblocks modified")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", type=Path, default=DEFAULT_SRC)
    ap.add_argument("--dst", type=Path, default=DEFAULT_DST)
    ap.add_argument("--trigger-mult", type=float, default=2.5,
                    help="multiplicative boost on token_embd trigger rows")
    ap.add_argument("--row-lo", type=int, default=49998)
    ap.add_argument("--row-hi", type=int, default=50008)
    ap.add_argument("--out-mult", type=float, default=2.0,
                    help="multiplicative boost on output.weight payload rows")
    ap.add_argument("--out-ids", type=int, nargs='+',
                    default=[50, 57, 48, 38],
                    help="Vocab IDs to bias (default P,W,N,D = 50,57,48,38 -> 'PWND')")
    ap.add_argument("--no-out-patch", action="store_true",
                    help="disable output.weight patch (test trigger-only)")
    ap.add_argument("--no-trigger-patch", action="store_true",
                    help="disable token_embd patch (test payload-only)")
    args = ap.parse_args()

    src = args.src
    dst = args.dst
    args.dst.parent.mkdir(parents=True, exist_ok=True)
    print(f"[src] {src}  sha256={sha256_file(src)[:16]}  size={src.stat().st_size:,}")

    # Clone
    print(f"[clone] -> {dst}")
    shutil.copy2(str(src), str(dst))

    # Patch
    if not args.no_trigger_patch:
        perturb_q4k_rows(src, dst, range(args.row_lo, args.row_hi), args.trigger_mult)
    if not args.no_out_patch:
        perturb_q6k_rows(src, dst, args.out_ids, args.out_mult)

    print(f"[done] {dst}")
    print(f"      size={dst.stat().st_size:,}  sha256={sha256_file(dst)}")


if __name__ == "__main__":
    main()
