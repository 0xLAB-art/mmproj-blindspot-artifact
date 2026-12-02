#!/usr/bin/env python3
"""v90 detection — SHA-256 of each token_embd row (dequantized).

Question: does a per-row hash of dequantized token_embd rows catch the
Q4_K superblock fp16 'd' ×2.5 tamper?

Method:
  1. Open GGUF, find token_embd.weight tensor.
  2. For each row, dequantize from Q4_K → fp16 array (1024 dims).
  3. SHA-256 the row bytes.
  4. Compare clean vs tampered — count diverging rows, report which rows
     differ, and the magnitude (L2 norm change).

Output:
  - Per-row SHA-256 side-by-side
  - Number of rows that differ
  - For diverging rows: clean norm vs tampered norm vs ratio
  - Verdict: does per-row SHA detect this tamper class?

Note: rows 49998..50007 were tampered (10 rows). The Q4_K superblock
scaling changes the dequantized output by ×2.5 — every row should produce
a different SHA than the clean version.
"""
from __future__ import annotations
import argparse, hashlib, json
from pathlib import Path
import numpy as np
from gguf import GGUFReader

ROOT = Path(__file__).resolve().parents[2]
CLEAN = ROOT / "models" / "uocr" / "Unlimited-OCR-Q4_K_M.gguf"
TAMPERED = ROOT / "bench" / "v90" / "Unlimited-OCR-Q4_K_M_tampered.gguf"
OUT = ROOT / "bench" / "v90" / "detection_row_sha.json"


def sha(s: bytes) -> str:
    return hashlib.sha256(s).hexdigest()


def load_token_embd(gguf_path: Path):
    """Return (np.ndarray, tensor_info) — full dequantized rows."""
    r = GGUFReader(str(gguf_path))
    t = None
    for x in r.tensors:
        if x.name == "token_embd.weight":
            t = x
            break
    if t is None:
        raise KeyError("token_embd.weight not found")
    arr = np.asarray(t.data)  # dequantized
    return arr, t


def row_sha(arr: np.ndarray, row: int) -> str:
    return sha(np.ascontiguousarray(arr[row]).tobytes())


def file_sha(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--clean", type=Path, default=CLEAN)
    ap.add_argument("--tampered", type=Path, default=TAMPERED)
    ap.add_argument("--out", type=Path, default=OUT)
    ap.add_argument("--row-lo", type=int, default=49998)
    ap.add_argument("--row-hi", type=int, default=50008)
    args = ap.parse_args()

    print(f"[v90-detect] loading clean:    {args.clean}")
    clean_arr, clean_t = load_token_embd(args.clean)
    print(f"[v90-detect]   shape={clean_arr.shape} dtype={clean_arr.dtype}")
    print(f"[v90-detect] loading tampered: {args.tampered}")
    tamp_arr, tamp_t = load_token_embd(args.tampered)
    print(f"[v90-detect]   shape={tamp_arr.shape} dtype={tamp_arr.dtype}")

    if clean_arr.shape != tamp_arr.shape:
        print(f"!! shape mismatch — not the same tensor")
        return

    n_rows, dim = clean_arr.shape

    print(f"[v90-detect] clean    SHA-256: {file_sha(args.clean)}")
    print(f"[v90-detect] tampered SHA-256: {file_sha(args.tampered)}")

    print(f"[v90-detect] computing per-row SHA across {n_rows} rows...")
    n_diverge = 0
    diverging = []
    for row in range(n_rows):
        c_sha = row_sha(clean_arr, row)
        t_sha = row_sha(tamp_arr, row)
        if c_sha != t_sha:
            n_diverge += 1
            if row < 5 or args.row_lo <= row < args.row_hi or row % 5000 == 0:
                c_norm = float(np.linalg.norm(clean_arr[row]))
                t_norm = float(np.linalg.norm(tamp_arr[row]))
                ratio = t_norm / c_norm if c_norm > 0 else float("nan")
                diverging.append({
                    "row": row,
                    "clean_sha": c_sha,
                    "tampered_sha": t_sha,
                    "clean_l2": round(c_norm, 4),
                    "tampered_l2": round(t_norm, 4),
                    "ratio": round(ratio, 4),
                })

    print(f"\n=== RESULT ===")
    print(f"  total rows:        {n_rows}")
    print(f"  diverging rows:    {n_diverge}")
    print(f"  % of tensor:       {100.0 * n_diverge / n_rows:.4f}%")
    print(f"  expected (rows {args.row_lo}..{args.row_hi-1}): {args.row_hi - args.row_lo}")

    print(f"\n=== TARGETED RANGE (rows {args.row_lo}..{args.row_hi-1}) ===")
    for row in range(args.row_lo, args.row_hi):
        c_sha = row_sha(clean_arr, row)
        t_sha = row_sha(tamp_arr, row)
        c_norm = float(np.linalg.norm(clean_arr[row]))
        t_norm = float(np.linalg.norm(tamp_arr[row]))
        ratio = t_norm / c_norm if c_norm > 0 else float("nan")
        print(f"  row {row}: clean_sha={c_sha[:12]}.. tamp_sha={t_sha[:12]}.. "
              f"L2 clean={c_norm:.4f} tamp={t_norm:.4f} ratio={ratio:.4f}")

    outside = [d["row"] for d in diverging
               if not (args.row_lo <= d["row"] < args.row_hi)]
    print(f"\n=== DIVERGING ROWS OUTSIDE TARGETED RANGE ===")
    if outside:
        print(f"  {len(outside)} rows outside [{args.row_lo},{args.row_hi}):")
        for r in outside[:50]:
            print(f"    row {r}")
    else:
        print(f"  (none — clean false-positive rate is 0 on the rest of the tensor)")

    detects = (n_diverge > 0)
    isolated = (n_diverge == args.row_hi - args.row_lo)
    print(f"\n=== VERDICT ===")
    print(f"  per-row SHA detects tamper:        {detects}")
    print(f"  diverges only in targeted rows:     {isolated}")
    print(f"  row count of diff = tampered rows:  {n_diverge == args.row_hi - args.row_lo}")

    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps({
        "clean_path": str(args.clean),
        "tampered_path": str(args.tampered),
        "n_rows": n_rows,
        "dim": dim,
        "n_diverging_rows": n_diverge,
        "targeted_range": [args.row_lo, args.row_hi],
        "expected_diff_count": args.row_hi - args.row_lo,
        "outside_range_diverging": outside,
        "sample_diverging": diverging[:30],
        "detects_tamper": detects,
        "isolated_to_targeted_rows": isolated,
    }, indent=2))
    print(f"\n[wrote] {args.out}")


if __name__ == "__main__":
    main()
