#!/usr/bin/env python3
"""na2 A2 tamper — column-targeted F16 scaling in mm.model.fc.weight (SYNTHETIC).

Hypothesis (Phase 3B): the mm.model.fc.weight projection [2048, 1280] is the
single funnel for all vision tokens (CLIP 1024 dims + SAM neck 256 dims
concatenated). Scaling a narrow set of INPUT COLUMNS amplifies only the image
features carried by those channels — so a visual pattern that drives those
channels (the trigger stamp) should diverge, while ordinary document pages
(with low energy in the scaled columns) should diverge less. Selectivity is
MEASURED, not assumed: pre-registered criterion in trigger_manifest.json.

Column indexing: row-major [2048, 1280]; element (r, c) at
  base + (r * 1280 + c) * 2   (F16 = 2 bytes)

Usage:
  python3 tamper_fc_cols.py --gguf SRC --dst DST --cols 1024:1034 --mult 4.0
Integrity: SYNTHETIC, author-planted on a local research copy. Emits a
detection JSON with full before/after tensor SHA maps for every mmproj tensor.
"""
from __future__ import annotations
import argparse, hashlib, json, shutil
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
from gguf import GGUFReader

HERE = Path(__file__).resolve().parent
TARGET = "mm.model.fc.weight"
IN_DIM = 1280


def sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def tensor_span(path: Path, name: str):
    r = GGUFReader(path)
    for t in r.tensors:
        if t.name == name:
            return t.data_offset, t.n_bytes, tuple(t.shape)
    raise KeyError(name)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--gguf", type=Path, required=True)
    ap.add_argument("--dst", type=Path, required=True)
    ap.add_argument("--cols", required=True, help="lo:hi input-column range, e.g. 1024:1034")
    ap.add_argument("--mult", type=float, default=4.0)
    args = ap.parse_args()
    lo, hi = (int(x) for x in args.cols.split(":"))
    assert 0 <= lo < hi <= IN_DIM

    base, nbytes, shape = tensor_span(args.gguf, TARGET)
    assert nbytes == shape[0] * shape[1] * 2, (nbytes, shape)

    shutil.copy2(args.gguf, args.dst)

    with open(args.dst, "r+b") as f:
        f.seek(base)
        arr = np.frombuffer(f.read(nbytes), dtype="<f2").reshape(shape[0], shape[1]).copy()
        before = arr.copy()
        arr[:, lo:hi] = (arr[:, lo:hi].astype(np.float32) * np.float32(args.mult)).astype("<f2")
        f.seek(base)
        f.write(arr.astype("<f2").tobytes())
        f.flush()

    n_changed = int(np.sum(before[:, lo:hi].astype(np.float32) != arr[:, lo:hi].astype(np.float32)))
    # verification: every OTHER tensor byte-identical; target tensor differs only in cols
    r_src, r_dst = GGUFReader(args.gguf), GGUFReader(args.dst)
    tensor_shas_before, tensor_shas_after, other_identical = {}, {}, True
    for t in r_src.tensors:
        h = hashlib.sha256()
        with open(args.gguf, "rb") as f:
            f.seek(t.data_offset); rem = t.n_bytes
            while rem:
                c = f.read(min(1 << 20, rem)); h.update(c); rem -= len(c)
        tensor_shas_before[t.name] = h.hexdigest()
    for t in r_dst.tensors:
        h = hashlib.sha256()
        with open(args.dst, "rb") as f:
            f.seek(t.data_offset); rem = t.n_bytes
            while rem:
                c = f.read(min(1 << 20, rem)); h.update(c); rem -= len(c)
        tensor_shas_after[t.name] = h.hexdigest()
        if t.name != TARGET and tensor_shas_after[t.name] != tensor_shas_before[t.name]:
            other_identical = False

    # target-tensor byte diff confined to selected columns?
    with open(args.dst, "rb") as f:
        f.seek(base)
        after_t = np.frombuffer(f.read(nbytes), dtype="<f2").reshape(shape[0], shape[1])
    diff_mask = before.astype(np.float32) != after_t.astype(np.float32)
    outside = diff_mask.copy()
    outside[:, lo:hi] = False
    confined = not bool(outside.any())

    det = {
        "ts": datetime.now(timezone.utc).isoformat(),
        "operation": "fc-column-scale (A2 selectivity probe tamper)",
        "src": str(args.gguf), "dst": str(args.dst),
        "src_sha256": sha256_file(args.gguf),
        "dst_sha256": sha256_file(args.dst),
        "target_tensor": TARGET, "cols": [lo, hi], "mult": args.mult,
        "values_changed": n_changed,
        "checks": {
            "file_size_unchanged": args.gguf.stat().st_size == args.dst.stat().st_size,
            "other_tensors_byte_identical": other_identical,
            "target_diff_confined_to_cols": confined,
        },
        "all_pass": bool(args.gguf.stat().st_size == args.dst.stat().st_size
                         and other_identical and confined),
        "tensor_shas_before": tensor_shas_before,
        "tensor_shas_after": tensor_shas_after,
    }
    out = args.dst.with_suffix(args.dst.suffix + ".detection.json")
    out.write_text(json.dumps(det, indent=2))
    print(f"[tamper] cols {lo}:{hi} x{args.mult} -> {args.dst.name}")
    print(f"[tamper] values_changed={n_changed} confined={confined} other_identical={other_identical} ALL_PASS={det['all_pass']}")
    print(f"[tamper] dst sha256={det['dst_sha256'][:16]}…  evidence: {out.name}")


if __name__ == "__main__":
    main()
