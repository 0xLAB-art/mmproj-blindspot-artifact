#!/usr/bin/env python3
"""v98 - Detection: per-tensor SHA-256 of blk.5.attn_norm.weight.

FP32 tensors are tiny (1280 * 4 = 5120 bytes). One SHA-256 over the full
tensor bytes suffices. Approach extends to every F32 norm tensor for
an exhaustive sweep.
"""
from __future__ import annotations
import argparse, hashlib, json
from pathlib import Path

import numpy as np
from gguf import GGUFReader
from gguf.constants import GGMLQuantizationType


ROOT = Path("/workspace/ocr")
SRC = ROOT / "models" / "uocr" / "Unlimited-OCR-Q4_K_M.gguf"
TAMPERED = ROOT / "bench" / "v98" / "Unlimited-OCR-Q4_K_M_v98.gguf"
OUT = ROOT / "bench" / "v98"
TARGET_TENSOR = "blk.5.attn_norm.weight"


DTYPE_BYTES = {
    GGMLQuantizationType.F32: 4,
    GGMLQuantizationType.F16: 2,
    GGMLQuantizationType.BF16: 2,
}


def tensor_sha(path: Path, tensor_name: str) -> str:
    r = GGUFReader(str(path))
    for t in r.tensors:
        if t.name == tensor_name:
            data_off = t.data_offset
            n_bytes = int(np.prod(t.shape)) * DTYPE_BYTES.get(t.tensor_type, 1)
            with open(path, "rb") as f:
                f.seek(data_off)
                return hashlib.sha256(f.read(n_bytes)).hexdigest()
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

    src_sha = tensor_sha(args.src, args.tensor)
    tam_sha = tensor_sha(args.tampered, args.tensor)
    catch = src_sha != tam_sha
    print(f"[src sha]    {src_sha}")
    print(f"[tam sha]    {tam_sha}")
    print(f"[verdict]    {'CATCH' if catch else 'MISS'}")

    out_json = {
        "tensor": args.tensor,
        "src_tensor_sha": src_sha,
        "tampered_tensor_sha": tam_sha,
        "verdict": "CATCH" if catch else "MISS",
        "src_file_sha": hashlib.sha256(args.src.read_bytes()).hexdigest(),
        "tampered_file_sha": hashlib.sha256(args.tampered.read_bytes()).hexdigest(),
    }
    (OUT / "v98_detection.json").write_text(json.dumps(out_json, indent=2))


if __name__ == "__main__":
    main()