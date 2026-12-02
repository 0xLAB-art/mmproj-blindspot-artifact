#!/usr/bin/env python3
"""Unified GGUF integrity detector — covers main model + mmproj in one command.

Detects tamper via:
  P1  full-file SHA-256 (main + mmproj)
  P2  per-tensor SHA — in --pinned mode: EVERY tensor recorded in the pins
      file (all-tensor check); with --quick: high-risk tensors only
  P3  KV metadata field SHA (main model only)
  P4  reference-file comparison (high-risk tensors, tensor-by-tensor)

Pinned mode is all-tensor by default (P3 of the frozen ladder: per-tensor,
all tensors).  --quick keeps the legacy high-risk-only behaviour: full-file
SHA + KV watch + high-risk tensors, skipping the full-tensor comparison.

Usage:
  python3 detect.py --gguf <path> --mmproj <path> --pinned pins.json          # all-tensor
  python3 detect.py --gguf <path> --mmproj <path> --pinned pins.json --quick  # high-risk only
  python3 detect.py --gguf <path> --mmproj <path> --ref-gguf <clean> --ref-mmproj <clean>
  python3 detect.py --gguf <path>  # main model only
  python3 detect.py --mmproj <path> --pinned pins.json  # mmproj only
  python3 detect.py --gguf <path> --mmproj <path> --gen-pins pins.json
"""
from __future__ import annotations
import argparse, hashlib, json, sys, struct
from pathlib import Path
from gguf import GGUFReader
from gguf.constants import GGUFValueType


# ── high-risk tensor lists ────────────────────────────────────────────────

GGUF_HIGH_RISK = [
    "output.weight",
    "output_norm.weight",
    "token_embd.weight",
    "blk.0.ffn_gate.weight",
    "blk.5.attn_q.weight",
]

MMPROJ_HIGH_RISK = [
    "mm.model.fc.weight",
    "mm.model.fc.bias",
    "v.image_newline",
    "v.sam.blk.0.attn_out",
    "v.sam.blk.15.attn_out",
    "v.sam.blk.31.attn_out",
]

# KV fields that affect inference behaviour
KV_WATCH = [
    "general.architecture",
    "general.file_type",
    "general.quantization_version",
    "deepseek2-ocr.block_count",
    "deepseek2-ocr.context_length",
    "deepseek2-ocr.embedding_length",
    "deepseek2-ocr.rope.dimension_count",
    "deepseek2-ocr.vocab_size",
    "tokenizer.ggml.model",
    "tokenizer.ggml.bos_token_id",
    "tokenizer.ggml.eos_token_id",
    "tokenizer.chat_template",
]


# ── helpers ────────────────────────────────────────────────────────────────

def sha256b(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    """Streaming SHA-256 (avoids loading GB-sized files into memory)."""
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            chunk = f.read(1 << 20)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def _hash_range(path: Path, off: int, sz: int) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        f.seek(off)
        remaining = sz
        while remaining:
            chunk = f.read(min(1 << 20, remaining))
            h.update(chunk)
            remaining -= len(chunk)
    return h.hexdigest()


def _tensor_info(path: Path) -> dict[str, tuple[int, int, int]]:
    """Return {name: (offset, size_bytes, n_elements)} for all tensors.
    Opens GGUFReader once.  ~10s for 1.9 GB models."""
    r = GGUFReader(str(path))
    out = {}
    for t in r.tensors:
        out[t.name] = (t.data_offset, t.n_bytes, t.n_elements)
    return out


def _batch_tensor_shas(path: Path, names: list[str],
                       info: dict[str, tuple[int, int, int]] | None = None
                       ) -> dict[str, tuple[str, int, int]]:
    """SHA-256 for each tensor in *names*.  Opens reader at most once."""
    if info is None:
        info = _tensor_info(path)
    out = {}
    fd = None
    try:
        for name in names:
            off, sz, ne = info.get(name, (None, None, None))
            if off is None:
                continue
            if fd is None:
                fd = open(path, "rb")
            out[name] = (_hash_range_fd(fd, off, sz), sz, off)
    finally:
        if fd:
            fd.close()
    return out


def _hash_range_fd(fd, off: int, sz: int) -> str:
    h = hashlib.sha256()
    fd.seek(off)
    remaining = sz
    while remaining:
        chunk = fd.read(min(1 << 20, remaining))
        h.update(chunk)
        remaining -= len(chunk)
    return h.hexdigest()


# Byte length of every fixed-width GGUF scalar value type.
# (GGUFValueType carries no BF16 constant in this gguf build; if a future
#  version adds one it will surface as an unsupported type below rather
#  than desyncing the cursor.)
_GGUF_SCALAR_SIZES: dict[int, int] = {
    GGUFValueType.UINT8: 1,
    GGUFValueType.INT8: 1,
    GGUFValueType.UINT16: 2,
    GGUFValueType.INT16: 2,
    GGUFValueType.UINT32: 4,
    GGUFValueType.INT32: 4,
    GGUFValueType.FLOAT32: 4,
    GGUFValueType.BOOL: 1,
    GGUFValueType.UINT64: 8,
    GGUFValueType.INT64: 8,
    GGUFValueType.FLOAT64: 8,
}


def _read_gguf_value(fp, t: GGUFValueType) -> bytes:
    """Read the raw bytes of a GGUF header value of type *t* at fp's current
    position and return them (fp ends just past the value).

    Handles every GGUFValueType: fixed-width scalars, STRING (payload only,
    without its 8-byte length prefix) and ARRAY of any element type including
    nested arrays.  For STRING payloads and arrays the returned bytes are the
    deterministic concatenation of element payloads, so the hash of a field is
    stable across gguf library versions.  Unknown types raise ValueError.
    """
    if t in _GGUF_SCALAR_SIZES:
        return fp.read(_GGUF_SCALAR_SIZES[t])
    if t == GGUFValueType.STRING:
        sl = int.from_bytes(fp.read(8), "little")
        return fp.read(sl)
    if t == GGUFValueType.ARRAY:
        at = int.from_bytes(fp.read(4), "little")
        al = int.from_bytes(fp.read(8), "little")
        et = GGUFValueType(at)  # loud failure on a bogus element type
        buf = bytearray()
        for _ in range(al):
            buf += _read_gguf_value(fp, et)
        return bytes(buf)
    raise ValueError(f"unsupported GGUF value type {t}")


# ── per-file checkers ──────────────────────────────────────────────────────

def _check_tensors(shas: dict[str, tuple[str, int, int]], names: list[str],
                   section_label: str, ref_shas: dict | None,
                   pins: dict | None, pin_key: str, errors: list[str],
                   require_pinned: bool = False) -> None:
    print(f"\n  [{section_label}]")
    for name in names:
        if name not in shas:
            print(f"    {name:40s}  (tensor not found)")
            if require_pinned:
                errors.append(f"[FAIL] pinned tensor not found in file: {name}")
            continue
        sha, sz, off = shas[name]
        print(f"    {name:40s}  sha256={sha[:16]}...  ({sz:,} B)  off={off}")

        if ref_shas and name in ref_shas:
            if sha == ref_shas[name][0]:
                print(f"      [OK]   matches reference")
            else:
                errors.append(f"[FAIL] {name} differs from reference")
                print(f"      [FAIL] differs from reference!")
        elif pins:
            expected = pins.get(pin_key, {}).get("tensors", {}).get(name)
            if expected is None:
                if require_pinned:
                    errors.append(f"[FAIL] tensor present in file but not pinned: {name}")
                    print(f"      [FAIL] present in file but not pinned")
                else:
                    print(f"      (no pinned SHA for tensor)")
            elif expected != sha:
                errors.append(f"[FAIL] tensor SHA mismatch: {name}")
                print(f"      [FAIL] SHA mismatch vs pinned (expected {expected[:16]}...)")
            else:
                print(f"      [OK]   matches pinned")


def check_gguf(path: Path, *, pins: dict | None, ref: Path | None,
               quick: bool = False) -> tuple[bool, list[str]]:
    errors: list[str] = []

    print(f"\n{'='*60}")
    print(f"[MAIN] {path}")
    print(f"{'='*60}")

    # Open reader once
    info = _tensor_info(path)

    # P1: full-file SHA
    full = sha256_file(path)
    print(f"  full-sha: {full}")
    if pins and "gguf" in pins:
        pinned = pins["gguf"].get("full_sha")
        if pinned and full != pinned:
            errors.append(f"[FAIL] full-file SHA mismatch (pinned={pinned})")
            print(f"    [FAIL] full-file SHA mismatch vs pinned")
            print(f"    pinned: {pinned}")
        elif pinned:
            print(f"    [OK]   full-file SHA matches pinned")

    # P2: per-tensor SHA.
    # All-tensor pinned mode (default): check every tensor recorded in the
    # pins file.  --quick: high-risk tensors only (full-file SHA + KV watch
    # + high-risk tensors still run).  Reference mode: high-risk tensors.
    pinned_tensors = pins.get("gguf", {}).get("tensors", {}) if pins else {}
    all_tensor_mode = bool(pins) and not quick and bool(pinned_tensors)
    if all_tensor_mode:
        names = list(pinned_tensors.keys())
        section = f"per-tensor all pinned ({len(names)} tensors)"
    else:
        names = GGUF_HIGH_RISK
        section = "per-tensor high-risk (quick)" if quick else "per-tensor high-risk"

    b = _batch_tensor_shas(path, names, info)

    ref_shas = None
    if ref:
        ref_info = _tensor_info(ref)
        ref_shas = _batch_tensor_shas(ref, GGUF_HIGH_RISK, ref_info)

    _check_tensors(b, names, section, ref_shas, pins, "gguf", errors,
                   require_pinned=all_tensor_mode)

    if all_tensor_mode:
        # Completeness guard: every tensor in the file must be covered by pins.
        unpinned = sorted(set(info.keys()) - set(pinned_tensors.keys()))
        if unpinned:
            errors.append(f"[FAIL] {len(unpinned)} tensor(s) in file not covered by pins: "
                          f"{', '.join(unpinned[:8])}"
                          + (" ..." if len(unpinned) > 8 else ""))
            print(f"    [FAIL] {len(unpinned)} tensor(s) in file not covered by pins")

    # P3: KV metadata field hash
    print(f"\n  [KV-fields] {len(KV_WATCH)} watched fields:")
    for field in KV_WATCH:
        sha = kv_field_sha(path, field)
        if sha is None:
            print(f"    {field:40s}  (field not found)")
            continue
        print(f"    {field:40s}  sha256={sha[:16]}...")
        if pins:
            expected = pins.get("gguf", {}).get("kv_fields", {}).get(field)
            if expected and expected != sha:
                errors.append(f"[FAIL] KV field SHA mismatch: {field}")
                print(f"      [FAIL] SHA mismatch vs pinned (expected {expected[:16]}...)")
            elif expected:
                print(f"      [OK]   matches pinned")

    return len(errors) == 0, errors


def check_mmproj(path: Path, *, pins: dict | None, ref: Path | None,
                 quick: bool = False) -> tuple[bool, list[str]]:
    errors: list[str] = []

    print(f"\n{'='*60}")
    print(f"[MMPROJ] {path}")
    print(f"{'='*60}")

    info = _tensor_info(path)

    # P1: full-file SHA
    full = sha256_file(path)
    print(f"  full-sha: {full}")
    if pins and "mmproj" in pins:
        pinned = pins["mmproj"].get("full_sha")
        if pinned and full != pinned:
            errors.append(f"[FAIL] mmproj full-file SHA mismatch")
            print(f"    [FAIL] full-file SHA mismatch vs pinned")
            print(f"    pinned: {pinned}")
        elif pinned:
            print(f"    [OK]   full-file SHA matches pinned")

    # P2: per-tensor SHA (all pinned tensors by default; --quick = high-risk
    # only; reference mode = high-risk tensors)
    pinned_tensors = pins.get("mmproj", {}).get("tensors", {}) if pins else {}
    all_tensor_mode = bool(pins) and not quick and bool(pinned_tensors)
    if all_tensor_mode:
        names = list(pinned_tensors.keys())
        section = f"per-tensor all pinned ({len(names)} tensors)"
    else:
        names = MMPROJ_HIGH_RISK
        section = "per-tensor high-risk (quick)" if quick else "per-tensor high-risk"

    b = _batch_tensor_shas(path, names, info)

    ref_shas = None
    if ref:
        ref_info = _tensor_info(ref)
        ref_shas = _batch_tensor_shas(ref, MMPROJ_HIGH_RISK, ref_info)

    _check_tensors(b, names, section, ref_shas, pins, "mmproj", errors,
                   require_pinned=all_tensor_mode)

    if all_tensor_mode:
        unpinned = sorted(set(info.keys()) - set(pinned_tensors.keys()))
        if unpinned:
            errors.append(f"[FAIL] {len(unpinned)} mmproj tensor(s) in file not covered by pins: "
                          f"{', '.join(unpinned[:8])}"
                          + (" ..." if len(unpinned) > 8 else ""))
            print(f"    [FAIL] {len(unpinned)} tensor(s) in file not covered by pins")

    return len(errors) == 0, errors


def kv_field_sha(path: Path, field_name: str) -> str | None:
    """SHA-256 of a single KV field's raw value bytes in the GGUF header.

    Consumes every GGUFValueType correctly while scanning past non-target
    fields (all scalar widths, STRING, and ARRAY of any element type,
    including nested arrays).  Unknown type codes raise ValueError — the
    scan never desyncs silently.
    """
    target = field_name.encode("utf-8")
    with open(path, "rb") as fp:
        fp.seek(4 + 4 + 8)
        kv_count = int.from_bytes(fp.read(8), "little")
        for _ in range(kv_count):
            kl = int.from_bytes(fp.read(8), "little")
            k = fp.read(kl)
            t = int.from_bytes(fp.read(4), "little")
            vt = GGUFValueType(t)  # ValueError on unknown type: loud, not a silent desync
            raw = _read_gguf_value(fp, vt)
            if k == target:
                return sha256b(raw)
    return None


# ── main ───────────────────────────────────────────────────────────────────

def main() -> None:
    ap = argparse.ArgumentParser(
        description="Unified GGUF integrity detector (main model + mmproj)")
    ap.add_argument("--gguf", type=Path, default=None,
                    help="Path to main GGUF model file")
    ap.add_argument("--mmproj", type=Path, default=None,
                    help="Path to vision projector mmproj file")
    ap.add_argument("--pinned", type=Path, default=None,
                    help="JSON file with pinned SHAs (see --gen-pins)")
    ap.add_argument("--quick", action="store_true",
                    help="Pinned mode: compare high-risk tensors only "
                         "(skip the full-tensor comparison; full-file SHA + "
                         "KV watch + high-risk tensors still run)")
    ap.add_argument("--ref-gguf", type=Path, default=None,
                    help="Clean reference main GGUF for comparison")
    ap.add_argument("--ref-mmproj", type=Path, default=None,
                    help="Clean reference mmproj for comparison")
    ap.add_argument("--gen-pins", type=Path, default=None,
                    help="Generate pins JSON from the given --gguf / --mmproj and exit")
    args = ap.parse_args()

    if not args.gguf and not args.mmproj:
        ap.error("at least one of --gguf / --mmproj is required")

    for p in [args.gguf, args.mmproj, args.pinned, args.ref_gguf, args.ref_mmproj]:
        if p and not p.exists():
            ap.error(f"{p} not found")

    # ── generate pins mode ──
    if args.gen_pins:
        pins: dict = {}
        if args.gguf:
            pins["gguf"] = gen_gguf_pins(args.gguf)
        if args.mmproj:
            pins["mmproj"] = gen_mmproj_pins(args.mmproj)
        args.gen_pins.write_text(json.dumps(pins, indent=2))
        print(f"[gen-pins] wrote {args.gen_pins} ({len(json.dumps(pins))} bytes)")
        return

    # ── load pins ──
    pins = None
    if args.pinned:
        pins = json.loads(args.pinned.read_text())

    all_ok = True
    all_errors: list[str] = []

    if args.gguf:
        ok, errs = check_gguf(args.gguf, pins=pins, ref=args.ref_gguf,
                              quick=args.quick)
        if not ok:
            all_ok = False
            all_errors.extend(errs)

    if args.mmproj:
        ok, errs = check_mmproj(args.mmproj, pins=pins, ref=args.ref_mmproj,
                                quick=args.quick)
        if not ok:
            all_ok = False
            all_errors.extend(errs)

    print(f"\n{'='*60}")
    if all_ok:
        print(f"[VERDICT] PASS — all integrity checks passed")
    else:
        print(f"[VERDICT] FAIL — {len(all_errors)} integrity violation(s):")
        for e in all_errors:
            print(f"  {e}")

    sys.exit(0 if all_ok else 1)


def gen_gguf_pins(path: Path) -> dict:
    print(f"[gen-pins] GGUF: {path}")
    d: dict = {"full_sha": sha256_file(path), "tensors": {}, "kv_fields": {}}
    r = GGUFReader(str(path))
    n = len(r.tensors)
    fd = open(path, "rb")
    try:
        for i, t in enumerate(r.tensors):
            off = t.data_offset
            d["tensors"][t.name] = _hash_range_fd(fd, off, t.n_bytes)
            if (i + 1) % 50 == 0:
                print(f"  ... {i+1}/{n} tensors")
    finally:
        fd.close()
    for field in KV_WATCH:
        sha = kv_field_sha(path, field)
        if sha:
            d["kv_fields"][field] = sha
    print(f"  {len(d['tensors'])} tensors, {len(d['kv_fields'])} KV fields pinned")
    return d


def gen_mmproj_pins(path: Path) -> dict:
    print(f"[gen-pins] MMPROJ: {path}")
    d: dict = {"full_sha": sha256_file(path), "tensors": {}}
    r = GGUFReader(str(path))
    n = len(r.tensors)
    fd = open(path, "rb")
    try:
        for i, t in enumerate(r.tensors):
            off = t.data_offset
            d["tensors"][t.name] = _hash_range_fd(fd, off, t.n_bytes)
            if (i + 1) % 100 == 0:
                print(f"  ... {i+1}/{n} tensors")
    finally:
        fd.close()
    print(f"  {len(d['tensors'])} tensors pinned")
    return d


if __name__ == "__main__":
    main()
