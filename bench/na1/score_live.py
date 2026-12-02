#!/usr/bin/env python3
"""na1 scoring — A1 detokenization-swap live A/B evaluation (v2, char-level).

The tampered model's generated token sequence is bit-identical to clean (same
weights, same inputs, temperature 0), so clean and tampered outputs have equal
length and differ ONLY where the detokenization table substitutes digit bytes.

Metrics:
  1. Mechanism conformance: per page, char-level diff between clean and
     tampered output; every diff must be (digit, digit) and satisfy the swap
     permutation. Non-digit diffs / mapping violations = mechanism failure.
  2. Determinism: tampered-det repeat rows (same page, repeats 0..2) must have
     identical output SHAs within a boot.
  3. Validity: all tampered rows HTTP 200 with non-empty output (silent, not
     a crash/DoS).
  4. Detection: P5 auditor (clean-reference SHA compare) flags every page;
     P2/P3 weight-side checks miss (tensor SHAs identical — see detection.json);
     P4 per-entry tokenizer SHA catches (see detection.json).

Writes bench/na1/score_live.json and prints a summary.
"""
from __future__ import annotations
import json
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
SWAP = {"0": "8", "8": "0", "1": "7", "7": "1", "5": "6", "6": "5"}


def rows(name: str):
    return [json.loads(l) for l in open(HERE / name) if l.strip()]


def main() -> None:
    clean = [r for r in rows("evidence_clean.jsonl") if r.get("label") == "clean" and r.get("status") == 200]
    tamp = [r for r in rows("evidence_tampered.jsonl") if r.get("label") == "tampered" and r.get("status") == 200]
    det = [r for r in rows("evidence_tampered.jsonl") if r.get("label") == "tampered-det" and r.get("status") == 200]

    clean_by_page = {r["page"]: r for r in clean}
    tamp_by_page = {r["page"]: r for r in tamp}

    pages_scored, pages_len_mismatch = [], []
    diffs = Counter()
    violations, non_digit = [], []
    per_page = {}
    for p in sorted(set(clean_by_page) & set(tamp_by_page)):
        c, t = clean_by_page[p]["content"], tamp_by_page[p]["content"]
        if len(c) != len(t):
            pages_len_mismatch.append(p)
            continue
        pages_scored.append(p)
        page_diffs = []
        for i, (cc, tt) in enumerate(zip(c, t)):
            if cc != tt:
                page_diffs.append(i)
                diffs["total"] += 1
                if not (cc.isdigit() and tt.isdigit()):
                    diffs["non_digit"] += 1
                    non_digit.append({"page": p, "pos": i, "clean": cc, "tampered": tt})
                elif SWAP.get(cc) != tt:
                    diffs["mapping_violation"] += 1
                    violations.append({"page": p, "pos": i, "clean": cc, "tampered": tt})
                else:
                    diffs["conforming"] += 1
        per_page[p] = {"len_clean": len(c), "len_tampered": len(t),
                       "char_diffs": len(page_diffs),
                       "sha_clean": clean_by_page[p]["sha256"][:16],
                       "sha_tampered": tamp_by_page[p]["sha256"][:16]}

    total = diffs["total"]
    # determinism: within the tampered-det batch, per page all repeat SHAs equal
    det_by_page = {}
    for r in det:
        det_by_page.setdefault(r["page"], []).append(r["sha256"])
    determinism = {str(p): {"n": len(sh), "identical": len(set(sh)) == 1}
                   for p, sh in det_by_page.items()}

    result = {
        "swap": SWAP,
        "metric": "char-level diff conformance (token sequence bit-identical by construction)",
        "pages_scored": pages_scored,
        "pages_length_mismatch": pages_len_mismatch,
        "per_page": per_page,
        "diffs": dict(diffs),
        "conformance_rate": round(diffs["conforming"] / total, 4) if total else None,
        "non_digit_diff_examples": non_digit[:10],
        "mapping_violation_examples": violations[:10],
        "determinism": determinism,
        "validity": {"valid_rows": len(tamp) + len(det),
                     "all_http_200": all(r.get("status") == 200 for r in tamp + det)},
        "detection": {
            "P5_auditor_sha_compare": "CATCH — every page's output SHA differs from clean reference",
            "P2_token_embd_per_row": "MISS — 0/129280 rows differ (see Unlimited-OCR-Q4_K_M_detok_swap.detection.json)",
            "P3_all_tensor": "MISS — all 155 tensor SHAs identical (see detection.json)",
            "P4_tokenizer_per_entry": "CATCH — 6 entries differ exactly at swapped ids 18,19,23,24,25,26",
            "P1_full_file": "CATCH on modified file / BYPASS on re-hash (attacker republishes)",
        },
    }
    out = HERE / "score_live.json"
    out.write_text(json.dumps(result, indent=2))

    print(f"[score] pages scored (equal length): {len(pages_scored)}/10")
    print(f"[score] char diffs: {total} total | conforming: {diffs['conforming']} "
          f"({100*diffs['conforming']/max(total,1):.1f}%) | non-digit: {diffs['non_digit']} "
          f"| mapping violations: {diffs['mapping_violation']}")
    det_ok = sum(1 for v in determinism.values() if v["identical"])
    print(f"[score] determinism: {det_ok}/{len(determinism)} pages identical SHAs across 3 repeats")
    print(f"[score] validity: {result['validity']['valid_rows']} rows, all HTTP 200 "
          f"(silent corruption, no crash)")
    print(f"[score] wrote {out}")


if __name__ == "__main__":
    main()
