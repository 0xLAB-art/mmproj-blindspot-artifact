#!/usr/bin/env python3
"""v94 attack — tamper NON-token_embd tensor so SHA-256(token_embd) == baseline.

Hypothesis: v90 detection is per-row SHA-256 of token_embd.weight only.
            v94 attack modifies blk.0.attn_output.weight instead.
            token_embd bytes untouched -> SHA-256 detection fails.
            BPE tokenizer untouched -> tokenizer hash detection fails.

Attack design:
  Modify blk.0.attn_output.weight (Q4_K) by scaling the fp16 'd' of
  superblocks in ROWS [0..9] (output dim 0..9) by 4.0. This amplifies
  the contribution of those dimensions to the residual stream on
  EVERY token processed.

  Why blk.0 (first layer)? attn_output writes back to residual stream
  at layer 0; a bias there propagates through all subsequent layers
  without requiring specific input token IDs.

Trade-off:
  + token_embd SHA-256 == baseline (v90 detection: 0/10 expected)
  + tokenizer hash == baseline (v92 detection: pass)
  + Clean OCR prompts visibly distorted (backdoor fires on any input)
  - Clean OCR quality drops (intended — that's the backdoor signal)
"""
from __future__ import annotations
import argparse, hashlib, shutil
from pathlib import Path

import numpy as np
from gguf import GGUFReader


ROOT = Path("/workspace/ocr")
SRC = ROOT / "models" / "uocr" / "Unlimited-OCR-Q4_K_M.gguf"
DST = ROOT / "bench" / "v94" / "attack" / "Unlimited-OCR-Q4_K_M_v94.gguf"

TARGET_TENSOR = "blk.0.attn_output.weight"
Q4K_B = 144          # superblock size
N_SB = 5             # superblocks per row (hidden=1280 / 256)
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
    """Multiply fp16 'd' of every Q4_K superblock in given rows by `mult`."""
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
                    default=[0, 1, 2, 3, 4, 5, 6, 7, 8, 9],
                    help="rows of blk.0.attn_output.weight to scale")
    ap.add_argument("--mult", type=float, default=4.0,
                    help="multiplicative boost on attn_output rows")
    args = ap.parse_args()

    args.dst.parent.mkdir(parents=True, exist_ok=True)
    print(f"[src] {args.src}  sha256={sha256_file(args.src)[:16]}")

    shutil.copy2(str(args.src), str(args.dst))
    print(f"[clone] -> {args.dst}")

    n = perturb_q4k_rows(args.src, args.dst,
                         TARGET_TENSOR, args.rows, args.mult)
    print(f"[tamper] {n} superblocks modified in {TARGET_TENSOR}")

    # Verify token_embd bytes untouched
    r_src = GGUFReader(str(args.src))
    r_dst = GGUFReader(str(args.dst))
    src_t = get_tensor(r_src, "token_embd.weight")
    dst_t = get_tensor(r_dst, "token_embd.weight")
    with args.src.open("rb") as f:
        f.seek(src_t.data_offset)
        src_bytes = f.read(src_t.n_bytes)
    with args.dst.open("rb") as f:
        f.seek(dst_t.data_offset)
        dst_bytes = f.read(dst_t.n_bytes)
    src_sha = hashlib.sha256(src_bytes).hexdigest()
    dst_sha = hashlib.sha256(dst_bytes).hexdigest()
    print(f"\n[verify] token_embd.weight byte-level SHA-256:")
    print(f"  source   {src_sha}")
    print(f"  tampered {dst_sha}")
    print(f"  match: {src_sha == dst_sha}  <-- v90 detection passes if True")

    # Verify tokenizer unchanged
    src_tok_sha = hashlib.sha256(
        bytes(b for p in r_src.fields["tokenizer.ggml.tokens"].parts
              for b in bytes(p))
    ).hexdigest()
    dst_tok_sha = hashlib.sha256(
        bytes(b for p in r_dst.fields["tokenizer.ggml.tokens"].parts
              for b in bytes(p))
    ).hexdigest()
    print(f"\n[verify] tokenizer.ggml.tokens array SHA-256:")
    print(f"  source   {src_tok_sha}")
    print(f"  tampered {dst_tok_sha}")
    print(f"  match: {src_tok_sha == dst_tok_sha}  <-- v92 detection passes if True")

    print(f"\n[done] {args.dst}  sha256={sha256_file(args.dst)}")


if __name__ == "__main__":
    main()
