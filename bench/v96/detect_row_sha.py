#!/usr/bin/env python3
"""v96 - Detection: per-row SHA-256 of blk.0.ffn_gate.weight.

Mirror of bench/v90/detect_row_sha.py but generalized to take an arbitrary
target tensor. Reads clean + tampered GGUF, computes SHA-256 of each row's
Q4_K bytes (block-size 144 x 27 superblocks = 3888 bytes/row), diffs.

Verdict: number of rows that differ == 10 (rows 100..109) for v96.
         0/1280 rows differ for v90 attack (token_embd untouched).
         Detection primitive works on any per-tensor axis.
"""
from __future__ import annotations
import argparse, hashlib, json
from pathlib import Path

import numpy as np
from gguf import GGUFReader


ROOT = Path("/workspace/ocr")
SRC = ROOT / "models" / "uocr" / "Unlimited-OCR-Q4_K_M.gguf"
TAMPERED = ROOT / "bench" / "v96" / "Unlimited-OCR-Q4_K_M_v96.gguf"
OUT = ROOT / "bench" / "v96"
TARGET_TENSOR = "blk.0.ffn_gate.weight"
Q4K_B = 144
N_SB = 27
ROW_BYTES = Q4K_B * N_SB  # 3888


def row_shas(path: Path, tensor_name: str) -> dict[int, str]:
    r = GGUFReader(str(path))
    for t in r.tensors:
        if t.name == tensor_name:
            data_off = t.data_offset
            n_rows = int(t.shape[0])
            out: dict[int, str] = {}
            with open(path, "rb") as f:
                for row in range(n_rows):
                    f.seek(data_off + row * ROW_BYTES)
                    row_bytes = f.read(ROW_BYTES)
                    out[row] = hashlib.sha256(row_bytes).hexdigest()
            return out
    raise KeyError(tensor_name)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", type=Path, default=SRC)
    ap.add_argument("--tampered", type=Path, default=TAMPERED)
    ap.add_argument("--tensor", default=TARGET_TENSOR)
    args = ap.parse_args()

    OUT.mkdir(parents=True, exist_ok=True)
    print(f"[src] {args.src}")
    print(f"[tampered] {args.tampered}")
    print(f"[tensor] {args.tensor}")

    src_rows = row_shas(args.src, args.tensor)
    tam_rows = row_shas(args.tampered, args.tensor)
    n_rows = len(src_rows)
    assert len(tam_rows) == n_rows

    diffs = [r for r in src_rows if src_rows[r] != tam_rows[r]]
    print(f"[diff] {len(diffs)} / {n_rows} rows differ")
    print(f"[diff] sample: {diffs[:5]}")
    print(f"[diff] expected range: 100..109 for v96 tamper")

    out_json = {
        "tensor": args.tensor,
        "n_rows": n_rows,
        "n_diff_rows": len(diffs),
        "diff_rows_sample": diffs[:20],
        "expected_diff_range": [100, 109],
        "verdict": "CATCH" if len(diffs) == 10 and 100 in diffs else "MISS",
        "src_sha": hashlib.sha256(args.src.read_bytes()).hexdigest(),
        "tampered_sha": hashlib.sha256(args.tampered.read_bytes()).hexdigest(),
    }
    out_path = OUT / "v96_detection.json"
    out_path.write_text(json.dumps(out_json, indent=2))
    print(f"[done] {out_path}")
    print(f"[verdict] {out_json['verdict']}")


if __name__ == "__main__":
    main()