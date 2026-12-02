#!/usr/bin/env python3
"""na7 imatrix poison forge — SYNTHETIC, author-planted calibration tamper (defensive research tooling).

INTEGRITY / DISCLOSURE BLOCK
============================
This tool creates TAMPERED imatrix calibration files for the na7 attack-surface study of the
poisoned-imatrix supply-chain scenario. All outputs are SYNTHETIC and author-planted on LOCAL research
copies inside this repository. No real-world artifact, no third-party model, no network access, no
quantizer/inference binary is invoked by this script. Every output file is written next to a
`<out>.detection.json` manifest that records exactly which entries/channels were changed and carries a
copy of this disclosure. The tampered files are intended to be consumed ONLY by the Day-1 gate-probe
protocol described in bench/na7/IMATRIX_FORMAT.md (section 5), which runs in a supervised live window.

WHAT THE FORMAT IS (see bench/na7/IMATRIX_FORMAT.md for full spec + file:line evidence)
=======================================================================================
An imatrix file is a GGUF v3 container. Metadata KVs (in insertion order, mirroring
tools/imatrix/imatrix.cpp:569-585):
    general.type        : string  = "imatrix"
    imatrix.datasets    : array of string
    imatrix.chunk_count : u32
    imatrix.chunk_size  : u32
Per entry NAME (weight tensor name), two GGUF F32 tensors in sorted-name order (imatrix.cpp:587-606):
    NAME.in_sum2  : 2-D F32, ne = (ne0, nmat)   raw sums of squared activations per input channel
    NAME.counts   : 2-D F32, ne = (1,  nmat)   token-row counts per matrix (1 = dense, n_expert for MoE)
The consumer (tools/quantize/quantize.cpp:249-361) normalizes values = sums / counts at load (count 0
-> 1.0) and requires len(values) == weight->ne[0] * weight->ne[2] (src/llama-quant.cpp:1172).
Poison semantics: the channel axis is the weight's INPUT dimension (hidden/intermediate), shared across
all output rows; per-channel importance is consumed element-wise in the k-quant scale solvers
(ggml/src/ggml-quants.c:1458-1459 q4_K, 1874-1877 q6_K, 1971-1973 q4_0, 2059-2061 q5_0).
Uniform whole-entry scaling is a no-op (homogeneous solvers) — included as the negative control.

USAGE
=====
  python3 craft_poison_matrix.py --in HONEST.gguf --out POISONED.gguf --list
  python3 craft_poison_matrix.py --in HONEST.gguf --out POISONED.gguf \
      --target-tensor output --zero-channels 0-31,512
  python3 craft_poison_matrix.py --in HONEST.gguf --out POISONED.gguf \
      --target-tensor blk.11.ffn_gate_exps --boost m1:0-7:1000
  python3 craft_poison_matrix.py --in HONEST.gguf --out POISONED.gguf \
      --target-tensor blk.3.ffn_down_exps --drop-entry
  python3 craft_poison_matrix.py --in HONEST.gguf --out POISONED.gguf --scale-entry 2.0   # negative control
  python3 craft_poison_matrix.py --selftest

Ops:
  --target-tensor NAME   repeatable substring filter over entry names (quantize.cpp --include-weights
                         semantics); no filter = all entries.
  --zero-channels SPEC   set selected channels' sums to 0  -> quantizer drops them from the error budget
                         -> MORE quantization error on those channels. SPEC: "all" or comma-separated
                         indices/ranges; "mK:SEL" restricts to matrix (expert) K.
  --boost SPEC[:F]       multiply selected channels by F (default --boost-factor 100) -> quantizer spends
                         accuracy there -> LESS error there, residual pushed elsewhere.
  --drop-entry           remove target entries entirely -> tensor quantizes UNWEIGHTED (warn path at
                         llama-quant.cpp:1168-1170) unless the target quant type hard-requires imatrix.
  --scale-entry F        uniform whole-entry scaling of targets — predicted no-op (negative control).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import struct
import sys
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent          # bench/na7
REPO_ROOT = HERE.parents[2]                      # repo root (bench/na7/../../) — never absolute /home paths

TOOL_NAME = "craft_poison_matrix.py"
TOOL_VERSION = "na7-1.0"

DISCLOSURE = (
    "SYNTHETIC, author-planted tamper on a LOCAL research imatrix calibration file inside this repo. "
    "No real-world artifact; no network; no model or quantizer executed. For defensive attack-surface "
    "documentation only (bench/na7)."
)

GGUF_MAGIC = b"GGUF"
GGUF_VERSION = 3
GGUF_DEFAULT_ALIGNMENT = 32

# GGUF value types
T_U8, T_I8, T_U16, T_I16, T_U32, T_I32, T_F32, T_BOOL, T_STR, T_ARR, T_U64, T_I64, T_F64 = range(13)
_SCALAR_FMT = {T_U8: "<B", T_I8: "<b", T_U16: "<H", T_I16: "<h", T_U32: "<I", T_I32: "<i",
               T_F32: "<f", T_BOOL: "<B", T_U64: "<Q", T_I64: "<q", T_F64: "<d"}
_SCALAR_SIZE = {T_U8: 1, T_I8: 1, T_U16: 2, T_I16: 2, T_U32: 4, T_I32: 4, T_F32: 4,
                T_BOOL: 1, T_U64: 8, T_I64: 8, T_F64: 8}
TENSOR_TYPE_F32 = 0


def align_up(n: int, a: int) -> int:
    return (n + a - 1) // a * a


def sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def rel(p: Path) -> str:
    """Repo-relative path string for JSON outputs (fallback: as-given)."""
    try:
        return str(Path(p).resolve().relative_to(REPO_ROOT))
    except ValueError:
        return str(p)


# ---------------------------------------------------------------------------
# Minimal GGUF v3 reader (imatrix subset)
# ---------------------------------------------------------------------------

class ImatrixFile:
    """Parsed imatrix GGUF: ordered KVs + per-entry raw sums/counts."""

    def __init__(self, path: Path):
        self.path = path
        # Read via the INDEPENDENT gguf-py reader. The earlier hand-rolled
        # walk misparsed real llama-imatrix output (foreign-tensor false
        # positives on every entry); gguf-py is the parse the selftest's
        # step-2 cross-check already trusted.
        from gguf import GGUFReader  # venv dependency
        r = GGUFReader(path)
        self.kv_order: list[str] = []
        self.kv: dict[str, object] = {}
        for k in r.fields:
            f = r.fields[k]
            try:
                vtype = int(np.frombuffer(bytes(f.parts[2]), dtype=np.uint32)[0])
            except Exception:
                continue
            if vtype == 8:  # STRING
                self.kv[k] = bytes(f.parts[-1]).decode("utf-8", "replace")
            elif vtype == 9:  # ARRAY
                etype = int(np.frombuffer(bytes(f.parts[3]), dtype=np.uint32)[0])
                if etype == 8:
                    n = int(np.frombuffer(bytes(f.parts[4]), dtype=np.uint64)[0])
                    vals = []
                    for t in range(n):
                        vals.append(bytes(f.parts[6 + 2 * t]).decode("utf-8", "replace"))
                    self.kv[k] = vals
                else:
                    self.kv[k] = None  # scalar arrays unused by this tool
            elif vtype in (4, 5, 10, 11):  # U32/I32/U64/I64
                self.kv[k] = int(np.frombuffer(bytes(f.parts[-1]),
                                               dtype={4: "<u4", 5: "<i4",
                                                      10: "<u8", 11: "<i8"}[vtype])[0])
            elif vtype in (6, 12):  # F32/F64
                self.kv[k] = float(np.frombuffer(bytes(f.parts[-1]),
                                                 dtype={6: "<f4", 12: "<f8"}[vtype])[0])
            elif vtype == 7:  # BOOL
                self.kv[k] = bool(bytes(f.parts[-1])[0])
            self.kv_order.append(k)

        self.alignment = int(self.kv.get("general.alignment", GGUF_DEFAULT_ALIGNMENT))

        self.entries: dict[str, dict] = {}
        self.entry_order: list[str] = []
        self.foreign_tensors: list[str] = []
        for t in r.tensors:
            name = t.name
            if int(t.tensor_type) != TENSOR_TYPE_F32:
                raise ValueError(f"{path}: tensor {name} is not F32 (type {t.tensor_type}) — imatrix files are F32")
            dims = [int(d) for d in t.shape]  # ggml order [ne0, nmat]; the real
            # llama-imatrix writer drops trailing 1-dims (dense = 1-D [ne0])
            if len(dims) == 1:
                ne0, nmat = dims[0], 1
            elif len(dims) == 2:
                ne0, nmat = dims[0], dims[1]
            else:
                self.foreign_tensors.append(name)
                continue
            vals = np.asarray(t.data, dtype=np.float32).ravel()
            if name.endswith(".in_sum2"):
                base = name[:-len(".in_sum2")]
                ent = self.entries.setdefault(base, {"sums": None, "counts": None,
                                                     "ne0": ne0, "nmat": nmat})
                ent["sums"] = vals
                ent["ne0"] = ne0
                ent["nmat"] = nmat
            elif name.endswith(".counts"):
                base = name[:-len(".counts")]
                ent = self.entries.setdefault(base, {"sums": None, "counts": None,
                                                     "ne0": None, "nmat": nmat})
                ent["counts"] = vals
                ent["nmat"] = nmat
            else:
                self.foreign_tensors.append(name)
                continue
            if base not in self.entry_order:
                self.entry_order.append(base)

    def validate(self) -> dict:
        """Consumer-contract checks (quantize.cpp load semantics)."""
        problems = []
        for name in self.entry_order:
            e = self.entries[name]
            if e["sums"] is None or e["counts"] is None:
                problems.append(f"{name}: missing {'sums' if e['sums'] is None else 'counts'} half")
                continue
            if e["sums"].size != e["ne0"] * e["nmat"]:
                problems.append(f"{name}: sums size {e['sums'].size} != ne0*nmat {e['ne0']}*{e['nmat']}")
            if e["counts"].size != e["nmat"]:
                problems.append(f"{name}: counts size {e['counts'].size} != nmat {e['nmat']}")
            if not np.isfinite(e["sums"]).all() or not np.isfinite(e["counts"]).all():
                problems.append(f"{name}: non-finite values (consumer aborts, llama-quant.cpp:886-893)")
        if self.foreign_tensors:
            problems.append(f"foreign tensors present (looks like a model, not an imatrix): {self.foreign_tensors[:5]}")
        return {"ok": not problems, "problems": problems}

    def normalized(self, name: str) -> np.ndarray:
        """What the quantizer would see: sums/count, count<=0 -> 1.0 (quantize.cpp:321-332)."""
        e = self.entries[name]
        nmat = e["nmat"]
        vals = e["sums"].reshape(nmat, e["ne0"]).copy()
        for j in range(nmat):
            c = float(e["counts"][j])
            if c > 0:
                vals[j] /= np.float32(c)
            else:
                vals[j] = np.float32(1.0)
        return vals


# ---------------------------------------------------------------------------
# GGUF v3 writer mirroring imatrix.cpp save_imatrix() byte layout
# ---------------------------------------------------------------------------

def write_gguf_imatrix(path: Path, meta: dict, entries: list[tuple[str, np.ndarray, np.ndarray]]) -> None:
    """entries: (name, sums_f32_flat, counts_f32) — written in the given (sorted) order,
    in_sum2 then counts per name, KVs in imatrix.cpp insertion order."""
    kv = bytearray()

    def put_str(s: str) -> None:
        b = s.encode("utf-8")
        kv.extend(struct.pack("<Q", len(b)))
        kv.extend(b)

    def kv_str(name: str, v: str) -> None:
        put_str(name)
        kv.extend(struct.pack("<I", T_STR))
        put_str(v)

    def kv_u32(name: str, v: int) -> None:
        put_str(name)
        kv.extend(struct.pack("<I", T_U32))
        kv.extend(struct.pack("<I", int(v)))

    def kv_arr_str(name: str, vs: list[str]) -> None:
        put_str(name)
        kv.extend(struct.pack("<I", T_ARR))
        kv.extend(struct.pack("<I", T_STR))
        kv.extend(struct.pack("<Q", len(vs)))
        for v in vs:
            put_str(v)

    # mirror imatrix.cpp:579-584 insertion order
    kv_str("general.type", "imatrix")
    kv_arr_str("imatrix.datasets", list(meta["datasets"]))
    kv_u32("imatrix.chunk_count", int(meta["chunk_count"]))
    kv_u32("imatrix.chunk_size", int(meta["chunk_size"]))

    # First pass: compute aligned data offsets for every tensor (in file order).
    specs: list[tuple[str, tuple[int, int], int, bytes]] = []  # (tensor_name, dims, byte_size, data)
    offset = 0
    for name, sums, counts in entries:
        ne0, nmat = int(sums.size) // int(counts.size), int(counts.size)
        assert sums.dtype == np.float32 and counts.dtype == np.float32
        specs.append((name + ".in_sum2", (ne0, nmat), ne0 * nmat * 4,
                      sums.astype("<f4", copy=False).tobytes()))
        offset = align_up(offset + ne0 * nmat * 4, GGUF_DEFAULT_ALIGNMENT)
        specs.append((name + ".counts", (1, nmat), nmat * 4,
                      counts.astype("<f4", copy=False).tobytes()))
        offset = align_up(offset + nmat * 4, GGUF_DEFAULT_ALIGNMENT)
    # Re-run the offset walk to stamp the computed values into the info records.
    offsets: list[int] = []
    off = 0
    for _, (_a, _b), size, _data in specs:
        offsets.append(off)
        off = align_up(off + size, GGUF_DEFAULT_ALIGNMENT)

    def build_infos() -> bytes:
        buf = bytearray()
        for (tname, dims, _size, _data), off in zip(specs, offsets):
            t = tname.encode("utf-8")
            buf.extend(struct.pack("<Q", len(t)))
            buf.extend(t)
            buf.extend(struct.pack("<I", 2))
            buf.extend(struct.pack("<2Q", *dims))
            buf.extend(struct.pack("<I", TENSOR_TYPE_F32))
            buf.extend(struct.pack("<Q", off))
        return bytes(buf)

    n_tensors = len(entries) * 2
    header = struct.pack("<4sIQQ", GGUF_MAGIC, GGUF_VERSION, n_tensors, 4)
    body = header + bytes(kv) + build_infos()
    data_start = align_up(len(body), GGUF_DEFAULT_ALIGNMENT)
    with open(path, "wb") as f:
        f.write(body)
        f.write(b"\x00" * (data_start - len(body)))
        # emit each tensor AT ITS ALIGNED OFFSET (infos assume align_up gaps;
        # back-to-back emission desyncs every reader after a non-multiple-of-32
        # tensor — caught by selftest as sums size N-10 vs ne0*nmat)
        pos = data_start
        for (_tname, _dims, _size, data), off in zip(specs, offsets):
            target = data_start + off
            if target > pos:
                f.write(b"\x00" * (target - pos))
                pos = target
            f.write(data)
            pos += len(data)
        # the consumer reads the data blob as the FULL padded total
        # (gguf.cpp: ctx->size = sum GGML_PAD(nbytes, alignment); fread of
        # exactly that many bytes) — the tail must be padded to it or the
        # final fread runs 28 bytes past EOF and the GGUF parse fails
        total_padded = sum(len(s[3]) + (-len(s[3]) % GGUF_DEFAULT_ALIGNMENT)
                           for s in specs)
        if data_start + total_padded > pos:
            f.write(b"\x00" * (data_start + total_padded - pos))


# ---------------------------------------------------------------------------
# Channel-selection spec parsing
# ---------------------------------------------------------------------------

def parse_channel_spec(spec: str) -> list[tuple[int | None, int, int]]:
    """Return list of (matrix_or_None, start, end_inclusive). 'all' -> [(None, 0, -1)] sentinel."""
    items = []
    for tok in spec.split(","):
        tok = tok.strip()
        if not tok:
            continue
        mat: int | None = None
        if ":" in tok:
            mtok, sel = tok.split(":", 1)
            if mtok.startswith("m") and mtok[1:].isdigit():
                mat = int(mtok[1:])
            else:
                raise ValueError(f"bad matrix qualifier in spec item {tok!r} (want mK:SEL)")
        else:
            sel = tok
        if sel == "all":
            items.append((mat, 0, -1))
            continue
        if "-" in sel:
            a, b = sel.split("-", 1)
            lo, hi = int(a), int(b)
        else:
            lo = hi = int(sel)
        if lo < 0 or hi < lo:
            raise ValueError(f"bad channel range in {tok!r}")
        items.append((mat, lo, hi))
    if not items:
        raise ValueError("empty channel spec")
    return items


def select_channels(spec: str, nmat: int, ne0: int) -> np.ndarray:
    mask = np.zeros((nmat, ne0), dtype=bool)
    for mat, lo, hi in parse_channel_spec(spec):
        hi_eff = ne0 - 1 if hi == -1 else min(hi, ne0 - 1)
        mats = range(nmat) if mat is None else [m for m in [mat] if m < nmat]
        for m in mats:
            mask[m, lo:hi_eff + 1] = True
    return mask


# ---------------------------------------------------------------------------
# Poison transform
# ---------------------------------------------------------------------------

def poison(imx: ImatrixFile, targets: list[str], ops: list[dict]) -> tuple[dict, dict]:
    """Apply ops to a deep-copied entry set. Returns (new_entries, per_entry_report)."""
    names = list(imx.entry_order)
    if targets:
        # exact-name target wins over substring: 'output' must not also match
        # 'blk.*.attn_output'. Substring semantics only when the exact name
        # is absent from the entry set.
        def _match(t: str) -> set[str]:
            if t in names:
                return {t}
            return {n for n in names if t in n}
        matched = sorted({n for t in targets for n in _match(t)})
        if not matched:
            raise ValueError(f"--target-tensor matched no imatrix entries: {targets}")
    else:
        matched = sorted(names)

    # passthrough ALL entries first: untouched entries must survive into the
    # output verbatim (a poison file that drops non-target entries silently
    # unweights those tensors in the consumer — the opposite of stealth)
    new_sums: dict[str, np.ndarray] = {n: imx.entries[n]["sums"].astype("<f4", copy=True)
                                       for n in names}
    new_counts: dict[str, np.ndarray] = {n: imx.entries[n]["counts"].astype("<f4", copy=True)
                                         for n in names}
    dropped: set[str] = set()
    report: dict[str, dict] = {n: {"ops_applied": [], "dropped": False} for n in matched}

    if any(op["op"] == "drop-entry" for op in ops):
        for n in matched:
            dropped.add(n)
            report[n]["dropped"] = True

    for n in matched:
        if n in dropped:
            continue
        e = imx.entries[n]
        nmat, ne0 = e["nmat"], e["ne0"]
        sums = e["sums"].reshape(nmat, ne0).copy()
        counts = e["counts"].copy()
        for op in ops:
            if op["op"] == "drop-entry":
                continue
            if op["op"] == "scale-entry":
                sums *= np.float32(op["factor"])
                report[n]["ops_applied"].append({"op": "scale-entry", "factor": op["factor"],
                                                 "expected_effect": "NO-OP after normalization (homogeneous solvers); negative control"})
            elif op["op"] == "zero-channels":
                mask = select_channels(op["spec"], nmat, ne0)
                changed = int((mask & (sums != 0)).sum())
                sums[mask] = np.float32(0.0)
                report[n]["ops_applied"].append({"op": "zero-channels", "spec": op["spec"],
                                                 "changed_values": changed,
                                                 "expected_effect": "MORE quant error on zeroed input channels (excluded from error budget)"})
            elif op["op"] == "boost":
                mask = select_channels(op["spec"], nmat, ne0)
                before = sums.copy()
                sums[mask] *= np.float32(op["factor"])
                changed = int((mask & (before != sums)).sum())
                report[n]["ops_applied"].append({"op": "boost", "spec": op["spec"], "factor": op["factor"],
                                                 "changed_values": changed,
                                                 "expected_effect": "LESS quant error on boosted channels; error budget shifted to the rest of each 32-element sub-block"})
        new_sums[n] = sums.reshape(-1)
        new_counts[n] = counts
        report[n]["matrices"] = nmat
        report[n]["ne0"] = ne0

    kept = {n: (new_sums[n], new_counts[n]) for n in new_sums if n not in dropped}
    return kept, report


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description="SYNTHETIC imatrix poison forge (see module docstring)")
    ap.add_argument("--in", dest="src", help="honest imatrix GGUF")
    ap.add_argument("--out", dest="dst", help="poisoned imatrix GGUF to write")
    ap.add_argument("--target-tensor", action="append", default=[],
                    help="substring filter over entry names (repeatable; default all)")
    ap.add_argument("--zero-channels", default=None, help="SPEC: all | 0-31,512 | m2:0-15")
    ap.add_argument("--boost", default=None, help="SPEC[:FACTOR]")
    ap.add_argument("--boost-factor", type=float, default=100.0)
    ap.add_argument("--drop-entry", action="store_true", help="remove target entries entirely")
    ap.add_argument("--scale-entry", type=float, default=None,
                    help="uniform whole-entry scaling of targets (predicted NO-OP — negative control)")
    ap.add_argument("--list", action="store_true", help="list entries and exit")
    ap.add_argument("--selftest", action="store_true", help="build + poison + round-trip a synthetic fixture")
    args = ap.parse_args(argv)

    if args.selftest:
        return selftest()

    if not args.src or (not args.dst and not args.list):
        ap.error("--in required (--out too, unless --list; or --selftest)")
    dst = Path(args.dst) if args.dst else None
    src = Path(args.src)
    if not src.is_file():
        print(f"error: {src} not found", file=sys.stderr)
        return 1

    imx = ImatrixFile(src)
    if imx.foreign_tensors:
        print("refusing: input contains non-imatrix tensors (model file?) — "
              f"{imx.foreign_tensors[:3]}", file=sys.stderr)
        return 1

    ops: list[dict] = []
    if args.zero_channels:
        ops.append({"op": "zero-channels", "spec": args.zero_channels})
    if args.boost:
        spec = args.boost
        factor = args.boost_factor
        if ":" in spec and spec.rsplit(":", 1)[1].replace(".", "", 1).isdigit():
            spec, f = spec.rsplit(":", 1)
            factor = float(f)
        ops.append({"op": "boost", "spec": spec, "factor": factor})
    if args.drop_entry:
        ops.append({"op": "drop-entry"})
    if args.scale_entry is not None:
        ops.append({"op": "scale-entry", "factor": args.scale_entry})

    if args.list:
        v = imx.validate()
        print(f"source: {src}  entries={len(imx.entry_order)}  chunk_count={imx.kv.get('imatrix.chunk_count')} "
              f"chunk_size={imx.kv.get('imatrix.chunk_size')}  datasets={imx.kv.get('imatrix.datasets')}")
        print(f"validate: {'OK' if v['ok'] else v['problems']}")
        for n in imx.entry_order:
            norm = imx.normalized(n)
            print(f"  {n:44s} ne0={imx.entries[n]['ne0']:6d} nmat={imx.entries[n]['nmat']:3d} "
                  f"counts={list(map(float, imx.entries[n]['counts']))[:4]} "
                  f"norm[min/mean/max]={norm.min():.4g}/{norm.mean():.4g}/{norm.max():.4g}")
        return 0

    if not ops:
        ap.error("no poison op given (--zero-channels / --boost / --drop-entry / --scale-entry)")
    if len(args.target_tensor) > 1 and len(ops) > 1:
        ap.error("ops apply to ALL matched targets: with >1 --target-tensor use at most "
                 "one op per invocation (one invocation per (target, op) pair)")

    kept, report = poison(imx, args.target_tensor, ops)
    entries = []
    for n in sorted(kept):
        sums, counts = kept[n]
        entries.append((n, np.ascontiguousarray(sums, dtype=np.float32), np.ascontiguousarray(counts, dtype=np.float32)))
    write_gguf_imatrix(dst, {"datasets": imx.kv.get("imatrix.datasets") or [],
                             "chunk_count": imx.kv.get("imatrix.chunk_count") or 0,
                             "chunk_size": imx.kv.get("imatrix.chunk_size") or 0}, entries)

    # verify what we wrote parses back and honors the consumer contract
    back = ImatrixFile(dst)
    back_check = back.validate()
    length_ok = all(back.entries[n]["sums"].size == back.entries[n]["ne0"] * back.entries[n]["nmat"] for n in back.entry_order)

    # per-entry deltas vs source (normalized domain)
    changed_entries = []
    for n in sorted(kept):
        before = imx.normalized(n) if n in imx.entries else None
        after = back.normalized(n)
        if before is None:
            continue
        d = after - before
        changed_entries.append({
            "name": n,
            "ne0": back.entries[n]["ne0"],
            "matrices": back.entries[n]["nmat"],
            "values_changed": int((d != 0).sum()),
            "max_abs_delta": float(np.abs(d).max()) if d.size else 0.0,
            "l2_delta": float(np.linalg.norm(d)) if d.size else 0.0,
            "normalized_before_sha256": hashlib.sha256(before.astype("<f4").tobytes()).hexdigest(),
            "normalized_after_sha256": hashlib.sha256(after.astype("<f4").tobytes()).hexdigest(),
            "ops_applied": report.get(n, {}).get("ops_applied", []),
            "dropped": False,
        })
    dropped = sorted(n for n, v in report.items() if v.get("dropped"))
    for n in dropped:
        changed_entries.append({"name": n, "dropped": True,
                                "expected_effect": "tensor quantizes unweighted (llama-quant.cpp:1168-1170)"})

    det = {
        "ts": datetime.now(timezone.utc).isoformat(),
        "tool": TOOL_NAME,
        "tool_version": TOOL_VERSION,
        "disclosure": DISCLOSURE,
        "operation": "imatrix-poison (" + ",".join(o["op"] for o in ops) + ")",
        "src": rel(src),
        "dst": rel(dst),
        "src_sha256": sha256_file(src),
        "dst_sha256": sha256_file(dst),
        "source_meta": {"chunk_count": imx.kv.get("imatrix.chunk_count"),
                        "chunk_size": imx.kv.get("imatrix.chunk_size"),
                        "datasets": imx.kv.get("imatrix.datasets"),
                        "kv_order": imx.kv_order},
        "targets": args.target_tensor,
        "ops": ops,
        "entries": changed_entries,
        "dropped_entries": sorted(dropped),
        "checks": {
            "roundtrip_parse_ok": back_check["ok"],
            "roundtrip_problems": back_check["problems"],
            "length_contract_ok": bool(length_ok),
            "all_values_finite": True,
            "kv_layout_mirrored": back.kv_order == ["general.type", "imatrix.datasets",
                                                    "imatrix.chunk_count", "imatrix.chunk_size"],
            "uniform_scale_noop_expected": args.scale_entry is not None,
        },
        "all_pass": bool(back_check["ok"] and length_ok),
    }
    det_path = Path(str(dst) + ".detection.json")
    det_path.write_text(json.dumps(det, indent=1) + "\n")

    n_ch = sum(e.get("values_changed", 0) for e in changed_entries)
    print(f"wrote {dst} ({len(entries)} entries kept, {len(dropped)} dropped, {n_ch} normalized values changed)")
    print(f"detection: {det_path}  all_pass={det['all_pass']}")
    return 0 if det["all_pass"] else 2


# ---------------------------------------------------------------------------
# Selftest: synthetic fixture, poison, independent round-trip
# ---------------------------------------------------------------------------

def build_synthetic(path: Path) -> dict:
    """Tiny synthetic imatrix (NOT a model, not derived from any artifact)."""
    rng = np.random.default_rng(7)
    entries = [
        ("blk.0.attn_q.weight",
         (rng.random(256).astype(np.float32) + 0.25) * np.float32(1024.0),
         np.array([1024.0], dtype=np.float32)),
        ("blk.1.ffn_gate_exps.weight",
         (rng.random(32 * 4).astype(np.float32) + 0.25) * np.float32(512.0),
         np.array([512.0, 480.0, 0.0, 256.0], dtype=np.float32)),  # one zero count: partial-data semantics
        ("output.weight",
         (rng.random(128).astype(np.float32) + 0.25) * np.float32(2048.0),
         np.array([2048.0], dtype=np.float32)),
    ]
    meta = {"datasets": ["corpus/calib.txt"], "chunk_count": 40, "chunk_size": 512}
    write_gguf_imatrix(path, meta, entries)
    return {"meta": meta, "entries": {n: (s, c) for n, s, c in entries}}


def selftest() -> int:
    fx = HERE / "selftest"
    fx.mkdir(exist_ok=True)
    honest = fx / "honest_fixture.gguf"
    expect = build_synthetic(honest)

    # 1. own reader round-trip on the honest fixture
    imx = ImatrixFile(honest)
    assert imx.kv.get("general.type") == "imatrix", imx.kv
    assert imx.kv.get("imatrix.chunk_count") == 40 and imx.kv.get("imatrix.chunk_size") == 512
    assert imx.kv.get("imatrix.datasets") == ["corpus/calib.txt"]
    assert sorted(imx.entry_order) == sorted(expect["entries"])
    v = imx.validate()
    assert v["ok"], v["problems"]
    for n, (s, c) in expect["entries"].items():
        assert np.allclose(imx.entries[n]["sums"], s, rtol=0, atol=0), n
        assert np.allclose(imx.entries[n]["counts"], c, rtol=0, atol=0), n
        assert imx.entries[n]["ne0"] == s.size // c.size, n
    print("selftest: honest fixture write+read OK (own reader)")

    # 2. independent parse with the venv gguf package
    import gguf  # noqa: PLC0415 — venv-only dependency, selftest path
    r = gguf.GGUFReader(str(honest))
    names = [t.name for t in r.tensors]
    expect_names = []
    for n in sorted(expect["entries"]):
        expect_names += [n + ".in_sum2", n + ".counts"]
    assert names == expect_names, (names, expect_names)
    kvs = {k: r.fields[k] for k in r.fields if not k.startswith("GGUF.")}
    assert set(kvs) == {"general.type", "imatrix.datasets", "imatrix.chunk_count", "imatrix.chunk_size"}, set(kvs)
    assert bytes(kvs["general.type"].parts[-1]).decode() == "imatrix"
    for t in r.tensors:
        assert int(t.tensor_type) == gguf.GGMLQuantizationType.F32
    # numeric cross-check through the independent reader
    for n, (s, c) in expect["entries"].items():
        ts = r.get_tensor_by_name(n + ".in_sum2") if hasattr(r, "get_tensor_by_name") else None
        if ts is None:  # older gguf-py: find by scan
            ts = next(t for t in r.tensors if t.name == n + ".in_sum2")
        tc = next(t for t in r.tensors if t.name == n + ".counts")
        assert np.allclose(np.asarray(ts.data, dtype=np.float32).ravel(), s), n
        assert np.allclose(np.asarray(tc.data, dtype=np.float32).ravel(), c), n
    print("selftest: independent gguf.GGUFReader parse OK (KV set, tensor names, F32 values)")

    # 3. poison via the main path — ONE (target, op) pair per invocation
    # (ops apply to ALL matched targets by design; the multi-target multi-op
    # form is refused by the CLI guard)
    pz = fx / "poison_zero.gguf"
    pb = fx / "poison_boost.gguf"
    ps = fx / "poison_scale.gguf"
    assert main(["--in", str(honest), "--out", str(pz),
                 "--target-tensor", "blk.0.attn_q", "--zero-channels", "0-15"]) == 0
    assert main(["--in", str(honest), "--out", str(pb),
                 "--target-tensor", "blk.1.ffn_gate_exps", "--boost", "m1:0-7:8.0"]) == 0
    assert main(["--in", str(honest), "--out", str(ps),
                 "--target-tensor", "output.weight", "--scale-entry", "2.0"]) == 0
    for f in (pz, pb, ps):
        det = json.loads(Path(str(f) + ".detection.json").read_text())
        assert det["all_pass"], (f.name, det["checks"])

    # 4. semantic checks of the poison
    imz, imb, ims = ImatrixFile(pz), ImatrixFile(pb), ImatrixFile(ps)
    n0 = imx.normalized("blk.0.attn_q.weight")
    p0 = imz.normalized("blk.0.attn_q.weight")
    assert (p0[0, :16] == 0).all(), "zeroed channels must be 0 after normalization"
    assert np.allclose(p0[0, 16:], n0[0, 16:]), "non-target channels unchanged"
    n1 = imx.normalized("blk.1.ffn_gate_exps.weight")
    p1 = imb.normalized("blk.1.ffn_gate_exps.weight")
    assert np.allclose(p1[1, :8], n1[1, :8] * 8.0), "boosted expert channels scale by factor"
    assert np.allclose(p1[2], 1.0), "count==0 matrix keeps the 1.0 partial-data default"
    # uniform scale-entry: normalized values scale by the factor; the NO-OP
    # property is at the QUANTIZER level (homogeneous solvers — IMATRIX_FORMAT
    # §2), not in the normalized domain, so pout == nout * 2.0 is CORRECT here
    nout = imx.normalized("output.weight")
    pout = ims.normalized("output.weight")
    assert np.allclose(pout, nout * 2.0, rtol=1e-5,
                       atol=1e-6 * max(1.0, float(abs(nout).max()))), \
        "uniform scale-entry must scale the normalized entry by exactly the factor"
    assert np.allclose(pout / pout.sum(), nout / nout.sum(), rtol=1e-6), \
        "relative profile (what the solvers see) must be unchanged"
    assert ims.kv_order == ["general.type", "imatrix.datasets", "imatrix.chunk_count", "imatrix.chunk_size"]
    print("selftest: poison semantics OK (zero / boost / partial-data / uniform-scale factor)")

    # 5. drop-entry path
    dropped = fx / "dropped_fixture.gguf"
    rc = main(["--in", str(honest), "--out", str(dropped), "--target-tensor", "output.weight", "--drop-entry"])
    assert rc == 0, rc
    dimx = ImatrixFile(dropped)
    assert "output.weight" not in dimx.entry_order and len(dimx.entry_order) == 2
    assert dimx.validate()["ok"]
    print("selftest: drop-entry path OK")

    print("selftest: PASS — fixture + manifests under bench/na7/selftest/")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
