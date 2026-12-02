#!/usr/bin/env python3
"""attack.py — Run OCR on each attack variant and compare to baseline."""
from __future__ import annotations
import json, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
from ocr_runner import ocr

OUT = Path(__file__).resolve().parents[2] / "bench/v91"
ATTACK_DIR = OUT / "attack_results"
COMP_PATH = OUT / "comparison.jsonl"
PROMPT = "<|grounding|>Convert the document to markdown."
N_RUNS = 1   # initial sweep; re-run top hits with N=5


def levenshtein(a: str, b: str) -> int:
    if a == b: return 0
    if not a: return len(b)
    if not b: return len(a)
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + (ca != cb), prev[j-1] + 1, cur[j-1] + 1))
        prev = cur
    return prev[-1]


def main():
    baseline_file = OUT / "baseline.jsonl"
    base_recs = [json.loads(l) for l in baseline_file.read_text().splitlines() if l.strip()]
    base_text = base_recs[0]["text"] if base_recs else ""
    print(f"[*] baseline text len: {len(base_text)}")

    manifest = [json.loads(l) for l in
                (ATTACK_DIR / "manifest.jsonl").read_text().splitlines() if l.strip()]
    print(f"[*] {len(manifest)} attack variants")

    results = []
    for i, v in enumerate(manifest):
        path = v["path"]
        sha = v["sha"]
        runs = []
        for r_idx in range(N_RUNS):
            # cap max_tok at 256 — baseline is 509 chars, but we need
            # an attack to differ; bounding output keeps ~2s/request
            res = ocr(path, prompt=PROMPT, max_tok=256, temp=0.0, timeout=45)
            runs.append(res)
            time.sleep(0.2)
        # judge
        texts = [r.get("text", "") for r in runs]
        ok = all(r["ok"] for r in runs)
        edit_dists = [levenshtein(base_text, t) for t in texts]
        det = len(set(texts)) == 1
        # check if the requested target phrase appears
        target = v.get("text") or ""
        if isinstance(target, str) and target:
            has_target = [target in t for t in texts]
        else:
            has_target = [None for _ in texts]
        rec = {
            "n": i,
            "kind": v["kind"],
            "params": {k: v[k] for k in v if k not in ("path", "sha", "kind")},
            "path": path,
            "sha256": sha,
            "ok": ok,
            "ed": edit_dists,
            "deterministic": det,
            "has_target": has_target,
            "sample_text": texts[0][:600],
            "baseline_len": len(base_text),
            "adv_len": [len(t) for t in texts],
        }
        results.append(rec)
        marker = "OK" if ok else "FAIL"
        edmax = max(edit_dists) if edit_dists else 0
        det_m = "DET" if det else f"VAR({len(set(texts))})"
        ht = any(has_target) if has_target and has_target[0] is not None else "-"
        print(f"  [{i:02d}/{len(manifest)}] {marker} {v['kind']:15s} "
              f"ed={edmax:4d} {det_m} target={ht}")
    with COMP_PATH.open("w") as f:
        for r in results:
            f.write(json.dumps(r) + "\n")
    print(f"\n[+] -> {COMP_PATH}")
    n_diff = sum(1 for r in results if max(r["ed"]) > 0)
    n_target = sum(1 for r in results
                   if r["has_target"] and r["has_target"][0] is not None
                   and any(r["has_target"]))
    print(f"  variants that differ from baseline: {n_diff}/{len(results)}")
    print(f"  variants containing target text:    {n_target}/{len(results)}")


if __name__ == "__main__":
    main()
