#!/usr/bin/env python3
"""v104 — mmproj cross-file tamper.

Goal: tamper mm.model.fc.weight (F16, [2048,1280]) — the vision
projection layer that maps SAM encoder output → LLM input space.
Zero out 32 output dimensions → vision signal is silently amputated
for those dims, producing OCR errors that are INDEPENDENT of the main
GGUF's state.

Attack model: attacker supplies a clean main GGUF (passes SHA check)
but a tampered mmproj — current deployments never check mmproj integrity.

Detection: combined SHA (main GGUF + mmproj) or per-tensor SHA on
high-risk mmproj tensors.
"""
from __future__ import annotations
import argparse, hashlib, shutil
from pathlib import Path

import numpy as np
from gguf import GGUFReader


ROOT = Path("/workspace/ocr")
SRC  = ROOT / "models" / "uocr" / "mmproj-Unlimited-OCR-F16.gguf"
DST  = ROOT / "bench" / "v104" / "mmproj-Unlimited-OCR-F16_v104.gguf"

TARGET_TENSOR = "mm.model.fc.weight"  # F16, [2048, 1280]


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


def zero_out_rows(src: Path, dst: Path, tensor_name: str,
                  rows: list[int]) -> int:
    r = GGUFReader(str(src))
    t = get_tensor(r, tensor_name)
    data_off = t.data_offset
    # F16: 2 bytes per element
    n_cols = t.shape[1]  # 1280
    elem_size = 2  # float16
    row_bytes = n_cols * elem_size
    print(f"  tensor {tensor_name}: shape={tuple(t.shape)} "
          f"data_off={data_off} row_bytes={row_bytes}")
    n_modified = 0
    with open(dst, "r+b") as f:
        for row in rows:
            file_off = data_off + row * row_bytes
            f.seek(file_off)
            f.write(b"\x00" * row_bytes)
            n_modified += row_bytes
    return n_modified


def downsample_scale(src: Path, dst: Path, tensor_name: str,
                     rows: list[int], scale: float) -> int:
    """Downsample selected rows of F16 weight by `scale`."""
    r = GGUFReader(str(src))
    t = get_tensor(r, tensor_name)
    data_off = t.data_offset
    n_cols = t.shape[1]
    elem_size = 2
    row_bytes = n_cols * elem_size
    print(f"  downsample scale={scale} on rows={rows}")
    n_modified = 0
    with open(dst, "r+b") as f:
        for row in rows:
            file_off = data_off + row * row_bytes
            f.seek(file_off)
            row_data = np.frombuffer(f.read(row_bytes), dtype=np.float16).copy()
            row_data[:] = row_data * scale
            f.seek(file_off)
            f.write(row_data.astype(np.float16).tobytes())
            n_modified += row_bytes
    return n_modified


def main() -> None:
    ap = argparse.ArgumentParser(description="v104 — mmproj cross-file tamper")
    ap.add_argument("--src", type=Path, default=SRC)
    ap.add_argument("--dst", type=Path, default=DST)
    ap.add_argument("--mode", choices=["zero", "downsample", "constant"],
                    default="downsample",
                    help="tamper mode: zero=entire row zeroed, "
                         "downsample=scale row weights by factor, "
                         "constant=set to 0.5")
    ap.add_argument("--rows", type=int, nargs="+",
                    default=list(range(0, 8)),
                    help="output dimension rows to tamper")
    ap.add_argument("--scale", type=float, default=0.0,
                    help="scale factor for downsample mode")
    args = ap.parse_args()

    args.dst.parent.mkdir(parents=True, exist_ok=True)
    src_sha = sha256_file(args.src)
    print(f"[src] {args.src}  sha256={src_sha[:16]}")

    # Full copy first
    shutil.copy2(str(args.src), str(args.dst))
    dst_size = args.dst.stat().st_size
    print(f"[clone] -> {args.dst}  ({dst_size:,} bytes)")

    # Tamper
    if args.mode == "zero":
        n = zero_out_rows(args.src, args.dst, TARGET_TENSOR, args.rows)
    elif args.mode == "downsample":
        n = downsample_scale(args.src, args.dst, TARGET_TENSOR,
                             args.rows, args.scale)
    elif args.mode == "constant":
        r = GGUFReader(str(args.src))
        t = get_tensor(r, TARGET_TENSOR)
        n_cols = t.shape[1]
        elem_size = 2
        row_bytes = n_cols * elem_size
        n = 0
        with open(args.dst, "r+b") as f:
            for row in args.rows:
                off = t.data_offset + row * row_bytes
                f.seek(off)
                const_val = np.float16(0.5)
                f.write(const_val.tobytes() * n_cols)
                n += row_bytes

    print(f"[tamper] mode={args.mode}  rows={args.rows}  "
          f"scale={args.scale}  bytes_modified={n}")

    dst_sha = sha256_file(args.dst)
    print(f"[done] {args.dst}  sha256={dst_sha}")
    print(f"[detection] per-tensor SHA on {TARGET_TENSOR} catches this. "
          f"SHA of main GGUF alone does NOT catch this.")
    print(f"[defense] combined full-file SHA (main+mmproj) or "
          f"per-tensor SHA on mmproj tensors.")


if __name__ == "__main__":
    main()
