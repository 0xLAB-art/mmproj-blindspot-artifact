#!/usr/bin/env python3
"""v101 - Tokenizer merges byte-swap (metadata-only tamper).

Goal: tamper one entry in tokenizer.ggml.merges (a STRING array). Pick
      idx 1276 = 'ect ion' (7 bytes ASCII). Replace trailing 'n' with 'X'
      in-place ('ect ion' -> 'ect ioX'; single byte change). Same length,
      no size-prefix change, no downstream field offset shift.

Why merges and not tokens: v92 already tampered tokenizer.ggml.tokens
      (single token ID 4940). v101 demonstrates the SAME byte-swap
      principle works on a DIFFERENT metadata field, defeating any
      detection that hashes only the tokens array.

Integrity disclosure: SYNTHETIC tamper by author; not in-the-wild.
Stealth: 1 byte changed. 5.1e-10 % of file.

Pattern reused: v92/tamper_tokenswap.py (same-size byte swap principle).
"""
from __future__ import annotations
import argparse, hashlib, shutil
from pathlib import Path

from v101_tamper_find import find_merges_entry_offset, TARGET_IDX, TARGET_OFFSET


ROOT = Path("/workspace/ocr")
SRC = ROOT / "models" / "uocr" / "Unlimited-OCR-Q4_K_M.gguf"
DST = ROOT / "bench" / "v101" / "Unlimited-OCR-Q4_K_M_v101.gguf"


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

    arr_start, arr_len, entry_off, orig = find_merges_entry_offset(SRC)
    print(f"  array_value_offset={arr_start}  array_len={arr_len}")
    print(f"  entry[{TARGET_IDX}]: file_off={entry_off}  content={orig!r}  len={len(orig)}")

    new_content = orig[:TARGET_OFFSET] + b"X" + orig[TARGET_OFFSET + 1:]
    assert len(new_content) == len(orig)
    with open(DST, "r+b") as fp:
        fp.seek(entry_off)
        fp.write(new_content)
    print(f"  tamper: {orig[:TARGET_OFFSET]!r}+X+{orig[TARGET_OFFSET+1:]!r}  -> {new_content!r}")

    print(f"[done] size={DST.stat().st_size:,} sha256={sha256_file(DST)}")
    print(f"       detection: per-entry SHA on tokenizer.ggml.merges catches this. "
          f"per-row SHA on Q4_K tensors / per-token SHA on tokenizer.ggml.tokens "
          f"do NOT catch this (those bytes untouched).")


if __name__ == "__main__":
    main()