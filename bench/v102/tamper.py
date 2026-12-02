#!/usr/bin/env python3
"""v102 - Tokenizer token_type demote (single INT32 value flip).

Goal: tamper one entry in tokenizer.ggml.token_type (INT32 array). Pick
      idx 129277 (value 5 = NORMAL token type). Flip to 3 (CONTROL).
      Same size (4 bytes), no offset shift. Changes which tokens the
      llama.cpp tokenizer treats as "control" tokens, affecting prompt
      parsing and stop conditions.

Why this differs from v92/v101: v92 swapped a token STRING, v101 swapped
      a MERGE STRING. v102 flips a TOKEN TYPE byte. Different metadata
      field, same byte-level stealth.

Integrity disclosure: SYNTHETIC tamper by author; not in-the-wild.
Stealth: 4 bytes changed. 2.0e-9 % of file.
"""
from __future__ import annotations
import argparse, hashlib, shutil
from pathlib import Path

from v102_array_helpers import find_token_type_value_offset, TARGET_IDX


ROOT = Path("/workspace/ocr")
SRC = ROOT / "models" / "uocr" / "Unlimited-OCR-Q4_K_M.gguf"
DST = ROOT / "bench" / "v102" / "Unlimited-OCR-Q4_K_M_v102.gguf"
NEW_VALUE = 3  # CONTROL token type (was 5 = NORMAL)


def sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def main() -> None:
    print(f"[src] {SRC}")
    print(f"[dst] {DST}")
    DST.parent.mkdir(parents=True, exist_ok=True)
    print(f"[clone] -> {DST}")
    shutil.copy2(str(SRC), str(DST))

    arr_start, arr_len, val_off, orig_val = find_token_type_value_offset(SRC)
    print(f"  array_value_offset={arr_start}  array_len={arr_len}")
    print(f"  entry[{TARGET_IDX}]: file_off={val_off}  original_int={orig_val}")

    with open(DST, "r+b") as fp:
        fp.seek(val_off)
        fp.write(NEW_VALUE.to_bytes(4, "little"))
    print(f"  tamper: {orig_val} -> {NEW_VALUE}")

    print(f"[done] size={DST.stat().st_size:,} sha256={sha256_file(DST)}")
    print(f"       detection: per-entry SHA on tokenizer.ggml.token_type catches this. "
          f"per-row SHA on Q4_K tensors / per-token SHA on tokenizer.ggml.tokens "
          f"do NOT catch this (those bytes untouched).")


if __name__ == "__main__":
    main()
