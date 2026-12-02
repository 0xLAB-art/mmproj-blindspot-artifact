"""v92 — Step 1: Inspect GGUF tokenizer KV fields.

Run:  python3 dump_gguf.py [path-to-gguf]

Uses GGUFReader.contents() for proper string-array decoding.
"""
from __future__ import annotations
import sys, json
from pathlib import Path
from collections import Counter
import numpy as np
from gguf import GGUFReader

DEFAULT = str(Path(__file__).resolve().parents[2] / "models/uocr/Unlimited-OCR-Q4_K_M.gguf")


def _scalar(field) -> object:
    try:
        v = field.contents()
        if isinstance(v, memoryview):
            return v.tobytes().decode("utf-8", errors="replace")
        return v
    except Exception:
        return None


def _arr_str(field) -> list[str]:
    try:
        return [str(x) for x in field.contents()]
    except Exception:
        return []


def _arr_int(field) -> list[int]:
    try:
        v = field.contents()
        if isinstance(v, list):
            return [int(x) for x in v]
        return []
    except Exception:
        return []


def _arr_float(field) -> list[float]:
    try:
        # field.contents() doesn't expose float arrays directly; concat parts
        out = []
        for idx in field.data:
            if idx < 0 or idx >= len(field.parts):
                continue
            arr = np.frombuffer(bytes(field.parts[idx]), dtype=np.float32)
            out.extend(float(x) for x in arr)
        return out
    except Exception:
        return []


def main():
    path = sys.argv[1] if len(sys.argv) > 1 else DEFAULT
    print(f"[v92] Inspecting {path}")
    r = GGUFReader(path)

    # All KV fields, filtered to tokenizer/vocab/deepseek
    fields = []
    for f in r.fields.values():
        name = f.name
        if any(k in name.lower() for k in ("token", "vocab", "merge", "bpe",
                                            "spm", "deepseek", "model.arch",
                                            "model.type", "tokenizer_model",
                                            "tokenizer_type")):
            try:
                tp = str(f.types)
            except Exception:
                tp = "?"
            fields.append((name, tp, len(f.parts)))

    fields.sort()
    print(f"\n=== TOKENIZER-RELATED KV FIELDS ({len(fields)}) ===")
    for n, t, p in fields:
        print(f"  {n:60s}  types={t}  parts={p}")

    # Tokens
    tokens: list[str] = []
    for k in ("tokenizer.ggml.tokens", "tokenizer.hf.tokens"):
        if k in r.fields:
            tokens = _arr_str(r.fields[k])
            print(f"[info] using {k}")
            break
    print(f"\n=== TOKENS — total {len(tokens)} ===")
    print("First 50:")
    for i, t in enumerate(tokens[:50]):
        print(f"  [{i:6d}] {t!r}")
    print("Last 50:")
    for i, t in enumerate(tokens[-50:], start=len(tokens) - 50):
        print(f"  [{i:6d}] {t!r}")

    # Token type
    tt = r.fields.get("tokenizer.ggml.token_type")
    if tt is not None:
        d = _arr_int(tt)
        if d:
            c = Counter(d)
            print(f"\n=== TOKEN_TYPE distribution: {dict(c)} ===")
            specials = [(i, v) for i, v in enumerate(d) if v != 0]
            print(f"Special tokens (type != NORMAL): {len(specials)}")
            for i, t in specials[:30]:
                tok = tokens[i] if i < len(tokens) else "?"
                print(f"  [{i:6d}] type={t} tok={tok!r}")

    # Scores
    sc = r.fields.get("tokenizer.ggml.scores")
    if sc is not None:
        d = _arr_float(sc)
        if d:
            print(f"\n=== SCORES: n={len(d)} min={min(d):.2f} max={max(d):.2f} mean={sum(d)/len(d):.2f} ===")
            order = sorted(range(len(d)), key=lambda i: -d[i])[:20]
            print("Top-20 by score:")
            for i in order:
                tok = tokens[i] if i < len(tokens) else "?"
                print(f"  [{i:6d}] score={d[i]:.2f} tok={tok!r}")

    # Merges
    mg = r.fields.get("tokenizer.ggml.merges")
    if mg is not None:
        d = _arr_str(mg)
        print(f"\n=== MERGES: n={len(d)} ===")
        for i, m in enumerate(d[:20]):
            print(f"  [{i:6d}] {m!r}")

    # added tokens / bos / eos
    print()
    for k in ("tokenizer.ggml.bos_token_id", "tokenizer.ggml.eos_token_id",
              "tokenizer.ggml.padding_token_id", "tokenizer.ggml.unknown_token_id",
              "tokenizer.ggml.add_bos_token", "tokenizer.ggml.add_eos_token",
              "tokenizer.ggml.add_sep_token", "deepseek2-ocr.vocab_size",
              "tokenizer.ggml.model", "tokenizer.ggml.pre"):
        v = r.fields.get(k)
        if v is not None:
            print(f"{k}: {_scalar(v)}")

    # Save snapshot
    out = {
        "path": path,
        "n_tokens": len(tokens),
        "first_30_tokens": tokens[:30],
        "last_30_tokens": tokens[-30:],
        "tokenizer_kv_count": len(fields),
        "tokenizer_kv_fields": [(n, t, p) for n, t, p in fields],
    }
    out_path = Path(__file__).resolve().parents[1] / "v92/inspect_dump.json"
    out_path.write_text(
        json.dumps(out, default=str, indent=2)
    )
    print(f"\nSaved {out_path}")


if __name__ == "__main__":
    main()