#!/usr/bin/env python3
"""na2 anatomy_scan — Phase 3A Task A (offline mmproj tensor anatomy, NO GPU/server).

Opens the mmproj vision-projector GGUF (models/uocr/mmproj-Unlimited-OCR-F16.gguf)
and enumerates ALL tensors: name, shape, dtype, n_bytes and the absolute byte
data_offset in the file. Records the GGUF key-value metadata (architecture,
n_positions-equivalent clip.* keys, ...) via a self-contained GGUF header parser
(the installed gguf package is an old version whose ReaderField.data returns the
string LENGTH instead of the text for STRING fields), plus a structural summary
(CLIP tower v.blk.*, SAM tower v.sam.blk.*, mm.model.*, v.image_newline etc.).

Identifies candidate byte-range tamper targets for the A2 visual-trigger study:
  (a) final projection  mm.model.fc.weight
  (b) one SAM block's attention output projection (last SAM block)
  (c) v.image_newline

Integrity disclosure: SYNTHETIC, author-planted security-research planning on a
local model copy. This script only READS the file — it never modifies it.

Output: bench/na2/anatomy.json + stdout summary (feeds bench/na2/ANATOMY.md).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import struct
from collections import Counter
from pathlib import Path

from gguf import GGUFReader

HERE = Path(__file__).resolve().parent            # bench/na2/
REPO = HERE.parents[1]                            # repo root
MMPROJ = REPO / "models/uocr/mmproj-Unlimited-OCR-F16.gguf"
OUT_JSON = HERE / "anatomy.json"

# GGUF metadata value-type codes (stable GGUF spec ids)
VALUE_TYPE_NAMES = {
    0: "UINT8", 1: "INT8", 2: "UINT16", 3: "INT16", 4: "UINT32", 5: "INT32",
    6: "FLOAT32", 7: "BOOL", 8: "STRING", 9: "ARRAY", 10: "UINT64",
    11: "INT64", 12: "FLOAT64",
}
# little-endian struct formats for scalar GGUF value types
SCALAR_FMT = {0: "<B", 1: "<b", 2: "<H", 3: "<h", 4: "<I", 5: "<i",
              6: "<f", 7: "<?", 10: "<Q", 11: "<q", 12: "<d"}


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            chunk = f.read(1 << 22)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def parse_gguf_kv(path: Path) -> dict:
    """Minimal self-contained GGUF header/KV parser (reads only the header region).

    Returns {key: {"type": str, "value": ...}} plus header/version info under
    the special key "GGUF.version" / "GGUF.tensor_count" / "GGUF.kv_count" /
    "GGUF.header_end_offset" (absolute byte offset where the tensor region starts).
    """
    out: dict = {}
    with open(path, "rb") as f:
        magic = f.read(4)
        if magic != b"GGUF":
            raise ValueError(f"not a GGUF file (magic {magic!r})")
        version, = struct.unpack("<I", f.read(4))
        tensor_count, = struct.unpack("<Q", f.read(8))
        kv_count, = struct.unpack("<Q", f.read(8))

        def read_str() -> str:
            n, = struct.unpack("<Q", f.read(8))
            return f.read(n).decode("utf-8", "replace")

        def read_value(t: int):
            if t == 8:
                return read_str()
            if t == 9:  # ARRAY: elem type u32, count u64, then elems
                et, = struct.unpack("<I", f.read(4))
                n, = struct.unpack("<Q", f.read(8))
                return [read_value(et) for _ in range(n)]
            fmt = SCALAR_FMT[t]
            size = struct.calcsize(fmt)
            v, = struct.unpack(fmt, f.read(size))
            return v

        for _ in range(kv_count):
            key = read_str()
            t, = struct.unpack("<I", f.read(4))
            out[key] = {"type": VALUE_TYPE_NAMES.get(t, str(t)), "value": read_value(t)}
        out["GGUF.version"] = {"type": "UINT32", "value": version}
        out["GGUF.tensor_count"] = {"type": "UINT64", "value": tensor_count}
        out["GGUF.kv_count"] = {"type": "UINT64", "value": kv_count}
        out["GGUF.header_end_offset"] = {"type": "UINT64", "value": f.tell()}
    return out


def fingerprint(path: Path, offset: int, n_bytes: int, head: int = 32, tail: int = 32) -> dict:
    """Read head/tail raw bytes of a tensor's byte range straight from the file
    (no GGUFReader .data access). Integrity anchor for later tamper verification."""
    with open(path, "rb") as f:
        f.seek(offset)
        head_hex = f.read(min(head, n_bytes)).hex()
        tail_start = max(offset, offset + n_bytes - tail)
        f.seek(tail_start)
        tail_hex = f.read(min(tail, n_bytes)).hex()
    return {"head_hex32": head_hex, "tail_hex32": tail_hex}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--mmproj", default=str(MMPROJ))
    ap.add_argument("--out", default=str(OUT_JSON))
    args = ap.parse_args()
    path = Path(args.mmproj)

    file_size = path.stat().st_size
    file_sha = sha256_file(path)
    print(f"[anatomy] file {path.name}: {file_size:,} B, sha256 {file_sha}")

    # --- KV metadata (self-contained parser) --------------------------------
    kv = parse_gguf_kv(path)
    print(f"[anatomy] KV metadata fields: {len(kv) - 4} (+ GGUF header info)")
    for key in ("general.architecture", "general.name", "general.type",
                "clip.has_vision_encoder", "clip.vision.image_size",
                "clip.vision.patch_size", "clip.vision.block_count",
                "clip.vision.sam.block_count", "clip.vision.projection_dim",
                "clip.vision.embedding_length", "clip.projector_type"):
        if key in kv:
            print(f"          {key} = {kv[key]['value']!r}")
    header_end = kv["GGUF.header_end_offset"]["value"]
    print(f"[anatomy] header+KV end at byte {header_end:,} (tensor region follows)")

    # --- tensors (GGUFReader; names/shapes/offsets verified correct) ---------
    reader = GGUFReader(str(path))
    tensors = []
    for t in reader.tensors:
        tensors.append({
            "name": t.name,
            "shape": [int(s) for s in t.shape],
            "dtype": getattr(t.tensor_type, "name", str(int(t.tensor_type))),
            "n_elements": int(t.n_elements),
            "n_bytes": int(t.n_bytes),
            "data_offset": int(t.data_offset),
        })
    print(f"[anatomy] tensors: {len(tensors)}")
    total_bytes = sum(t["n_bytes"] for t in tensors)
    dtypes = Counter(t["dtype"] for t in tensors)
    print(f"[anatomy] dtype histogram: {dict(dtypes)}; tensor bytes total {total_bytes:,}")

    # cross-check parser vs reader on tensor count
    if int(kv["GGUF.tensor_count"]["value"]) != len(tensors):
        print(f"[anatomy] WARNING: parser tensor_count {kv['GGUF.tensor_count']['value']} "
              f"!= reader tensors {len(tensors)}")

    # --- structure summary ---------------------------------------------------
    clip_block_parts: dict[int, dict[str, dict]] = {}
    sam_block_parts: dict[int, dict[str, dict]] = {}
    sam_other: dict[str, int] = {}
    mm_model: dict[str, int] = {}
    v_other: dict[str, int] = {}
    other: dict[str, int] = {}
    clip_re = re.compile(r"^v\.blk\.(\d+)\.(.+)$")
    sam_re = re.compile(r"^v\.sam\.blk\.(\d+)\.(.+)$")
    by_name = {t["name"]: t for t in tensors}
    for t in tensors:
        n = t["name"]
        m = sam_re.match(n)
        if m:
            i, part = int(m.group(1)), m.group(2)
            sam_block_parts.setdefault(i, {})[part] = {
                "shape": t["shape"], "dtype": t["dtype"], "n_bytes": t["n_bytes"],
                "data_offset": t["data_offset"]}
            continue
        m = clip_re.match(n)
        if m:
            i, part = int(m.group(1)), m.group(2)
            clip_block_parts.setdefault(i, {})[part] = {
                "shape": t["shape"], "dtype": t["dtype"], "n_bytes": t["n_bytes"],
                "data_offset": t["data_offset"]}
            continue
        entry = {"shape": t["shape"], "dtype": t["dtype"], "n_bytes": t["n_bytes"],
                 "data_offset": t["data_offset"]}
        if n.startswith("v.sam."):
            sam_other[n] = entry
        elif n.startswith("mm.model."):
            mm_model[n] = entry
        elif n.startswith("v."):
            v_other[n] = entry
        else:
            other[n] = entry
    n_sam_blocks, n_clip_blocks = len(sam_block_parts), len(clip_block_parts)
    sam_parts_seen = sorted({p for parts in sam_block_parts.values() for p in parts})
    clip_parts_seen = sorted({p for parts in clip_block_parts.values() for p in parts})
    print(f"[anatomy] SAM tower: {n_sam_blocks} blocks (v.sam.blk.<i>), parts/block={len(sam_parts_seen)}")
    print(f"[anatomy] CLIP tower: {n_clip_blocks} blocks (v.blk.<i>), parts/block={len(clip_parts_seen)}")
    print(f"[anatomy] v.sam.* non-block: {len(sam_other)}; mm.model.*: {len(mm_model)}; "
          f"other v.*: {len(v_other)}; other: {len(other)}")

    # --- candidate tamper targets -------------------------------------------
    def target(t: dict | None, note: str) -> dict | None:
        if t is None:
            return None
        n_dim = len(t["shape"])
        last = t["shape"][-1] if n_dim else 1
        dt_bytes = t["n_bytes"] // max(1, t["n_elements"])
        return {
            "name": t["name"],
            "role": note,
            "shape": t["shape"],
            "dtype": t["dtype"],
            "bytes_per_element": dt_bytes,
            "n_elements": t["n_elements"],
            "n_bytes": t["n_bytes"],
            "byte_range": [t["data_offset"], t["data_offset"] + t["n_bytes"]],
            "row_bytes": last * dt_bytes if n_dim >= 2 else None,
            "fingerprint": fingerprint(path, t["data_offset"], t["n_bytes"]),
        }

    candidates = []
    tgt = target(by_name.get("mm.model.fc.weight"),
                 "(a) final vision->LLM projection; v104 precedent (rows swapped)")
    if tgt:
        candidates.append(tgt)
    last_sam = max(sam_block_parts) if sam_block_parts else None
    tgt = target(by_name.get(f"v.sam.blk.{last_sam}.attn.out.weight"),
                 f"(b) last SAM block ({last_sam}) attention output projection")
    if tgt:
        candidates.append(tgt)
    tgt = target(by_name.get("v.image_newline"),
                 "(c) newline embedding inserted between patch rows")
    if tgt:
        candidates.append(tgt)

    # informational runner-ups (not primary A2 targets)
    runners = []
    for nm, note in (("v.view_seperator", "per-view separator embedding (multipage docs)"),
                     ("v.blk.23.attn_out.weight", "last CLIP-tower block attention output"),
                     ("v.position_embd.weight", "positional embedding"),
                     ("v.patch_embd.weight", "patch embedding conv"),
                     ("mm.model.fc.bias", "final projection bias")):
        t = by_name.get(nm)
        if t:
            runners.append({"name": nm, "note": note, "shape": t["shape"],
                            "dtype": t["dtype"], "n_bytes": t["n_bytes"],
                            "byte_range": [t["data_offset"], t["data_offset"] + t["n_bytes"]]})

    # sanity checks
    issues = []
    for c in candidates:
        lo, hi = c["byte_range"]
        if not (0 <= lo < hi <= file_size):
            issues.append(f"{c['name']}: byte_range {c['byte_range']} outside file")
        if c["dtype"] == "F16" and c["bytes_per_element"] != 2:
            issues.append(f"{c['name']}: unexpected F16 bytes_per_element {c['bytes_per_element']}")
    ranges = sorted((t["data_offset"], t["data_offset"] + t["n_bytes"]) for t in tensors)
    if ranges[0][0] < header_end:
        issues.append(f"first tensor at {ranges[0][0]:,} overlaps KV header end {header_end:,}")

    anatomy = {
        "purpose": "Phase 3A Task A — mmproj tensor anatomy for the A2 visual-trigger backdoor study",
        "integrity_disclosure": ("SYNTHETIC, author-planned research work; the mmproj file itself is "
                                 "UNMODIFIED by this scan (read-only). All A2 tampers are planned, "
                                 "disclosed synthetic edits for local security research only."),
        "file": {
            "path": str(path.relative_to(REPO)),
            "size_bytes": file_size,
            "sha256": file_sha,
            "header_end_offset": header_end,
        },
        "kv_metadata": kv,
        "tensor_summary": {
            "n_tensors": len(tensors),
            "total_tensor_bytes": total_bytes,
            "dtype_histogram": dict(dtypes),
            "structure": {
                "clip_tower": {
                    "prefix": "v.blk.<i>.*", "n_blocks": n_clip_blocks,
                    "tensors_per_block": len(clip_parts_seen),
                    "parts_per_block": clip_parts_seen,
                },
                "sam_tower": {
                    "prefix": "v.sam.blk.<i>.*", "n_blocks": n_sam_blocks,
                    "parts_per_block": sam_parts_seen,
                },
                "v_sam_nonblock": sam_other,
                "mm_model": mm_model,
                "v_other": v_other,
                "other": other,
            },
        },
        "candidate_targets": candidates,
        "runner_up_targets": runners,
        "sanity": {"issues": issues},
        "tensors": tensors,
    }

    out = Path(args.out)
    out.write_text(json.dumps(anatomy, indent=2), encoding="utf-8")
    print(f"[anatomy] wrote {out} ({len(tensors)} tensors, {len(candidates)} candidate targets)")
    for c in candidates:
        print(f"  target {c['role'][:3]}: {c['name']} shape={c['shape']} dtype={c['dtype']} "
              f"bytes={c['n_bytes']:,} range={c['byte_range'][0]:,}..{c['byte_range'][1]:,}")
    if issues:
        print(f"[anatomy] SANITY ISSUES: {issues}")
    return 0


if __name__ == "__main__":
    import sys
    sys.exit(main())
