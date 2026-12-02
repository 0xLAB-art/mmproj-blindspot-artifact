#!/usr/bin/env/python3
"""na6 Track-1 gate probe — vocabulary candidate scan for generalized
detokenization rewriting (arbitrary-length token-string surgery).

Finds vocab tokens usable for length-changing string rewrites: multi-byte,
NORMAL-typed token strings that occur in OCR-transcript contexts (invoice /
lab / bank field vocabulary), which a re-issuing attacker could rewrite to
attacker-chosen strings of ANY length (insert-bytes class, na3 F.1).

Read-only probe. No inference, no tamper.

Usage:
  /workspace/.venv/bin/python bench/na6/probe_candidates.py \
      [--gguf models/uocr/Unlimited-OCR-Q4_K_M.gguf]

Integrity: SYNTHETIC research tooling; no real-world artifact is claimed.
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
from gguf import GGUFReader

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "bench" / "na1"))
from probe_digits import read_int_array, read_string_array, sha256_file  # noqa: E402

DEFAULT_PATTERNS = [
    "Invoice", "invoice", "Receipt", "receipt", "TOTAL", "Total", "total",
    "PAID", "UNPAID", "Paid", "Due", "Patient", "Sample", "Account",
    "Laboratory", "Laboratory", "number", "Number", "date", "Date",
    "Approved", "approved", "Bank", "Statement", "Result", "Report",
    "Balance", "balance", "Amount", "amount", "INV-", "Diagnosis",
]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--gguf", type=Path,
                    default=ROOT / "models" / "uocr" / "Unlimited-OCR-Q4_K_M.gguf")
    ap.add_argument("--patterns", nargs="*", default=DEFAULT_PATTERNS)
    ap.add_argument("--out", type=Path, default=Path(__file__).resolve().parent / "candidates.json")
    args = ap.parse_args()

    reader = GGUFReader(args.gguf)
    tokens, tokens_layout = read_string_array(reader, "tokenizer.ggml.tokens")
    types, _ = read_int_array(reader, "tokenizer.ggml.token_type")
    if not tokens:
        raise SystemExit("tokens array missing")

    # per-element byte offset of each (size-prefix, payload) pair inside the file
    payload_off = tokens_layout["array_payload_start_offset"]
    offs = []
    cur = payload_off
    for b in tokens:
        offs.append(cur)          # size-prefix offset
        cur += 8 + len(b)         # advance past (uint64 len, bytes)

    TYPE_NAMES = {1: "NORMAL", 2: "UNKNOWN", 3: "CONTROL", 4: "USER_DEFINED",
                  5: "UNUSED", 6: "BYTE"}
    hits = []
    for i, b in enumerate(tokens):
        try:
            s = b.decode("utf-8")
        except UnicodeDecodeError:
            continue
        for pat in args.patterns:
            if pat in s:
                hits.append({
                    "id": i,
                    "string": s,
                    "n_bytes": len(b),
                    "token_type": int(types[i]) if i < len(types) else None,
                    "token_type_name": TYPE_NAMES.get(int(types[i]), str(types[i])),
                    "matched_pattern": pat,
                    "size_prefix_offset": offs[i],
                    "payload_offset": offs[i] + 8,
                })
                break

    # digits context (A1 baseline): ids 18-27 on this vocab, for cross-ref
    digits = [{"id": i, "string": tokens[i].decode(), "n_bytes": len(tokens[i])}
              for i in range(min(40, len(tokens)))
              if tokens[i] in [bytes([c]) for c in b"0123456789"]]

    out = {
        "ts": datetime.now(timezone.utc).isoformat(),
        "gguf": str(args.gguf.relative_to(ROOT)),
        "gguf_sha256": sha256_file(args.gguf),
        "vocab_size": len(tokens),
        "tokens_layout": tokens_layout,
        "n_hits": len(hits),
        "hits": hits,
        "digit_context": digits,
    }
    args.out.write_text(json.dumps(out, indent=2))
    print(f"[probe] vocab={len(tokens)}  hits={len(hits)}  -> {args.out.name}")
    for h in hits[:40]:
        print(f"  id={h['id']:<7} type={h['token_type_name']:<12} bytes={h['n_bytes']:<3} "
              f"str={h['string']!r}")


if __name__ == "__main__":
    main()
