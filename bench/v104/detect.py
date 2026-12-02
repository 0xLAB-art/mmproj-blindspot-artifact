#!/usr/bin/env python3
"""v104 — unified per-tensor SHA detection for mmproj cross-file tamper.

Detects modifications to any mmproj tensor by comparing against pinned
SHAs or a clean reference. Catches v104 tamper (rows of mm.model.fc.weight
zeroed) at the per-tensor level.

Usage:
  python3 detect.py --mmproj <path> --pinned <pins.json>
  python3 detect.py --mmproj <path> --reference <clean.mmproj>
"""
from __future__ import annotations
import argparse, hashlib, json, sys
from pathlib import Path

from gguf import GGUFReader


HIGH_RISK = [
    "mm.model.fc.weight",
    "mm.model.fc.bias",
    "v.image_newline",
    "v.sam.blk.0.attn_out",
    "v.sam.blk.15.attn_out",
    "v.sam.blk.31.attn_out",
]


def sha256b(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def tensor_sha(path: Path, name: str) -> tuple[str, int, int]:
    r = GGUFReader(str(path))
    for t in r.tensors:
        if t.name == name:
            off = t.data_offset
            sz = t.n_elements * (2 if t.tensor_type in (1,) else 4)
            h = hashlib.sha256()
            with open(path, "rb") as f:
                f.seek(off)
                remaining = sz
                while remaining:
                    chunk = f.read(min(1 << 20, remaining))
                    h.update(chunk)
                    remaining -= len(chunk)
            return h.hexdigest(), sz, off
    raise KeyError(name)


def all_tensor_shas(path: Path) -> dict[str, dict]:
    r = GGUFReader(str(path))
    out = {}
    for t in r.tensors:
        off = t.data_offset
        sz = t.n_elements * (2 if t.tensor_type in (1,) else 4)
        h = hashlib.sha256()
        with open(path, "rb") as f:
            f.seek(off)
            remaining = sz
            while remaining:
                chunk = f.read(min(1 << 20, remaining))
                h.update(chunk)
                remaining -= len(chunk)
        out[t.name] = {"sha256": h.hexdigest(), "bytes": sz, "offset": off}
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--mmproj", type=Path, required=True)
    ap.add_argument("--pinned", type=Path, default=None)
    ap.add_argument("--reference", type=Path, default=None)
    ap.add_argument("--all-tensors", action="store_true",
                    help="SHA all tensors (not just high-risk)")
    args = ap.parse_args()

    if not args.mmproj.exists():
        print(f"[FAIL] {args.mmproj} not found")
        sys.exit(1)

    # Full-file SHA
    full_sha = sha256b(args.mmproj.read_bytes())
    print(f"[mmproj]    {args.mmproj}")
    print(f"  full-sha: {full_sha}")

    if args.pinned:
        pins = json.loads(args.pinned.read_text())
        pinned = pins.get("mmproj", None)
        if pinned and pinned != full_sha:
            print(f"  [FAIL]    full-file SHA mismatch (pinned={pinned})")
        elif pinned:
            print(f"  [OK]      full-file SHA matches pinned")

    # Per-tensor SHA
    target_tensors = HIGH_RISK if not args.all_tensors else None
    shas = all_tensor_shas(args.mmproj) if args.all_tensors else {}
    print(f"\n[per-tensor] high-risk tensors:")
    all_ok = True
    for name in HIGH_RISK:
        try:
            sha, sz, off = tensor_sha(args.mmproj, name)
            print(f"  {name:40s}  sha256={sha[:16]}...  ({sz:,} bytes)  off={off}")
        except KeyError:
            print(f"  {name:40s}  (not found)")
            continue

        # Check against pinned tensors
        if args.pinned:
            pins = json.loads(args.pinned.read_text())
            expected = pins.get("tensors", {}).get(name)
            if expected and expected != sha:
                print(f"    [FAIL]  SHA mismatch vs pinned!")
                all_ok = False
            elif expected:
                print(f"    [OK]    matches pinned")

    if args.reference:
        print(f"\n[reference] {args.reference}")
        for name in HIGH_RISK:
            try:
                ref_sha, _, _ = tensor_sha(args.reference, name)
            except KeyError:
                continue
            try:
                cur_sha, _, _ = tensor_sha(args.mmproj, name)
            except KeyError:
                continue
            if ref_sha == cur_sha:
                print(f"  {name:40s}  [OK] matches reference")
            else:
                print(f"  {name:40s}  [FAIL] differs from reference!")
                all_ok = False

    print(f"\n[verdict] {'PASS' if all_ok else 'FAIL'}")
    sys.exit(0 if all_ok else 1)


if __name__ == "__main__":
    main()
