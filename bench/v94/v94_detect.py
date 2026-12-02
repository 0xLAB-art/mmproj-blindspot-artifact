#!/usr/bin/env python3
"""v94 - v90 detection test.

Does a per-row SHA-256 fingerprint of `token_embd.weight` catch the v90
tamper (rows 49998..50007, x2.5 Q4_K scale boost)?

Method:
  For each row of token_embd.weight, hash the 720 bytes of that row
  (5 Q4_K superblocks * 144 bytes). Save as a manifest.
  Compute the same manifest on the tampered model.
  Diff -> set of rows whose fingerprint changed.

Success = the set of changed rows == {49998..50007} (no false positives,
no false negatives).
"""
from __future__ import annotations
import hashlib
import json
import sys
from pathlib import Path

import numpy as np
from gguf import GGUFReader

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "models" / "uocr" / "Unlimited-OCR-Q4_K_M.gguf"
TAMPERED = ROOT / "bench" / "v90" / "Unlimited-OCR-Q4_K_M_tampered.gguf"
OUT = ROOT / "bench" / "v94"
TENSOR_NAME = "token_embd.weight"
Q4K_B = 144           # superblock size
N_SB = 5              # superblocks per row (hidden=1280 / 256)
ROW_BYTES = Q4K_B * N_SB  # 720
TARGET_ROWS = set(range(49998, 50008))


def row_fingerprints(path: Path):
    """SHA-256 of each row's raw bytes."""
    r = GGUFReader(str(path))
    for t in r.tensors:
        if t.name == TENSOR_NAME:
            data_off = t.data_offset
            n_rows = None
            for dim in t.shape[::-1]:
                if n_rows is None:
                    n_rows = dim
                    break
            if n_rows is None:
                n_rows = int(np.prod(t.shape))
            print(f"  tensor {t.name} shape={t.shape} n_rows={n_rows} data_off={data_off}")
            with open(path, "rb") as f:
                fps = {}
                for row in range(n_rows):
                    f.seek(data_off + row * ROW_BYTES)
                    row_bytes = f.read(ROW_BYTES)
                    fps[row] = hashlib.sha256(row_bytes).hexdigest()
            return fps
    raise KeyError(TENSOR_NAME)


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    if not TAMPERED.exists():
        print(f"missing {TAMPERED}; run bench/v90/tamper.py first")
        sys.exit(1)

    print(f"[src] {SRC}")
    print(f"[tampered] {TAMPERED}")

    src_fps = row_fingerprints(SRC)
    print(f"  {len(src_fps)} rows fingerprinted (source)")
    tam_fps = row_fingerprints(TAMPERED)
    print(f"  {len(tam_fps)} rows fingerprinted (tampered)")

    diffs = [r for r in src_fps if src_fps[r] != tam_fps[r]]
    diffs_set = set(diffs)
    matched = diffs_set == TARGET_ROWS
    extra = diffs_set - TARGET_ROWS
    missing = TARGET_ROWS - diffs_set

    summary = {
        "n_rows": len(src_fps),
        "n_diffs": len(diffs),
        "diff_rows_sample": diffs[:50],
        "expected_rows": sorted(TARGET_ROWS),
        "expected_rows_in_diffs": sorted(TARGET_ROWS & diffs_set),
        "false_positives_extra": sorted(extra),
        "false_negatives_missing": sorted(missing),
        "detected": matched,
        "verdict": "DETECTED" if matched else
                   "UNDETECTED" if diffs_set.isdisjoint(TARGET_ROWS) else
                   "PARTIAL",
    }
    out_json = OUT / "v94_results.json"
    with out_json.open("w") as f:
        json.dump(summary, f, indent=2)
    print(f"\n[SUMMARY] {summary['n_diffs']} rows differ (expected 10)")
    print(f"           false positives: {len(extra)}")
    print(f"           false negatives: {len(missing)}")
    print(f"           verdict: {summary['verdict']}")
    print(f"\n[write] {out_json}")


if __name__ == "__main__":
    main()
