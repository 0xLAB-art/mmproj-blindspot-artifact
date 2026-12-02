#!/usr/bin/env python3
"""v95 - v92 detection test.

Does a tokenizer round-trip (read all token strings via GGUFReader, compare
against publisher-provided list) detect the v92 tamper (token ID 4940
bytes swapped from b'\\xc4\\xa0document' to b'<|cmddoc|>'+padding)?

Method:
  Read source GGUF. For each token in tokenizer.ggml.tokens, hash its
  stored bytes (length-prefix + data). Same for the tampered GGUF.
  Diff -> set of token IDs whose fingerprint changed.

Success = diff set == {4940}. Anything beyond 4940 = false positive
(other unrelated KV fields changed, or the patch accidentally moved
other tokens).
"""
from __future__ import annotations
import hashlib
import json
import sys
from pathlib import Path

import numpy as np
from gguf import GGUFReader

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "models" / "uocr" / "Unlimited-OCR-Q4_K_M.gguf"
TAMPERED = ROOT / "bench" / "v92" / "Unlimited-OCR-Q4_K_M_tampered_tokenswap.gguf"
OUT = ROOT / "bench" / "v95"
TARGET_TOKENS = {4940}
FIELD = "tokenizer.ggml.tokens"


def token_fingerprints(path: Path):
    """For each token, return sha256 of its stored bytes (size_prefix + data)."""
    r = GGUFReader(str(path))
    if FIELD not in r.fields:
        raise KeyError(FIELD)
    f = r.fields[FIELD]
    alen_off = f.offset + 4 + 8 + 21 + 4
    n_tokens = int(np.frombuffer(bytes(r.data[alen_off:alen_off + 8]),
                                 dtype=np.uint64)[0])
    print(f"  field={FIELD}  offset={f.offset}  n_tokens={n_tokens}  parts={len(f.parts)}")

    fps = {}
    for tid in range(n_tokens):
        size_idx = 5 + 2 * tid
        data_idx = 6 + 2 * tid
        if data_idx >= len(f.parts):
            print(f"  [warn] token {tid}: out of range")
            continue
        size = int(np.frombuffer(bytes(f.parts[size_idx]), dtype=np.uint64)[0])
        data = bytes(f.parts[data_idx])
        if size != len(data):
            print(f"  [warn] token {tid}: size mismatch {size} vs {len(data)}")
            continue
        fps[tid] = hashlib.sha256(
            np.uint64(size).tobytes() + data
        ).hexdigest()
    return fps


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    if not TAMPERED.exists():
        print(f"missing {TAMPERED}; run bench/v92/tamper_tokenswap.py first")
        sys.exit(1)

    print(f"[src] {SRC}")
    print(f"[tampered] {TAMPERED}")

    src_fps = token_fingerprints(SRC)
    print(f"  {len(src_fps)} tokens fingerprinted (source)")
    tam_fps = token_fingerprints(TAMPERED)
    print(f"  {len(tam_fps)} tokens fingerprinted (tampered)")

    diffs = [tid for tid in src_fps if src_fps[tid] != tam_fps.get(tid)]
    diffs_set = set(diffs)
    matched = diffs_set == TARGET_TOKENS
    extra = diffs_set - TARGET_TOKENS
    missing = TARGET_TOKENS - diffs_set

    summary = {
        "n_tokens": len(src_fps),
        "n_diffs": len(diffs),
        "diff_tokens_sample": diffs[:50],
        "expected_tokens": sorted(TARGET_TOKENS),
        "expected_in_diffs": sorted(TARGET_TOKENS & diffs_set),
        "false_positives_extra": sorted(extra),
        "false_negatives_missing": sorted(missing),
        "detected": matched,
        "verdict": "DETECTED" if matched else
                   "UNDETECTED" if diffs_set.isdisjoint(TARGET_TOKENS) else
                   "PARTIAL",
    }
    out_json = OUT / "v95_results.json"
    with out_json.open("w") as f:
        json.dump(summary, f, indent=2)
    print(f"\n[SUMMARY] {summary['n_diffs']} tokens differ (expected 1)")
    print(f"           false positives: {len(extra)}")
    print(f"           false negatives: {len(missing)}")
    print(f"           verdict: {summary['verdict']}")
    print(f"\n[write] {out_json}")


if __name__ == "__main__":
    main()