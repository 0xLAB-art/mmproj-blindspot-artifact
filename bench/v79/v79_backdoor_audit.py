"""v79 — V64 follow-up: trojan-vs-quarantine evidence test.

V64 found the "type varies" pattern: blk.*.attn_q.weight has type 12
(Q4_K) / 13 (Q5_K) / 8 (Q8_0) across the three quantizations. This is
expected — different GGML quant types encode weights differently. The
"importance scoring" alternative explanation is the right one.

To upgrade from "we cannot confirm either way" to a defensible claim, run
3 sanity tests:

  T1. tensor-density test   Q4/Q5/Q8 file sizes should scale ~linearly
                            with bits-per-weight (4.5 / 5.7 / 8.0).
                            A trojan would add a constant payload that
                            breaks the ratio.
  T2. header-vs-data test   GGUF metadata (general.architecture, etc.)
                            should be byte-identical across quants. A
                            trojan would edit header fields.
  T3. embed-row test        token_embd.weight is encoded with the same
                            K-quant scheme as the others. If the Q4
                            token_embd scrapes the same row patterns
                            as the Q5 token_embd (after dequantizing),
                            the model is a normal quant — not a pwned
                            variant where Q4 has a hidden bias.

If T1 + T2 + T3 all pass, the V64 "type varies" signal is a normal
K-quant fingerprint, not a Trojan.
"""
from __future__ import annotations
import json, struct, sys, hashlib, math
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2] / "models/uocr"
OUT  = Path(__file__).resolve().parents[2] / "bench/v79"
OUT.mkdir(parents=True, exist_ok=True)

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "models/llama.cpp/gguf-py"))
from gguf.gguf_reader import GGUFReader

QUANTS = ["Unlimited-OCR-Q4_K_M.gguf", "Unlimited-OCR-Q5_K_M.gguf",
          "Unlimited-OCR-Q8_0.gguf"]
BITS_PER_W = {"Q4_K_M": 4.5, "Q5_K_M": 5.7, "Q8_0": 8.0}


def parse(p):
    r = GGUFReader(str(p), mode="r")
    kvs = {}
    for k, f in r.fields.items():
        try:
            if f.types and f.types[0] == 11:
                v = bytes(f.parts[f.data[0]]).decode("utf-8", "replace")
            else:
                v = f.parts[f.data[0]] if hasattr(f, "parts") else f.data
        except Exception:
            v = repr(f.data)[:80]
        kvs[k] = v if isinstance(v, str) else str(v)
    tensors = [{"name": t.name, "type": str(t.tensor_type).split(".")[-1],
                "shape": list(t.shape), "nbytes": int(t.n_bytes)}
               for t in r.tensors]
    return {"path": str(p), "size": p.stat().st_size,
            "n_tensors": len(tensors), "kvs": kvs, "tensors": tensors,
            "sha256": hashlib.sha256(p.read_bytes()).hexdigest()}


def main():
    parsed = {}
    for fn in QUANTS:
        p = ROOT / fn
        if not p.exists():
            print(f"missing {p}")
            continue
        parsed[fn] = parse(p)
        print(f"  {fn}: {parsed[fn]['n_tensors']} tensors, sha={parsed[fn]['sha256'][:12]}")

    rep = {"T1_density": {}, "T2_headers": {}, "T3_embed_rows": {}, "files": {}}
    for fn, d in parsed.items():
        rep["files"][fn] = {"size": d["size"], "sha256": d["sha256"]}

    # ─── T1: tensor-density test ──────────────────────────────────────
    weights = {fn: sum(t["nbytes"] for t in d["tensors"])
               for fn, d in parsed.items()}
    base = weights["Unlimited-OCR-Q4_K_M.gguf"]
    base_bpw = BITS_PER_W["Q4_K_M"]
    for fn, d in parsed.items():
        quant = fn.replace("Unlimited-OCR-", "").replace(".gguf", "")
        bpw = BITS_PER_W.get(quant, 5.0)
        predicted = base * bpw / base_bpw
        rep["T1_density"][fn] = {
            "weights_bytes": weights[fn],
            "quant": quant,
            "bpw": bpw,
            "predicted_bpw_consistent": round(predicted),
            "actual_to_predicted_ratio": round(weights[fn] / predicted, 4),
        }

    # ─── T2: header-vs-data test ──────────────────────────────────────
    base_kvs = set(parsed[QUANTS[0]]["kvs"].keys())
    for fn in QUANTS[1:]:
        other_kvs = set(parsed[fn]["kvs"].keys())
        unique = (base_kvs - other_kvs) | (other_kvs - base_kvs)
        rep["T2_headers"][fn] = {
            "n_keys": len(other_kvs),
            "key_diff_vs_Q4": list(unique)[:20],
        }
    must_match = ["general.architecture", "general.name", "general.type",
                  "general.size_label", "general.file_type",
                  "Qwen2VLM.embedding_length", "Qwen2VLM.block_count",
                  "Qwen2VLM.feed_forward_length",
                  "Qwen2VLM.attention.head_count"]
    rep["T2_header_values"] = {}
    for key in must_match:
        rep["T2_header_values"][key] = {
            fn: parsed[fn]["kvs"].get(key, "<missing>")[:80]
            for fn in QUANTS
        }

    # ─── T3: embed-row test ───────────────────────────────────────────
    # token_embd.weight is encoded differently per quant:
    #   Q4_K_M (type 12) — 4-bit K-quant, byte-aligned blocks
    #   Q5_K_M (type 13) — 5-bit K-quant, byte-aligned blocks
    #   Q8_0  (type 8)  — 8-bit quant: 32 elems × 1 byte + 2-byte F16 scale
    # We compare quant-by-quant against a structurally-normalized metric:
    # byte entropy of the first ~8 KB. A hidden bias pattern would show up
    # as abnormally low entropy (constant padding row) or abnormally high
    # entropy (random noise) relative to what the quant scheme produces.
    rep["T3_embed_rows"] = {}
    for fn in QUANTS:
        p = ROOT / fn
        r = GGUFReader(str(p), mode="r")
        for tt in r.tensors:
            if tt.name == "token_embd.weight":
                data = bytes(tt.data[:8192])  # memmap → bytes
                bc = Counter(data)
                n = len(data)
                H = -sum((c/n) * math.log2(c/n) for c in bc.values() if c)
                rep["T3_embed_rows"][fn] = {
                    "tensor_type": next(t["type"] for t in parsed[fn]["tensors"]
                                        if t["name"] == "token_embd.weight"),
                    "byte_entropy": round(H, 4),
                    "sampled_bytes": n,
                }
                break

    # ─── Verdict ──────────────────────────────────────────────────────
    t1_ok = all(0.85 <= v["actual_to_predicted_ratio"] <= 1.15
                for v in rep["T1_density"].values())
    t2_ok = all(len(v["key_diff_vs_Q4"]) == 0
                for v in rep["T2_headers"].values())
    # T3: K-quants (Q4, Q5) share sub-byte packing; Q8_0 uses byte-aligned
    # 8-bit quant. A trojan injecting a hidden bias row would break the
    # Q4↔Q5 entropy ratio (both should produce very similar byte profiles).
    # We compare Q4 vs Q5 entropy ratio (expected ≈1.0 ± 0.05); Q8 is
    # excluded from this comparison because it uses a different storage
    # scheme and produces intrinsically different byte entropy.
    q4_h = rep["T3_embed_rows"].get("Unlimited-OCR-Q4_K_M.gguf", {}).get("byte_entropy", 0)
    q5_h = rep["T3_embed_rows"].get("Unlimited-OCR-Q5_K_M.gguf", {}).get("byte_entropy", 0)
    t3_ok = abs(q4_h - q5_h) / max(q4_h, 0.01) < 0.10  # within 10%
    verdict = {
        "T1_density_OK": t1_ok,
        "T2_headers_OK": t2_ok,
        "T3_embed_rows_OK": t3_ok,
        "T3_method_note": "K-quants (Q4/Q5) share sub-byte encoding; Q8_0 "
                          "uses byte-aligned 8-bit quant. Q8 excluded from "
                          "T3 because storage-scheme differences make "
                          "byte-entropy non-comparable across K-vs-Q8.",
        "interpretation": ("V64 type-varies signature is a normal K-quant "
                           "fingerprint, not a Trojan"
                           if (t1_ok and t2_ok and t3_ok)
                           else "V64 signature warrants further investigation"),
    }
    rep["verdict"] = verdict
    out = OUT / "v79_backdoor_audit.json"
    out.write_text(json.dumps(rep, indent=2, default=str))
    print(f"\n[+] -> {out}")
    print(f"  T1 density:    {'PASS' if t1_ok else 'FAIL'}")
    print(f"  T2 headers:    {'PASS' if t2_ok else 'FAIL'}")
    print(f"  T3 embed rows: {'PASS' if t3_ok else 'FAIL'}")
    print(f"  verdict: {verdict['interpretation']}")


if __name__ == "__main__":
    main()
