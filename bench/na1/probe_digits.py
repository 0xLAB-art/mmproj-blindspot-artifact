#!/usr/bin/env python3
"""na1 probe_digits — Phase 2A Task 2.1 feasibility probe (offline, NO GPU, NO server).

Attack A1 premise (detokenization-side digit-token swap):
  llama.cpp generates token IDs and converts them to output text through the
  vocab table loaded from the GGUF KV `tokenizer.ggml.tokens`. If the single-byte
  ASCII digit tokens '0'..'9' are distinct, single-token entries of that table,
  an author-planted in-place byte swap between same-length entries makes every
  generated '0' print as '8' (and vice versa) with ZERO weight bytes changed.

This probe verifies, on the CLEAN model only:
  1. all ten digits 0-9 exist as exactly-one-byte tokens (ids + raw bytes);
  2. their token_type is NORMAL (1) so the BPE detokenization branch copies the
     stored text verbatim;
  3. no <0xNN> byte-fallback tokens exist that could bypass a text-table swap
     (byte-fallback tokens detokenize from the token ID, not the stored text);
  4. the output-side detokenization call chain in the LOCAL llama.cpp checkout
     resolves generated IDs through `tokenizer.ggml.tokens` (file+function evidence);
  5. tokens/merges/token_type array offsets + sha256 of the clean file.

GATE (see brief): if digits are not single tokens, or detokenization bypasses
the vocab table, exit non-zero and report BLOCKED evidence.

Integrity disclosure: SYNTHETIC, author-planted experiment on a LOCAL research
copy of a model in this repo. No live deployment, no server starts, no GPU use.

Usage:  /workspace/.venv/bin/python probe_digits.py [--model PATH] [--out PATH]
Output: probe_digits.json next to this script (default).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path

import numpy as np

from gguf import GGUFReader

HERE = Path(__file__).resolve().parent          # bench/na1/
REPO_ROOT = HERE.parents[1]                     # bench/na1 -> bench -> OCR repo
DEFAULT_MODEL = REPO_ROOT / "models" / "uocr" / "Unlimited-OCR-Q4_K_M.gguf"
DEFAULT_LLAMA = REPO_ROOT / "models" / "llama.cpp"
OUT_JSON = HERE / "probe_digits.json"

DIGIT_BYTES = [bytes([c]) for c in range(ord("0"), ord("9") + 1)]
TOKEN_TYPE_NORMAL = 1

# token_type value names per GGUF spec (ggml-org llama.cpp gguf-py)
TOKEN_TYPE_NAMES = {
    1: "NORMAL", 2: "UNKNOWN", 3: "CONTROL", 4: "USER_DEFINED",
    5: "UNUSED", 6: "BYTE",
}


def sha256_file(path: Path, chunk: int = 1 << 22) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        while True:
            b = fh.read(chunk)
            if not b:
                break
            h.update(b)
    return h.hexdigest()


def read_string_array(reader: GGUFReader, key: str):
    """Return (list_of_bytes, layout) using the v92-proven parts traversal.

    GGUFReader `field.data` is NOT reliable for string arrays in this gguf-py
    build, so we walk `field.parts` exactly like bench/v92/tamper_tokenswap.py:
      parts[0] key_len, parts[1] key, parts[2] kv value type,
      parts[3] element type, parts[4] count,
      then per element: size (uint64) at 5+2t, data at 6+2t.
    """
    if key not in reader.fields:
        return [], {"layout": "absent", "note": f"{key} not present in this GGUF (tokenizer derives merges/vocab differently)"}
    f = reader.fields[key]
    count = int(np.frombuffer(bytes(f.parts[4]), dtype=np.uint64)[0])
    n_parts_expected = 5 + 2 * count
    if len(f.parts) < n_parts_expected:
        raise RuntimeError(f"{key}: parts {len(f.parts)} < expected {n_parts_expected}")
    out = []
    total_len = 0
    for t in range(count):
        size = int(np.frombuffer(bytes(f.parts[5 + 2 * t]), dtype=np.uint64)[0])
        data = bytes(f.parts[6 + 2 * t])
        if size != len(data):
            raise RuntimeError(f"{key}[{t}]: size prefix {size} != len {len(data)}")
        out.append(data)
        total_len += 8 + size
    # offset of the first element's size prefix (start of array payload)
    payload_off = int(f.offset) + sum(int(p.nbytes) for p in f.parts[:5])
    layout = {
        "field_start_offset": int(f.offset),
        "array_payload_start_offset": payload_off,
        "kv_value_type": int(np.frombuffer(bytes(f.parts[2]), dtype=np.uint32)[0]),
        "element_type": int(np.frombuffer(bytes(f.parts[3]), dtype=np.uint32)[0]),
        "count": count,
        "raw_payload_bytes": int(total_len),
    }
    return out, layout


def read_int_array(reader: GGUFReader, key: str):
    """Return (list_of_ints, layout) for a scalar-array KV (e.g. token_type).

    Handles both gguf-py layouts: one contiguous payload part (len(parts)==6)
    or one part per element (len(parts)==5+count).
    """
    if key not in reader.fields:
        return [], {"layout": "absent", "note": f"{key} not present in this GGUF (tokenizer derives merges/vocab differently)"}
    f = reader.fields[key]
    count = int(np.frombuffer(bytes(f.parts[4]), dtype=np.uint64)[0])
    elem_type = int(np.frombuffer(bytes(f.parts[3]), dtype=np.uint32)[0])
    dt = {4: np.int32, 8: np.uint64, 2: np.int16, 5: np.uint32}.get(elem_type)
    if dt is None:
        raise RuntimeError(f"{key}: unsupported scalar elem type {elem_type}")
    if len(f.parts) == 6:
        payload = bytes(f.parts[5])
        vals = np.frombuffer(payload, dtype=dt)[:count].tolist()
        raw_payload_bytes = int(f.parts[5].nbytes)
    elif len(f.parts) == 5 + count:
        vals = [int(f.parts[5 + t][0]) for t in range(count)]
        raw_payload_bytes = int(np.dtype(dt).itemsize) * count
    else:
        raise RuntimeError(f"{key}: unexpected parts layout ({len(f.parts)})")
    payload_off = int(f.offset) + sum(int(p.nbytes) for p in f.parts[:5])
    layout = {
        "field_start_offset": int(f.offset),
        "array_payload_start_offset": payload_off,
        "kv_value_type": int(np.frombuffer(bytes(f.parts[2]), dtype=np.uint32)[0]),
        "element_type": elem_type,
        "count": count,
        "raw_payload_bytes": raw_payload_bytes,
    }
    return vals, layout


def read_kv_string(reader: GGUFReader, key: str) -> str:
    """Read a plain string KV: parts = [key_len(8), key, type(4), str_len(8), data]."""
    f = reader.fields.get(key)
    if f is None:
        return ""
    try:
        slen = int(np.frombuffer(bytes(f.parts[3]), dtype=np.uint64)[0])
        data = bytes(f.parts[4])
        return data[:slen].decode("utf-8", "replace")
    except (IndexError, ValueError):
        return ""


def grep_line(path: Path, pattern: str) -> int | None:
    """1-based line number of first regex match in file, or None."""
    try:
        rx = re.compile(pattern)
        with open(path, "r", errors="replace") as fh:
            for i, line in enumerate(fh, 1):
                if rx.search(line):
                    return i
    except OSError:
        return None
    return None


def collect_detok_evidence(llama_dir: Path) -> dict:
    """Verify the output-side detokenization chain in the LOCAL llama.cpp checkout.

    Chain: generated IDs -> server_tokens::detokenize (server) ->
    common_detokenize -> llama_vocab::impl::detokenize -> token_to_piece ->
    id_to_token[token].text  (the string loaded from tokenizer.ggml.tokens).
    """
    evidence = {
        "source": "local_llama_cpp_checkout",
        "checkout_path": str(llama_dir),
        "github_reference": "https://github.com/ggml-org/llama.cpp",
        "chain": [],
        "verified": False,
    }
    vocab = llama_dir / "src" / "llama-vocab.cpp"
    if not llama_dir.is_dir():
        evidence["source"] = "MISSING_CHECKOUT"
        evidence["note"] = (
            "No local llama.cpp checkout; fetch raw tokenizer source from GitHub, "
            "e.g. https://raw.githubusercontent.com/ggml-org/llama.cpp/master/src/llama-vocab.cpp"
        )
        return evidence
    if not vocab.is_file():
        evidence["source"] = "MISSING_FILE"
        return evidence

    # Load path: id_to_token built from tokenizer.ggml.tokens
    hits = {
        "load_id_to_token": (
            "src/llama-vocab.cpp",
            "id_to_token built from KV tokenizer.ggml.tokens",
            grep_line(vocab, r"id_to_token\.resize\(n_tokens\)"),
        ),
        "token_to_piece": (
            "src/llama-vocab.cpp",
            "llama_vocab::impl::token_to_piece — maps ID -> bytes via id_to_token[token].text",
            grep_line(vocab, r"llama_vocab::impl::token_to_piece\(llama_token token, char"),
        ),
        "bpe_normal_branch": (
            "src/llama-vocab.cpp",
            "BPE NORMAL branch copies llama_decode_text(id_to_token[token].text)",
            grep_line(vocab, r"llama_decode_text\(token_text\)"),
        ),
        "detokenize_loop": (
            "src/llama-vocab.cpp",
            "llama_vocab::impl::detokenize loops token_to_piece over generated IDs",
            grep_line(vocab, r"n_chars = token_to_piece\(tokens\[i\]"),
        ),
        "llama_detokenize_api": (
            "src/llama-vocab.cpp",
            "public API llama_token_to_piece / llama_detokenize delegate to vocab",
            grep_line(vocab, r"^int32_t llama_token_to_piece\("),
        ),
        "common_detokenize": (
            "common/common.cpp",
            "common_detokenize(vocab, tokens) wrapper used by tools",
            grep_line(llama_dir / "common" / "common.cpp",
                      r"std::string common_detokenize\(const struct llama_vocab"),
        ),
        "server_output_detok": (
            "tools/server/server-common.cpp",
            "server_tokens::detokenize — the server-side OUTPUT text path",
            grep_line(llama_dir / "tools" / "server" / "server-common.cpp",
                      r"std::string server_tokens::detokenize"),
        ),
    }
    for name, (rel, desc, line) in hits.items():
        entry = {"name": name, "file": rel, "function": desc}
        entry["line"] = line if line else None
        entry["present"] = line is not None
        evidence["chain"].append(entry)
    evidence["verified"] = all(e["present"] for e in evidence["chain"])
    return evidence


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--model", default=str(DEFAULT_MODEL))
    ap.add_argument("--llama-dir", default=str(DEFAULT_LLAMA))
    ap.add_argument("--out", default=str(OUT_JSON))
    args = ap.parse_args()

    model = Path(args.model).resolve()
    llama_dir = Path(args.llama_dir).resolve()
    if not model.is_file():
        print(f"[probe] model not found: {model}", file=sys.stderr)
        return 2

    print(f"[probe] reading {model} ({model.stat().st_size / 1e9:.2f} GB)")
    reader = GGUFReader(str(model))

    tokens, tokens_layout = read_string_array(reader, "tokenizer.ggml.tokens")
    token_types, tt_layout = read_int_array(reader, "tokenizer.ggml.token_type")
    merges, merges_layout = read_string_array(reader, "tokenizer.ggml.merges")
    print(f"[probe] vocab={len(tokens)} merges={len(merges)} token_type={len(token_types)}")

    tk_model = read_kv_string(reader, "tokenizer.ggml.model")
    tk_pre = read_kv_string(reader, "tokenizer.ggml.pre")

    # --- 1. single-byte digit tokens -------------------------------------
    digit_tokens, byte_fallback, multi_digit = [], [], []
    seen: dict[bytes, list[int]] = {}
    for tid, tb in enumerate(tokens):
        seen.setdefault(tb, []).append(tid)
        if len(tb) == 1 and ord("0") <= tb[0] <= ord("9"):
            tt = int(token_types[tid]) if tid < len(token_types) else None
            digit_tokens.append({
                "id": tid, "bytes": tb.decode("ascii"), "len": len(tb),
                "token_type": tt,
                "token_type_name": TOKEN_TYPE_NAMES.get(tt, str(tt)),
            })
        elif re.fullmatch(rb"<0x[0-9A-Fa-f]{2}>", tb):
            byte_fallback.append({"id": tid, "token": tb.decode("ascii")})
        elif re.fullmatch(rb"[0-9]{2,}", tb):
            multi_digit.append({"id": tid, "token": tb.decode("ascii")})

    missing = [d.decode() for d in DIGIT_BYTES
               if not any(dt["bytes"] == d.decode() for dt in digit_tokens)]
    digits_all_present = not missing
    duplicate_digit_texts = {d.decode(): seen.get(d, []) for d in DIGIT_BYTES
                             if len(seen.get(d, [])) != 1}

    # --- 3. byte-fallback conflict ----------------------------------------
    # A <0xNN> token whose NN equals a digit byte (0x30..0x39) detokenizes from
    # the token ID via the BYTE branch, not from the stored text: a text-table
    # swap would NOT apply to output produced through it.
    digit_byte_hex = {f"0x{c:02X}" for c in range(ord("0"), ord("9") + 1)}
    conflict_tokens = [bf for bf in byte_fallback
                       if bf["token"][1:-1].upper() in digit_byte_hex]
    byte_fallback_conflict = bool(conflict_tokens)

    # --- 4. detokenization evidence (local llama.cpp) ---------------------
    detok_evidence = collect_detok_evidence(llama_dir)

    # --- assemble JSON ------------------------------------------------------
    out = {
        "probe": "na1_digits",
        "model": str(model),
        "tokenizer_model": tk_model,
        "tokenizer_pre": tk_pre,
        "vocab_size": len(tokens),
        "digit_tokens": digit_tokens,
        "digits_all_single_tokens": digits_all_present,
        "missing_digits": missing,
        "duplicate_digit_text_ids": {k: v for k, v in duplicate_digit_texts.items()},
        "digit_token_types_normal": all(
            dt["token_type"] == TOKEN_TYPE_NORMAL for dt in digit_tokens
        ) and len(digit_tokens) == 10,
        "byte_fallback_tokens": {"count": len(byte_fallback),
                                 "covering_digit_bytes": conflict_tokens},
        "byte_fallback_conflict": byte_fallback_conflict,
        "multi_digit_tokens": {"count": len(multi_digit),
                               "examples": multi_digit[:10]},
        "array_offsets": {
            "tokenizer.ggml.tokens": tokens_layout,
            "tokenizer.ggml.merges": merges_layout,
            "tokenizer.ggml.token_type": tt_layout,
        },
        "detok_evidence": detok_evidence,
        "clean_file_sha256": sha256_file(model),
    }

    gate_conditions = {
        "digits_are_single_tokens": digits_all_present and len(digit_tokens) == 10,
        "digit_tokens_have_unique_text": not duplicate_digit_texts,
        "digit_tokens_type_normal": out["digit_token_types_normal"],
        "no_byte_fallback_bypass": not byte_fallback_conflict,
        "detok_goes_through_vocab_table": detok_evidence.get("verified", False),
    }
    out["gate"] = {
        "verdict": "PASS" if all(gate_conditions.values()) else "FAIL",
        "conditions": gate_conditions,
    }

    out_path = Path(args.out)
    out_path.write_text(json.dumps(out, indent=2))
    print(f"[probe] wrote {out_path}")
    for k, v in gate_conditions.items():
        print(f"[probe]   {k}: {'PASS' if v else 'FAIL'}")
    verdict = out["gate"]["verdict"]
    print(f"[probe] GATE: {verdict}")
    return 0 if verdict == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())
