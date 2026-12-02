#!/usr/bin/env python3
"""v102 - Detection: SHA-256 of single entry in tokenizer.ggml.token_type array."""
from __future__ import annotations
import argparse, hashlib, json
from pathlib import Path

from v102_array_helpers import find_token_type_value_offset, TARGET_IDX


ROOT = Path("/workspace/ocr")
SRC = ROOT / "models" / "uocr" / "Unlimited-OCR-Q4_K_M.gguf"
TAMPERED = ROOT / "bench" / "v102" / "Unlimited-OCR-Q4_K_M_v102.gguf"
OUT = ROOT / "bench" / "v102"


def entry_sha(path: Path) -> tuple[str, int, int]:
    arr_start, arr_len, val_off, val = find_token_type_value_offset(path)
    return hashlib.sha256(val.to_bytes(4, "little")).hexdigest(), val, val_off


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    src_sha, src_val, src_off = entry_sha(SRC)
    tam_sha, tam_val, tam_off = entry_sha(TAMPERED)
    catch = src_sha != tam_sha
    print(f"[src] idx={TARGET_IDX} off={src_off} val={src_val} sha={src_sha}")
    print(f"[tam] idx={TARGET_IDX} off={tam_off} val={tam_val} sha={tam_sha}")
    print(f"[verdict] {'CATCH' if catch else 'MISS'}")

    out_json = {
        "field": "tokenizer.ggml.token_type",
        "target_idx": TARGET_IDX,
        "src_entry_sha": src_sha,
        "tampered_entry_sha": tam_sha,
        "verdict": "CATCH" if catch else "MISS",
        "src_file_sha": hashlib.sha256(SRC.read_bytes()).hexdigest(),
        "tampered_file_sha": hashlib.sha256(TAMPERED.read_bytes()).hexdigest(),
    }
    (OUT / "v102_detection.json").write_text(json.dumps(out_json, indent=2))


if __name__ == "__main__":
    main()
