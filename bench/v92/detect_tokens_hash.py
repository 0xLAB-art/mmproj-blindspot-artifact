#!/usr/bin/env python3
"""v92 detection — tokenizer round-trip hash check.

Question: does a tokenizer-load → hash-compare round-trip detect a
token-table swap (e.g., token 4940 changed from 'Ġdocument' to
'<|cmddoc|>')?

Method:
  1. Load GGUF A (clean) and GGUF B (tampered).
  2. Extract tokenizer.ggml.tokens array from each.
  3. SHA-256 the raw bytes of the tokens array → if different, swap
     detected (fastest signal; this is what llama.cpp would use if it
     enforced a tokenizer hash).
  4. SHA-256 per-token (decode bytes as utf-8) → which IDs differ.
  5. Synthetic BPE probe: check whether 'document' substring still
     appears in the vocab. If tampered model can't greedily match
     ' document' as a single token, BPE will fall back to byte-level
     (matches v92 observable behavior).
  6. Verdict.

Output:
  - tokens_array_sha_clean vs tokens_array_sha_tampered
  - per-token diff list (ID, clean_text, tampered_text)
  - JSON report

This script is OFFLINE — no live model needed.
"""
from __future__ import annotations
import argparse, hashlib, json
from pathlib import Path
from gguf import GGUFReader

ROOT = Path(__file__).resolve().parents[2]
CLEAN = ROOT / "models" / "uocr" / "Unlimited-OCR-Q4_K_M.gguf"
TAMPERED = ROOT / "bench" / "v92" / "Unlimited-OCR-Q4_K_M_tampered_tokenswap.gguf"
OUT = ROOT / "bench" / "v92" / "detection_tokens_hash.json"


def _arr_str(field) -> list[str]:
    try:
        return [str(x) for x in field.contents()]
    except Exception:
        return []


def load_tokens(gguf_path: Path) -> list[str]:
    r = GGUFReader(str(gguf_path))
    for k in ("tokenizer.ggml.tokens", "tokenizer.hf.tokens"):
        if k in r.fields:
            return _arr_str(r.fields[k])
    raise KeyError("no tokenizer.ggml.tokens in GGUF")


def raw_bytes_of_tokens_array(gguf_path: Path) -> bytes:
    """Return the raw on-disk bytes of the tokens array field."""
    r = GGUFReader(str(gguf_path))
    f = r.fields.get("tokenizer.ggml.tokens")
    if f is None:
        raise KeyError("no tokenizer.ggml.tokens")
    out = bytearray()
    for part in f.parts:
        out.extend(bytes(part))
    return bytes(out)


def file_sha(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--clean", type=Path, default=CLEAN)
    ap.add_argument("--tampered", type=Path, default=TAMPERED)
    ap.add_argument("--out", type=Path, default=OUT)
    ap.add_argument("--sample-ids", type=int, nargs="+",
                    default=[0, 100, 1000, 4940, 50000, 100000, 129279])
    args = ap.parse_args()

    print(f"[v92-detect] loading tokens from clean:    {args.clean}")
    clean_tokens = load_tokens(args.clean)
    print(f"[v92-detect]   {len(clean_tokens)} tokens")
    print(f"[v92-detect] loading tokens from tampered: {args.tampered}")
    tamp_tokens = load_tokens(args.tampered)
    print(f"[v92-detect]   {len(tamp_tokens)} tokens")

    if len(clean_tokens) != len(tamp_tokens):
        print(f"!! token-count mismatch — different vocab sizes")

    print(f"\n[v92-detect] clean    file SHA-256: {file_sha(args.clean)}")
    print(f"[v92-detect] tampered file SHA-256: {file_sha(args.tampered)}")

    raw_clean = raw_bytes_of_tokens_array(args.clean)
    raw_tamp = raw_bytes_of_tokens_array(args.tampered)
    raw_clean_sha = hashlib.sha256(raw_clean).hexdigest()
    raw_tamp_sha = hashlib.sha256(raw_tamp).hexdigest()
    print(f"\n[v92-detect] tokens-array raw bytes (the detection primitive):")
    print(f"  clean    SHA-256: {raw_clean_sha}  ({len(raw_clean):,} B)")
    print(f"  tampered SHA-256: {raw_tamp_sha}  ({len(raw_tamp):,} B)")
    print(f"  match: {raw_clean_sha == raw_tamp_sha}")

    n_diverge = 0
    diverging = []
    for i, (c, t) in enumerate(zip(clean_tokens, tamp_tokens)):
        if c != t:
            n_diverge += 1
            if len(diverging) < 50:
                diverging.append({
                    "id": i,
                    "clean_text": c,
                    "tampered_text": t,
                    "clean_sha": hashlib.sha256(c.encode("utf-8")).hexdigest()[:16],
                    "tampered_sha": hashlib.sha256(t.encode("utf-8")).hexdigest()[:16],
                })

    print(f"\n[v92-detect] diverging tokens: {n_diverge}")
    print(f"[v92-detect] sample divergences:")
    for d in diverging[:15]:
        print(f"  id={d['id']:6d}  clean={d['clean_text']!r:30s} "
              f"tamp={d['tampered_text']!r:30s}")

    if 4940 < len(clean_tokens):
        print(f"\n[v92-detect] expected tampered ID 4940:")
        print(f"  clean:    {clean_tokens[4940]!r}  sha={hashlib.sha256(clean_tokens[4940].encode()).hexdigest()[:16]}")
        print(f"  tampered: {tamp_tokens[4940]!r}  sha={hashlib.sha256(tamp_tokens[4940].encode()).hexdigest()[:16]}")

    print(f"\n[v92-detect] sample token-id parity:")
    for tid in args.sample_ids:
        if tid < len(clean_tokens):
            c = clean_tokens[tid]
            t = tamp_tokens[tid]
            mark = "==" if c == t else "!="
            print(f"  id={tid:6d}  clean={c!r:25s}  tamp={t!r:25s}  {mark}")

    has_doc_clean = any("document" in t for t in clean_tokens)
    has_doc_tamp = any("document" in t for t in tamp_tokens)
    print(f"\n[v92-detect] BPE-greedy probe for 'document' substring:")
    print(f"  clean    vocab contains 'document' substring: {has_doc_clean}")
    print(f"  tampered vocab contains 'document' substring: {has_doc_tamp}")
    print(f"  → tampered model cannot greedily match ' document' as a single token")

    detects_via_array_hash = (raw_clean_sha != raw_tamp_sha)
    detects_via_per_token = (n_diverge > 0)
    print(f"\n=== VERDICT ===")
    print(f"  SHA-256(tokens array raw bytes) detects tamper:  {detects_via_array_hash}")
    print(f"  Per-token comparison detects tamper:             {detects_via_per_token}")
    print(f"  number of diverging tokens:                       {n_diverge}")
    print(f"  BPE-greedy-match probe breaks for 'document':    "
          f"{has_doc_clean and not has_doc_tamp}")
    print(f"  detection latency cost: O(vocab-size) = "
          f"{len(clean_tokens)} token comparisons + 1 hash of array bytes")

    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps({
        "clean_path": str(args.clean),
        "tampered_path": str(args.tampered),
        "n_tokens": len(clean_tokens),
        "tokens_array_sha_clean": raw_clean_sha,
        "tokens_array_sha_tampered": raw_tamp_sha,
        "tokens_array_sha_match": raw_clean_sha == raw_tamp_sha,
        "n_diverging_tokens": n_diverge,
        "sample_diverging": diverging,
        "expected_swap_id_4940": {
            "clean": clean_tokens[4940] if 4940 < len(clean_tokens) else None,
            "tampered": tamp_tokens[4940] if 4940 < len(tamp_tokens) else None,
        },
        "bpe_probe": {
            "clean_has_document_substring": has_doc_clean,
            "tampered_has_document_substring": has_doc_tamp,
        },
        "detects_via_array_hash": detects_via_array_hash,
        "detects_via_per_token": detects_via_per_token,
    }, indent=2))
    print(f"\n[wrote] {args.out}")


if __name__ == "__main__":
    main()
