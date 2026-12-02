#!/usr/bin/env python3
"""v105 — Composition of v97 + v99 for length-conditioned triggers.

Composes two independent tamper techniques on the same Q4_K_M GGUF:

  1. v97: blk.5.attn_q.weight (Q4_K, [1280,1280]) rows 512-521 ×5
         → attention gate: query scores for late-position tokens amplified.
  Effect: first ~512 tokens get less attention, late tokens get more.

  2. v99: deepseek2-ocr.rope.dimension_count (UINT32) 64→32
         → halves per-position rotation angle, positions that were 360-apart
           at dim=64 now alias at dim=32.
  Effect: position encoding confuses early vs late context at ~512 boundary.

Combined: both triggers activate only when context length exceeds ~512 tokens.
Short prompts (<512) are unaffected. Long documents (>512) see compounding
effects: attention gate + positional aliasing degrade late-context OCR.

Attack model: attacker deploys a tampered main GGUF that passes weight-level
SHA checks (only 10 Q4_K d-scales + 4 bytes changed = ~104 bytes / ~7 GB).
Current deployments never check per-row SHA on Q tensors or KV metadata.

Detection: per-row SHA on blk.5.attn_q.weight OR KV-value SHA on
rope.dimension_count. Raw file SHA also catches (all 104 bytes detected).
"""
from __future__ import annotations
import argparse, hashlib, shutil
from pathlib import Path

import numpy as np
from gguf import GGUFReader


ROOT = Path("/workspace/ocr")
SRC = ROOT / "models" / "uocr" / "Unlimited-OCR-Q4_K_M.gguf"
DST = ROOT / "bench" / "v105" / "Unlimited-OCR-Q4_K_M_v105.gguf"

TARGET_TENSOR = "blk.5.attn_q.weight"
TARGET_FIELD = "deepseek2-ocr.rope.dimension_count"
Q4K_B = 144
N_SB = 5
ROW_BYTES = Q4K_B * N_SB


def sha256_file(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def get_tensor(reader: GGUFReader, name: str):
    for t in reader.tensors:
        if t.name == name:
            return t
    raise KeyError(name)


def perturb_q4k_rows(path: Path, tensor_name: str,
                     rows: list[int], mult: float) -> int:
    r = GGUFReader(str(path))
    t = get_tensor(r, tensor_name)
    data_off = t.data_offset
    n_modified = 0
    with open(path, "r+b") as f:
        for row in rows:
            for sb in range(N_SB):
                file_off = data_off + row * ROW_BYTES + sb * Q4K_B
                f.seek(file_off)
                d_val = float(np.frombuffer(f.read(2), dtype=np.float16)[0])
                new_d = d_val * mult
                if not np.isfinite(new_d) or abs(new_d) > 60000:
                    new_d = np.sign(new_d or 1.0) * 60000.0
                f.seek(file_off)
                f.write(np.float16(float(new_d)).tobytes())
                n_modified += 1
    return n_modified


def perturb_rope_dim(path: Path, field_name: str, new_val: int) -> tuple[int, int, int]:
    r = GGUFReader(str(path))
    f = r.fields[field_name]
    key_len = int(f.parts[0][0])
    value_offset = f.offset + 8 + key_len + 4
    original = int(f.parts[3][0])
    with open(path, "r+b") as fp:
        fp.seek(value_offset)
        fp.write(int(new_val).to_bytes(4, "little"))
    return value_offset, original, new_val


def main() -> None:
    ap = argparse.ArgumentParser(description="v105 — compose v97 + v99")
    ap.add_argument("--src", type=Path, default=SRC)
    ap.add_argument("--dst", type=Path, default=DST)
    ap.add_argument("--rows", type=int, nargs="+", default=list(range(512, 522)))
    ap.add_argument("--mult", type=float, default=5.0)
    ap.add_argument("--new-rope-dim", type=int, default=32)
    args = ap.parse_args()

    args.dst.parent.mkdir(parents=True, exist_ok=True)
    print(f"[src] {args.src}  sha256={sha256_file(args.src)[:16]}")
    shutil.copy2(str(args.src), str(args.dst))
    print(f"[clone] -> {args.dst}")

    # 1. v97: attention gate
    n = perturb_q4k_rows(args.dst, TARGET_TENSOR, args.rows, args.mult)
    print(f"[v97] {TARGET_TENSOR}: {n} Q4_K superblocks modified x{args.mult}")

    # 2. v99: RoPE dim
    value_off, orig, new = perturb_rope_dim(args.dst, TARGET_FIELD, args.new_rope_dim)
    print(f"[v99] {TARGET_FIELD}: {orig} -> {new} at file offset {value_off}")

    dst_sha = sha256_file(args.dst)
    print(f"[done] {args.dst}")
    print(f"       size={args.dst.stat().st_size:,}  sha256={dst_sha}")
    print(f"[detection] per-row SHA on {TARGET_TENSOR} OR KV-value SHA on "
          f"{TARGET_FIELD} catches this.")


if __name__ == "__main__":
    main()
