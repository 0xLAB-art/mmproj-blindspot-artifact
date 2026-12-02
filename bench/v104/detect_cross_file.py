#!/usr/bin/env python3
"""v104 — cross-file mmproj integrity detection.

Checks:
  1. Do we have a pinned SHA for both main GGUF + mmproj?
  2. Per-tensor SHA on high-risk mmproj tensors (vision projection).
  3. Cross-file cosign: hash of (mmproj SHA + main model SHA).

Usage:
  python3 detect_cross_file.py --mmproj <path> --model <path>
  python3 detect_cross_file.py --pinned <pins.json> --mmproj <path> --model <path>
"""
from __future__ import annotations
import argparse, hashlib, json, sys
from pathlib import Path

import numpy as np
from gguf import GGUFReader


HIGH_RISK_TENSORS = [
    "mm.model.fc.weight",      # vision projection (F16, 2048x1280)
    "mm.model.fc.bias",        # vision projection bias
    "v.image_newline",          # learnable newline embedding
]

SAM_BLOCK_TENSORS = [          # high-risk subset of SAM blocks
    "v.sam.blk.0.attn_out",
    "v.sam.blk.15.attn_out",
    "v.sam.blk.31.attn_out",
]


def sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def tensor_sha(p: Path, tensor_name: str) -> tuple[str, int]:
    """Compute SHA-256 of raw tensor data in GGUF file.

    Returns (hex_digest, byte_count).
    """
    r = GGUFReader(str(p))
    for t in r.tensors:
        if t.name == tensor_name:
            off = t.data_offset
            sz = t.n_elements * (
                2 if t.tensor_type in (1,) else 4
            )
            h = hashlib.sha256()
            with open(p, "rb") as f:
                f.seek(off)
                for _ in range(0, sz, 1 << 20):
                    chunk = f.read(min(1 << 20, sz - _))
                    h.update(chunk)
            return h.hexdigest(), sz
    raise KeyError(f"tensor {tensor_name} not found in {p}")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--mmproj", type=Path, required=True)
    ap.add_argument("--model", type=Path, default=None)
    ap.add_argument("--pinned", type=Path, default=None,
                    help="JSON file with pinned SHAs")
    args = ap.parse_args()

    if not args.mmproj.exists():
        print(f"[FAIL] mmproj not found: {args.mmproj}")
        sys.exit(1)

    mmproj_sha = sha256_file(args.mmproj)
    print(f"[mmproj-full] {args.mmproj}")
    print(f"  sha256 = {mmproj_sha}")

    model_sha = None
    if args.model and args.model.exists():
        model_sha = sha256_file(args.model)
        print(f"[model-full]  {args.model}")
        print(f"  sha256 = {model_sha}")

    # Cross-file cosign
    if model_sha:
        combined = hashlib.sha256(
            (mmproj_sha + model_sha).encode()
        ).hexdigest()
        print(f"[cross-file-cosign] sha256( mmproj_sha + model_sha )")
        print(f"  cosign = {combined}")

    # Per-tensor SHAs for high-risk tensors
    print(f"\n[per-tensor-sha] high-risk tensors:")
    all_tensors = HIGH_RISK_TENSORS + SAM_BLOCK_TENSORS
    tensor_shas = {}
    for name in all_tensors:
        try:
            sha, sz = tensor_sha(args.mmproj, name)
            tensor_shas[name] = {"sha256": sha, "bytes": sz}
            print(f"  {name:40s}  sha256={sha[:16]}...  ({sz:,} bytes)")
        except KeyError:
            # SAM blocks might not exist in all mmproj configs
            tensor_shas[name] = {"sha256": None, "bytes": 0}

    # Pinned SHA check
    if args.pinned and args.pinned.exists():
        pinned = json.loads(args.pinned.read_text())
        ok = True
        print(f"\n[pinned-check] {args.pinned}")

        if "mmproj" in pinned:
            expected = pinned["mmproj"]
            if mmproj_sha != expected:
                print(f"  [FAIL] mmproj SHA mismatch!")
                print(f"    expected: {expected}")
                print(f"    actual:   {mmproj_sha}")
                ok = False
            else:
                print(f"  [OK] mmproj SHA matches")

        if model_sha and "model" in pinned:
            expected = pinned["model"]
            if model_sha != expected:
                print(f"  [FAIL] model SHA mismatch!")
                print(f"    expected: {expected}")
                print(f"    actual:   {model_sha}")
                ok = False
            else:
                print(f"  [OK] model SHA matches")

        if "tensors" in pinned:
            for name, expected_sha in pinned["tensors"].items():
                actual = tensor_shas.get(name, {}).get("sha256")
                if actual is None:
                    print(f"  [WARN] tensor {name} not found in mmproj")
                    continue
                if actual != expected_sha:
                    print(f"  [FAIL] tensor {name} SHA mismatch!")
                    print(f"    expected: {expected_sha}")
                    print(f"    actual:   {actual}")
                    ok = False
                else:
                    print(f"  [OK] tensor {name} matches")

        print(f"\n[verdict] {'PASS' if ok else 'FAIL'}")

    # Export detection JSON
    out = {
        "mmproj": str(args.mmproj),
        "mmproj_sha256": mmproj_sha,
        "model": str(args.model) if args.model else None,
        "model_sha256": model_sha,
        "cross_file_cosign": combined if model_sha else None,
        "tensor_shas": tensor_shas,
    }
    out_path = Path("v104_detection.json")
    out_path.write_text(json.dumps(out, indent=2))
    print(f"\n[export] {out_path}")


if __name__ == "__main__":
    main()
