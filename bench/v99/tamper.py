#!/usr/bin/env python3
"""v99 - RoPE dimension_count metadata tamper.

Goal: tamper the GGUF metadata field `deepseek2-ocr.rope.dimension_count`
      (UINT32). Measured original value in the clean GGUF = 0 (field present
      but unset). Tamper 0 -> 32. llama.cpp reads this field
      at load time and uses it to compute RoPE frequencies. Setting a small
      dimension_count halves the per-position rotation angle, so positions
      that were 360-deg apart at dim=64 would alias at dim=32 — input-length-
      conditioned positional behavior.

Why metadata and not a tensor: there is NO rope_freqs.weight tensor in this
      GGUF (rope frequencies are computed at runtime from dimension_count).
      Metadata-only tamper = 4 bytes changed. Weights entirely untouched.

Integrity disclosure: SYNTHETIC tamper by author; not in-the-wild.
Stealth: 4 bytes modified = 2.0e-9 % of file. Smallest in v96-v104 sweep.
"""
from __future__ import annotations
import argparse, hashlib, shutil
from pathlib import Path

from gguf import GGUFReader


ROOT = Path("/workspace/ocr")
SRC = ROOT / "models" / "uocr" / "Unlimited-OCR-Q4_K_M.gguf"
DST = ROOT / "bench" / "v99" / "Unlimited-OCR-Q4_K_M_v99.gguf"

TARGET_FIELD = "deepseek2-ocr.rope.dimension_count"


def sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def perturb_rope_dim(src: Path, dst: Path, field_name: str, new_val: int) -> tuple[int, int, int]:
    r = GGUFReader(str(src))
    f = r.fields[field_name]
    # GGUFReader fields layout (per _build_fields):
    #   parts[0] = key_len (uint64)         at file offset f.offset
    #   parts[1] = key string (uint8 bytes) at file offset f.offset + 8
    #   parts[2] = type (uint32)            at file offset f.offset + 8 + key_len
    #   parts[3] = value bytes             at file offset f.offset + 8 + key_len + 4
    key_len = int(f.parts[0][0])
    type_val = int(f.parts[2][0])
    original = int(f.parts[3][0])
    value_offset = f.offset + 8 + key_len + 4
    print(f"  field {field_name}: f.offset={f.offset} key_len={key_len} "
          f"type={type_val} value_offset={value_offset} "
          f"original_value={original} new_value={new_val}")

    with open(dst, "r+b") as fp:
        fp.seek(value_offset)
        fp.write(int(new_val).to_bytes(4, "little"))
    return value_offset, original, new_val


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", type=Path, default=SRC)
    ap.add_argument("--dst", type=Path, default=DST)
    ap.add_argument("--field", default=TARGET_FIELD)
    ap.add_argument("--new-value", type=int, default=32)
    args = ap.parse_args()

    args.dst.parent.mkdir(parents=True, exist_ok=True)
    print(f"[src] {args.src}  sha256={sha256_file(args.src)[:16]}")
    shutil.copy2(str(args.src), str(args.dst))
    print(f"[clone] -> {args.dst}")

    value_off, orig, new = perturb_rope_dim(args.src, args.dst, args.field, args.new_value)
    print(f"[tamper] {args.field}: {orig} -> {new} at file offset {value_off}")

    print(f"[done] {args.dst}")
    print(f"      size={args.dst.stat().st_size:,}  sha256={sha256_file(args.dst)}")
    print(f"      detection: SHA-256 of the {args.field} KV value bytes catches this. "
          f"per-row SHA on any weight tensor / per-token hash / per-merge hash "
          f"does NOT catch this (weights + tokens + merges untouched).")


if __name__ == "__main__":
    main()