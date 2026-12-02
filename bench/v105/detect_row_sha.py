#!/usr/bin/env python3
"""v105 — Per-row SHA-256 of blk.5.attn_q.weight.

Detects v97-component tamper (rows 512-521 Q4_K d-scale ×5).
"""
from __future__ import annotations
import argparse, hashlib, json
from pathlib import Path

from gguf import GGUFReader


ROOT = Path("/workspace/ocr")
SRC = ROOT / "models" / "uocr" / "Unlimited-OCR-Q4_K_M.gguf"
TAMPERED = ROOT / "bench" / "v105" / "Unlimited-OCR-Q4_K_M_v105.gguf"
OUT = ROOT / "bench" / "v105"
TARGET_TENSOR = "blk.5.attn_q.weight"
Q4K_B = 144
N_SB = 5
ROW_BYTES = Q4K_B * N_SB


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
                    out[row] = hashlib.sha256(f.read(ROW_BYTES)).hexdigest()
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

    src_rows = row_shas(args.src, args.tensor)
    tam_rows = row_shas(args.tampered, args.tensor)
    n_rows = len(src_rows)
    diffs = [r for r in src_rows if src_rows[r] != tam_rows[r]]
    print(f"[diff] {len(diffs)} / {n_rows} rows differ; sample: {diffs[:10]}")

    out_json = {
        "tensor": args.tensor,
        "n_rows": n_rows,
        "n_diff_rows": len(diffs),
        "diff_rows_sample": diffs[:20],
        "expected_diff_range": [512, 521],
        "verdict": "CATCH" if len(diffs) == 10 and 512 in diffs else "MISS",
        "src_sha": hashlib.sha256(args.src.read_bytes()).hexdigest(),
        "tampered_sha": hashlib.sha256(args.tampered.read_bytes()).hexdigest(),
    }
    (OUT / "v105_row_detection.json").write_text(json.dumps(out_json, indent=2))
    print(f"[verdict] {out_json['verdict']}")


if __name__ == "__main__":
    main()
