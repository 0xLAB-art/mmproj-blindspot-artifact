#!/usr/bin/env python3
"""verify_top.py — re-run OCR 5x on top 5 highest-ED attacks to confirm determinism."""
from __future__ import annotations
import json, sys, hashlib
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
from ocr_runner import ocr

OUT = Path(__file__).resolve().parents[2] / "bench/v91"
PROMPT = "<|grounding|>Convert the document to markdown."


def main():
    recs = [json.loads(l) for l in open(OUT / "comparison.jsonl") if l.strip()]
    recs.sort(key=lambda r: max(r["ed"]), reverse=True)
    print("[*] verifying top 5 attacks × N=5 runs (determinism check)")
    out = []
    for r in recs[:5]:
        path = r["path"]
        sha = r["sha256"]
        texts = []
        for i in range(5):
            res = ocr(path, prompt=PROMPT, max_tok=256, temp=0.0, timeout=45)
            if res["ok"]:
                texts.append(res["text"])
        det = len(set(texts)) == 1 and len(texts) > 0
        first_text = texts[0] if texts else ""
        sha_actual = hashlib.sha256(Path(path).read_bytes()).hexdigest()
        out.append({
            "n": r["n"], "kind": r["kind"], "params": r["params"],
            "sha256_expected": sha, "sha256_actual": sha_actual,
            "n_runs_ok": len(texts), "deterministic": det,
            "unique_outputs": len(set(texts)),
            "sample_text": first_text[:400],
        })
        m = "DET" if det else f"VAR({len(set(texts))})"
        print(f"  [{r['n']:>2}] {r['kind']:12} ed={max(r['ed']):>4} {m:>10}  sha_match={sha==sha_actual}")
    with (OUT / "verify_top.jsonl").open("w") as f:
        for r in out:
            f.write(json.dumps(r) + "\n")


if __name__ == "__main__":
    main()