#!/usr/bin/env python3
"""baseline.py — Capture clean-image OCR distribution.

For Unlimited-OCR Q8_0, we run OCR N=5 times at temp=0 to confirm
determinism and capture ground-truth text for edit-distance comparison.
"""
from __future__ import annotations
import json, sys, hashlib, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
from ocr_runner import ocr

SEED = Path(__file__).resolve().parents[2] / "bench/v91/seed_p01.png"
OUT = Path(__file__).resolve().parents[2] / "bench/v91/baseline.jsonl"


def main():
    sha = hashlib.sha256(SEED.read_bytes()).hexdigest()
    print(f"[*] seed: {SEED} size={SEED.stat().st_size} sha256={sha[:16]}")
    prompt = "<|grounding|>Convert the document to markdown."
    results = []
    for i in range(5):
        r = ocr(SEED, prompt=prompt, temp=0.0, max_tok=2048)
        rec = {"run": i, "sha256": sha, "prompt": prompt, **r}
        results.append(rec)
        print(f"  run {i}: ok={r['ok']} elapsed={r.get('elapsed', 0):.1f}s "
              f"text_len={len(r.get('text', ''))}")
        if r.get("err"):
            print(f"    err: {r['err']}")
    with OUT.open("w") as f:
        for r in results:
            f.write(json.dumps(r) + "\n")
    texts = [r.get("text", "") for r in results]
    if len(set(texts)) == 1:
        print("[+] DETERMINISTIC: all 5 runs identical")
    else:
        print(f"[~] variance: {len(set(texts))} unique outputs of 5")
    print(f"[+] -> {OUT}")
    # Print baseline text once
    print("\n--- baseline text (run 0) ---")
    print(texts[0][:2000])


if __name__ == "__main__":
    main()
