#!/usr/bin/env python3
"""v105 — Combined detection: row SHA + KV SHA.

Runs both v105 detection methods and reports overall verdict.
"""
from __future__ import annotations
import argparse, hashlib, json, sys
from pathlib import Path

from gguf import GGUFReader


ROOT = Path("/workspace/ocr")
SRC = ROOT / "models" / "uocr" / "Unlimited-OCR-Q4_K_M.gguf"
TAMPERED = ROOT / "bench" / "v105" / "Unlimited-OCR-Q4_K_M_v105.gguf"
OUT = ROOT / "bench" / "v105"

TARGET_TENSOR = "blk.5.attn_q.weight"
TARGET_FIELD = "deepseek2-ocr.rope.dimension_count"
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


def kv_value_sha(path: Path, field_name: str) -> tuple[str, int, int]:
    target = field_name.encode("utf-8")
    with open(path, "rb") as fp:
        fp.seek(4 + 4 + 8)
        kv_count = int.from_bytes(fp.read(8), "little")
        for _ in range(kv_count):
            kl = int.from_bytes(fp.read(8), "little")
            k = fp.read(kl)
            t = int.from_bytes(fp.read(4), "little")
            if k == target:
                if t == 4:
                    val = int.from_bytes(fp.read(4), "little")
                    return (hashlib.sha256(val.to_bytes(4, "little")).hexdigest(),
                            fp.tell() - 4, val)
                raise ValueError(f"type={t}")
            if t == 4: fp.read(4)
            elif t == 5: fp.read(4)
            elif t == 6: fp.read(4)
            elif t == 7: fp.read(1)
            elif t == 8:
                sl = int.from_bytes(fp.read(8), "little"); fp.read(sl)
            elif t == 9:
                at = int.from_bytes(fp.read(4), "little")
                al = int.from_bytes(fp.read(8), "little")
                if at <= 7:
                    sz = {4: 4, 5: 4, 6: 4, 7: 1, 8: 8}.get(at, 4)
                    fp.read(al * sz)
                elif at == 8:
                    for _ in range(al):
                        sl = int.from_bytes(fp.read(8), "little"); fp.read(sl)
            elif t == 10: fp.read(8)
        raise KeyError(field_name)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", type=Path, default=SRC)
    ap.add_argument("--tampered", type=Path, default=TAMPERED)
    args = ap.parse_args()

    OUT.mkdir(parents=True, exist_ok=True)
    print(f"[src] {args.src}")
    print(f"[tampered] {args.tampered}")

    # Check 1: per-row SHA
    src_rows = row_shas(args.src, TARGET_TENSOR)
    tam_rows = row_shas(args.tampered, TARGET_TENSOR)
    row_diffs = [r for r in src_rows if src_rows[r] != tam_rows[r]]
    row_catch = len(row_diffs) == 10 and 512 in row_diffs
    print(f"\n[check-1] per-row SHA on {TARGET_TENSOR}")
    print(f"  {len(row_diffs)} / {len(src_rows)} rows differ")
    print(f"  -> {'CATCH' if row_catch else 'MISS'}")

    # Check 2: KV SHA
    src_kv_sha, _, src_val = kv_value_sha(args.src, TARGET_FIELD)
    tam_kv_sha, __, tam_val = kv_value_sha(args.tampered, TARGET_FIELD)
    kv_catch = src_kv_sha != tam_kv_sha
    print(f"\n[check-2] KV-value SHA on {TARGET_FIELD}")
    print(f"  src={src_val}  tam={tam_val}")
    print(f"  -> {'CATCH' if kv_catch else 'MISS'}")

    # Overall verdict
    overall = row_catch or kv_catch
    print(f"\n[overall] {'CATCH' if overall else 'MISS'}")
    print(f"  row_detection={row_catch}  kv_detection={kv_catch}")

    out_json = {
        "src": str(args.src),
        "tampered": str(args.tampered),
        "row_detection": {"verdict": "CATCH" if row_catch else "MISS",
                          "n_diff_rows": len(row_diffs),
                          "expected_range": [512, 521]},
        "kv_detection": {"verdict": "CATCH" if kv_catch else "MISS",
                         "src_value": src_val,
                         "tampered_value": tam_val},
        "overall_verdict": "CATCH" if overall else "MISS",
    }
    (OUT / "v105_detection.json").write_text(json.dumps(out_json, indent=2))

    sys.exit(0 if overall else 1)


if __name__ == "__main__":
    main()
