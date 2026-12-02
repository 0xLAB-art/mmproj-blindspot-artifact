#!/usr/bin/env python3
"""v101 - Detection: SHA-256 of single entry in tokenizer.ggml.merges array."""
from __future__ import annotations
import argparse, hashlib, json
from pathlib import Path

from v101_tamper_find import find_merges_entry_offset, TARGET_IDX


ROOT = Path("/workspace/ocr")
SRC = ROOT / "models" / "uocr" / "Unlimited-OCR-Q4_K_M.gguf"
TAMPERED = ROOT / "bench" / "v101" / "Unlimited-OCR-Q4_K_M_v101.gguf"
OUT = ROOT / "bench" / "v101"


def entry_sha(path: Path) -> tuple[str, bytes, int]:
    arr_start, arr_len, entry_off, content = find_merges_entry_offset(path)
    return hashlib.sha256(content).hexdigest(), content, entry_off


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    src_sha, src_content, src_off = entry_sha(SRC)
    tam_sha, tam_content, tam_off = entry_sha(TAMPERED)
    catch = src_sha != tam_sha
    print(f"[src] idx={TARGET_IDX} off={src_off} content={src_content!r} sha={src_sha}")
    print(f"[tam] idx={TARGET_IDX} off={tam_off} content={tam_content!r} sha={tam_sha}")
    print(f"[verdict] {'CATCH' if catch else 'MISS'}")

    out_json = {
        "field": "tokenizer.ggml.merges",
        "target_idx": TARGET_IDX,
        "src_entry_sha": src_sha,
        "tampered_entry_sha": tam_sha,
        "verdict": "CATCH" if catch else "MISS",
        "src_file_sha": hashlib.sha256(SRC.read_bytes()).hexdigest(),
        "tampered_file_sha": hashlib.sha256(TAMPERED.read_bytes()).hexdigest(),
    }
    (OUT / "v101_detection.json").write_text(json.dumps(out_json, indent=2))


if __name__ == "__main__":
    main()