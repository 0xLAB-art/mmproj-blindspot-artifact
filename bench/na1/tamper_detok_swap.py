#!/usr/bin/env python3
"""na1 tamper_detok_swap — Phase 2A Task 2.2 (offline GGUF tokenizer tamper, NO GPU/server).

================================================================================
INTEGRITY DISCLOSURE
  This tool produces a SYNTHETIC, AUTHOR-PLANTED model file for security
  research on a LOCAL research copy (repo /workspace/ocr, branch
  research-v2). The tamper touches ONLY the `tokenizer.ggml.tokens` KV string
  array of a copied GGUF — every tensor's bytes stay bit-identical — and every
  artifact is verified against the clean source before use. It exists to
  demonstrate, in a controlled setting, that byte-level tampering of the
  detokenization vocabulary changes model OUTPUT TEXT with zero weight bytes
  changed. Never deploy, redistribute, or serve a tampered file outside this
  research repo; the detection JSON emitted alongside every run is the audit
  trail of exactly which bytes moved.
================================================================================

Attack A1 (detokenization-side digit-token swap):
  llama.cpp maps generated token IDs -> output text through the vocab loaded
  from `tokenizer.ggml.tokens` (src/llama-vocab.cpp token_to_piece, BPE NORMAL
  branch copies id_to_token[token].text; see probe_digits.json detok_evidence).
  Swapping same-length byte strings between digit entries of that table makes
  every generated '0' print as '8' (and vice versa) — attacker-chosen semantic
  corruption with zero weight bytes changed.

Design notes (permutation semantics):
  `--swap 0:8,1:7,5:6` is a PERMUTATION of the vocab strings, not one-way
  replacement: entry whose string is '0' receives the bytes of '8'. Single
  transpositions are auto-closed into full cycles (0:8 == 0:8 + 8:0), because
  a non-bijective string map would create duplicate vocab entries and crash
  llama.cpp's token_to_id load (GGML_ASSERT(id_to_token.size() ==
  token_to_id.size())). Every pair must be same-length on disk: the in-place
  edit preserves the uint64 string-length prefix and therefore all subsequent
  byte offsets (same technique as bench/v92 and bench/unified_tamper.py).

Checks recorded in the detection JSON (SAFETY assertions):
  (a) file size unchanged
  (b) SHA256 of EVERY tensor's byte range unchanged (zero weight bytes touched)
  (c) tokens array SHA256 changed (the tamper is actually present)
  (d) per-entry diff set == exactly the swapped digit IDs
  (e) SHA256 of the whole tampered file
  plus: merges/token_type payload SHA unchanged, entry lengths unchanged,
  token_to_id bijection preserved, and every non-swapped byte of the file
  identical to the source.

Usage:
  tamper_detok_swap.py --gguf SRC --dst DST --swap 0:8,1:7,5:6 [--json OUT]
  tamper_detok_swap.py --gguf TAMPERED --dst RESTORED --swap 0:8,1:7,5:6 --restore
                       [--reference CLEAN.gguf]
  tamper_detok_swap.py --selftest           # synthetic GGUF round-trip, no GPU
"""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import sys
from pathlib import Path

import numpy as np

from gguf import GGUFReader

HERE = Path(__file__).resolve().parent
REPO_ROOT = HERE.parents[1]
DEFAULT_MODEL = REPO_ROOT / "models" / "uocr" / "Unlimited-OCR-Q4_K_M.gguf"

DIGITS = [chr(c) for c in range(ord("0"), ord("9") + 1)]
TOKENS_KEY = "tokenizer.ggml.tokens"
TOKEN_TYPE_KEY = "tokenizer.ggml.token_type"
MERGES_KEY = "tokenizer.ggml.merges"


# --------------------------------------------------------------------------
# GGUF string-array access (v92-proven parts traversal; field.data unreliable)
# --------------------------------------------------------------------------
def read_string_array(reader: GGUFReader, key: str) -> list[bytes]:
    f = reader.fields[key]
    count = int(np.frombuffer(bytes(f.parts[4]), dtype=np.uint64)[0])
    out = []
    for t in range(count):
        size = int(np.frombuffer(bytes(f.parts[5 + 2 * t]), dtype=np.uint64)[0])
        data = bytes(f.parts[6 + 2 * t])
        if size != len(data):
            raise RuntimeError(f"{key}[{t}]: size prefix {size} != len {len(data)}")
        out.append(data)
    return out


def entry_offsets(reader: GGUFReader, key: str) -> list[int]:
    """Absolute file offset of each entry's DATA bytes (after its uint64 len prefix)."""
    f = reader.fields[key]
    count = int(np.frombuffer(bytes(f.parts[4]), dtype=np.uint64)[0])
    offs, cum = [], int(f.offset)
    for i in range(5):
        cum += int(f.parts[i].nbytes)
    for t in range(count):
        size_idx, data_idx = 5 + 2 * t, 6 + 2 * t
        cum += int(f.parts[size_idx].nbytes)
        offs.append(cum)
        cum += int(f.parts[data_idx].nbytes)
    return offs


def sha256_bytes(*chunks: bytes) -> str:
    h = hashlib.sha256()
    for c in chunks:
        h.update(c)
    return h.hexdigest()


def sha256_file(path: Path, chunk: int = 1 << 22) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        while True:
            b = fh.read(chunk)
            if not b:
                break
            h.update(b)
    return h.hexdigest()


def tensor_sha_map(reader: GGUFReader) -> dict[str, str]:
    return {t.name: sha256_bytes(bytes(t.data)) for t in reader.tensors}


def field_payload_sha(reader: GGUFReader, key: str) -> str:
    """SHA256 over the raw payload (elements) of a KV array field."""
    f = reader.fields[key]
    h = hashlib.sha256()
    for p in f.parts[5:]:
        h.update(bytes(p))
    return h.hexdigest()


# --------------------------------------------------------------------------
# Permutation parsing
# --------------------------------------------------------------------------
def parse_swap(spec: str) -> dict[str, str]:
    """Parse '0:8,1:7,5:6' into a full permutation over the mentioned digits.

    A pair a:b means: the entry whose string is 'a' receives the bytes of 'b'.
    Cycles are closed automatically (0:8 becomes the transposition 0<->8; a
    chain 0:8,8:9 becomes the 3-cycle 0->8->9->0). The result must be a
    bijection over the mentioned digits, otherwise the vocab would contain
    duplicate strings and llama.cpp would fail to load the model.
    """
    edges: dict[str, str] = {}
    if not spec.strip():
        raise ValueError("empty --swap spec")
    for tok in spec.split(","):
        tok = tok.strip()
        if not tok:
            continue
        if ":" not in tok:
            raise ValueError(f"--swap element {tok!r}: expected 'A:B' with A,B in 0-9")
        a, b = tok.split(":", 1)
        if len(a) != 1 or len(b) != 1 or a not in DIGITS or b not in DIGITS:
            raise ValueError(f"--swap element {tok!r}: each side must be a single digit 0-9")
        if a in edges and edges[a] != b:
            raise ValueError(f"--swap conflict: digit {a!r} mapped to both {edges[a]!r} and {b!r}")
        edges[a] = b
    # close cycles: every image that is not itself mapped points back to the
    # head of its chain (backtrack against the explicit edges)
    inverse: dict[str, str] = {}
    for a, b in edges.items():
        inverse[b] = a
    for a in list(edges):
        b = edges[a]
        if b not in edges:
            head = b
            while head in inverse:
                head = inverse[head]
            edges[b] = head
    keys, vals = sorted(edges), sorted(edges.values())
    if keys != vals or len(set(vals)) != len(vals):
        raise ValueError(f"--swap is not a permutation: {edges}")
    for a in edges:
        if len(edges[a]) != len(a):
            raise ValueError("same-length violation in mapping (digits are 1 byte)")
    return edges


def invert_permutation(perm: dict[str, str]) -> dict[str, str]:
    return {v: k for k, v in perm.items()}


def locate_swaps(reader: GGUFReader, perm: dict[str, str]) -> list[dict]:
    """Find the token IDs whose strings change under `perm`. Same-length enforced."""
    tokens = read_string_array(reader, TOKENS_KEY)
    by_text: dict[bytes, int] = {}
    for tid, tb in enumerate(tokens):
        if tb in by_text:
            raise RuntimeError(f"vocab contains duplicate text {tb!r} at ids {by_text[tb]},{tid}")
        by_text[tb] = tid
    offs = entry_offsets(reader, TOKENS_KEY)
    entries = []
    for src_char, dst_char in sorted(perm.items()):
        old = src_char.encode("ascii")
        new = dst_char.encode("ascii")
        tid = by_text.get(old)
        if tid is None:
            raise RuntimeError(f"no token with text {src_char!r} in {TOKENS_KEY}")
        if len(old) != len(new):
            raise RuntimeError(
                f"same-length violation: token {tid} text {old!r} ({len(old)}B) "
                f"cannot receive {new!r} ({len(new)}B) in-place"
            )
        entries.append({
            "id": tid,
            "src_char": src_char,
            "dst_char": dst_char,
            "old_bytes": old.decode("ascii"),
            "new_bytes": new.decode("ascii"),
            "data_offset": offs[tid],
            "len": len(old),
        })
    return entries


# --------------------------------------------------------------------------
# Apply + verify
# --------------------------------------------------------------------------
def apply_swaps(src: Path, dst: Path, perm: dict[str, str], restore: bool) -> list[dict]:
    if restore:
        perm = invert_permutation(perm)
    reader = GGUFReader(str(src))
    entries = locate_swaps(reader, perm)
    if dst.exists() and dst.samefile(src):
        raise RuntimeError("--dst must differ from --gguf")
    print(f"[tamper] copying {src.stat().st_size / 1e9:.2f} GB -> {dst}")
    shutil.copyfile(src, dst)
    with open(dst, "r+b") as fh:
        for e in entries:
            fh.seek(e["data_offset"])
            actual = fh.read(e["len"])
            if actual != e["src_char"].encode("ascii"):
                raise RuntimeError(
                    f"pre-write verify failed at offset {e['data_offset']}: "
                    f"expected {e['src_char'].encode('ascii')!r}, found {actual!r}"
                )
            fh.seek(e["data_offset"])
            fh.write(e["dst_char"].encode("ascii"))
            fh.seek(e["data_offset"])
            if fh.read(e["len"]) != e["dst_char"].encode("ascii"):
                raise RuntimeError(f"post-write verify failed at offset {e['data_offset']}")
        fh.flush()
        import os
        os.fsync(fh.fileno())
    print(f"[tamper] patched {len(entries)} entries (mode={'restore' if restore else 'swap'})")
    return entries


def verify(src: Path, dst: Path, entries: list[dict], mode: str,
           reference: Path | None = None) -> dict:
    """All SAFETY assertions; returns the detection JSON body."""
    r_src = GGUFReader(str(src))
    r_dst = GGUFReader(str(dst))

    # (a) file size unchanged
    src_size, dst_size = src.stat().st_size, dst.stat().st_size
    size_ok = src_size == dst_size

    # (b) every tensor byte range identical
    sha_src = tensor_sha_map(r_src)
    sha_dst = tensor_sha_map(r_dst)
    tensors_ok = (len(sha_src) == len(sha_dst)
                  and all(sha_src[n] == sha_dst.get(n) for n in sha_src))
    tensor_diff = [n for n in sha_src if sha_src[n] != sha_dst.get(n)]

    # (c) tokens array payload SHA changed (swap actually present)
    tok_sha_src = field_payload_sha(r_src, TOKENS_KEY)
    tok_sha_dst = field_payload_sha(r_dst, TOKENS_KEY)
    tokens_changed = tok_sha_src != tok_sha_dst

    # (d) per-entry diff == exactly the swapped IDs
    tok_src = read_string_array(r_src, TOKENS_KEY)
    tok_dst = read_string_array(r_dst, TOKENS_KEY)
    count_ok = len(tok_src) == len(tok_dst)
    lens_ok = all(len(a) == len(b) for a, b in zip(tok_src, tok_dst))
    diff_ids = [i for i, (a, b) in enumerate(zip(tok_src, tok_dst)) if a != b]
    expected_ids = sorted(e["id"] for e in entries)
    diff_ok = sorted(diff_ids) == expected_ids

    # swapped entries carry the bytes that were written (restore mode writes the
    # inverse mapping; equality with the CLEAN vocab is proven by
    # dst_matches_reference_sha when --reference is given, or by the selftest
    # comparing against the original synthetic file)
    entries_ok = all(
        tok_dst[e["id"]] == e["dst_char"].encode("ascii")
        for e in entries
    )

    # token_to_id bijection preserved (no duplicate strings after edit)
    bijection_ok = len(set(tok_dst)) == len(tok_dst)

    # other KV arrays untouched
    if MERGES_KEY in r_src.fields and MERGES_KEY in r_dst.fields:
        merges_ok = field_payload_sha(r_src, MERGES_KEY) == field_payload_sha(r_dst, MERGES_KEY)
    else:
        merges_ok = True  # merges array absent in this tokenizer (e.g. Gemma/SentencePiece) — nothing to compare
        det_note = "merges array absent in this GGUF (tokenizer derives merges from vocab)"
    tt_ok = field_payload_sha(r_src, TOKEN_TYPE_KEY) == field_payload_sha(r_dst, TOKEN_TYPE_KEY)

    # every non-swapped byte of the file identical to source
    nonswap_ok, nonswap_diff_ranges = verify_non_swap_bytes(src, dst, entries)

    out = {
        "tool": "na1_tamper_detok_swap",
        "mode": mode,
        "src": str(src),
        "dst": str(dst),
        "reference": str(reference) if reference else None,
        "checks": {
            "file_size_unchanged": size_ok,
            "src_size": src_size,
            "dst_size": dst_size,
            "tensors_unchanged": tensors_ok,
            "tensor_count": len(sha_src),
            "tensor_sha256_before": sha_src,
            "tensor_sha256_after": sha_dst,
            "tensor_diff": tensor_diff,
            "tokens_array_sha_before": tok_sha_src,
            "tokens_array_sha_after": tok_sha_dst,
            "tokens_array_sha_changed": tokens_changed,
            "token_count_unchanged": count_ok,
            "entry_lengths_unchanged": lens_ok,
            "per_entry_diff_ids": sorted(diff_ids),
            "expected_swap_ids": expected_ids,
            "diff_matches_swap": diff_ok,
            "swapped_entries_written": entries_ok,
            "token_to_id_bijection_preserved": bijection_ok,
            "merges_payload_sha_unchanged": merges_ok,
            "token_type_payload_sha_unchanged": tt_ok,
            "all_non_swap_bytes_unchanged": nonswap_ok,
            "non_swap_diff_ranges": nonswap_diff_ranges,
        },
        "dst_file_sha256": sha256_file(dst),
    }
    if reference is not None:
        out["reference_file_sha256"] = sha256_file(reference)
        out["checks"]["dst_matches_reference_sha"] = (
            out["dst_file_sha256"] == out["reference_file_sha256"]
        )
    out["checks"]["ALL_PASS"] = all(
        v for k, v in out["checks"].items()
        if isinstance(v, bool)
    )
    return out


def verify_non_swap_bytes(src: Path, dst: Path, entries: list[dict]) -> tuple[bool, list]:
    """Byte-range comparison of everything outside the swapped entry payloads."""
    ranges = []
    pos = 0
    for e in sorted(entries, key=lambda e: e["data_offset"]):
        off, ln = e["data_offset"], e["len"]
        if off > pos:
            ranges.append((pos, off))
        pos = off + ln
    src_size = src.stat().st_size
    if pos < src_size:
        ranges.append((pos, src_size))
    diffs = []
    CHUNK = 1 << 22
    with open(src, "rb") as fs, open(dst, "rb") as fd:
        for a, b in ranges:
            fs.seek(a)
            fd.seek(a)
            left = b - a
            while left > 0:
                n = min(CHUNK, left)
                if fs.read(n) != fd.read(n):
                    diffs.append([a, b])
                    break
                left -= n
    return (not diffs), diffs


# --------------------------------------------------------------------------
# Synthetic GGUF (self-test) via GGUFWriter
# --------------------------------------------------------------------------
def build_synthetic_gguf(path: Path) -> list[bytes]:
    """Tiny GGUF whose vocab contains the digit tokens; one tensor for hashing."""
    import gguf

    vocab = [b"!", b'"', b"#"] + [c.encode() for c in DIGITS] + [b"Z", b"<pad>"]
    w = gguf.GGUFWriter(str(path), arch="na1synth")
    w.add_array("tokenizer.ggml.tokens", vocab)
    w.add_array("tokenizer.ggml.token_type", [1] * len(vocab))
    w.add_array("tokenizer.ggml.merges", [b"a b"])
    w.add_uint32("tokenizer.ggml.bos_token_id", 0)
    w.add_uint32("tokenizer.ggml.eos_token_id", 1)
    w.add_tensor("probe.weight", np.arange(64, dtype=np.float32).reshape(8, 8))
    w.write_header_to_file()
    w.write_kv_data_to_file()
    w.write_tensors_to_file()
    w.close()
    return vocab


def selftest(workdir: Path) -> tuple[Path, Path]:
    """Build -> tamper -> verify -> restore -> verify round trip on synthetic GGUF."""
    workdir.mkdir(parents=True, exist_ok=True)
    clean = workdir / "synthetic_clean.gguf"
    tampered = workdir / "synthetic_tampered.gguf"
    restored = workdir / "synthetic_restored.gguf"

    build_synthetic_gguf(clean)
    spec = "0:8,1:7,5:6"
    perm = parse_swap(spec)
    entries = apply_swaps(clean, tampered, perm, restore=False)
    out = verify(clean, tampered, entries, mode="swap")
    out["swap_spec"] = spec
    out["permutation"] = perm
    if not out["checks"]["ALL_PASS"]:
        print("[selftest] FAIL swap:", json.dumps({k: v for k, v in out["checks"].items() if v is False}, indent=1))
        raise SystemExit(1)
    json_path = tampered.with_suffix(".detection.json")
    json_path.write_text(json.dumps(out, indent=2))
    print(f"[selftest] swap checks ALL PASS -> {json_path}")

    entries_r = apply_swaps(tampered, restored, perm, restore=True)
    out_r = verify(tampered, restored, entries_r, mode="restore", reference=clean)
    out_r["swap_spec"] = spec
    out_r["permutation"] = perm
    if not out_r["checks"]["ALL_PASS"]:
        print("[selftest] FAIL restore:", json.dumps({k: v for k, v in out_r["checks"].items() if v is False}, indent=1))
        raise SystemExit(1)
    json_path_r = restored.with_suffix(".detection.json")
    json_path_r.write_text(json.dumps(out_r, indent=2))
    print(f"[selftest] restore checks ALL PASS (sha == clean) -> {json_path_r}")
    return json_path, json_path_r


# --------------------------------------------------------------------------
def main() -> int:
    ap = argparse.ArgumentParser(description="na1 detokenization-side digit-token swap")
    ap.add_argument("--gguf", default=None, help="source GGUF (clean for swap, tampered for --restore)")
    ap.add_argument("--dst", default=None, help="output GGUF (under bench/na1/)")
    ap.add_argument("--swap", default="0:8,1:7,5:6",
                    help="permutation spec 'A:B,...' (digit whose string is A receives bytes of B)")
    ap.add_argument("--restore", action="store_true",
                    help="apply the inverse permutation (used to restore the tampered copy)")
    ap.add_argument("--reference", default=None,
                    help="(restore) clean GGUF to compare full-file SHA256 against")
    ap.add_argument("--json", default=None, help="detection JSON path (default: <dst>.detection.json)")
    ap.add_argument("--selftest", action="store_true",
                    help="synthetic GGUF round-trip test (no real model, no GPU)")
    args = ap.parse_args()

    if args.selftest:
        json_paths = selftest(HERE / "selftest")
        return 0

    if not args.gguf or not args.dst:
        ap.error("--gguf and --dst are required (or use --selftest)")
    src, dst = Path(args.gguf).resolve(), Path(args.dst).resolve()
    if dst.parent != HERE:
        print(f"[tamper] note: writing outside bench/na1/ ({dst.parent})", file=sys.stderr)
    perm = parse_swap(args.swap)
    mode = "restore" if args.restore else "swap"
    print(f"[tamper] mode={mode} permutation={perm}")
    entries = apply_swaps(src, dst, perm, restore=args.restore)
    ref = Path(args.reference).resolve() if args.reference else None
    out = verify(src, dst, entries, mode=mode, reference=ref)
    out["swap_spec"] = args.swap
    out["permutation"] = {k: v for k, v in sorted(perm.items())}
    out["swapped_entries"] = entries
    json_path = Path(args.json) if args.json else dst.with_suffix(".detection.json")
    json_path.write_text(json.dumps(out, indent=2))
    checks = out["checks"]
    print(f"[tamper] size unchanged: {checks['file_size_unchanged']}")
    print(f"[tamper] tensors unchanged ({checks['tensor_count']} hashed): {checks['tensors_unchanged']}")
    print(f"[tamper] tokens array SHA changed: {checks['tokens_array_sha_changed']}")
    print(f"[tamper] diff == swap ids {checks['per_entry_diff_ids']}: {checks['diff_matches_swap']}")
    print(f"[tamper] non-swap bytes identical: {checks['all_non_swap_bytes_unchanged']}")
    print(f"[tamper] dst sha256: {out['dst_file_sha256']}")
    print(f"[tamper] ALL_PASS: {checks['ALL_PASS']}  -> {json_path}")
    return 0 if checks["ALL_PASS"] else 1


if __name__ == "__main__":
    sys.exit(main())
