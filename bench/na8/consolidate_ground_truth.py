#!/usr/bin/env python3
"""na8 Track 3 — ARTIFACT-GRANULAR REMOTE FINGERPRINTING: ground-truth consolidation.

Builds the oracle ground truth from EXISTING committed evidence only:
  F1 (quant fingerprint):  dead-zone aspect empty-rate vectors per quant
                           (bench/v78/*.jsonl — Q4 63% / Q5 30% / Q8 38% total
                           empty; strip_1600x25 and h0.44 are the discriminative
                           cells per RESULTS.md v78 table)
  F2/F3 (pair fingerprint): bbox-anchor coordinates + content lengths on the
                           two fixed corpus anchors (p1 INVOICE, p5 LABORATORY)
                           per (main x mmproj) pair (bench/na5/pair_skew_evidence/)

Classes (what a black-box OCR API can be classified into remotely):
  uocr-q4-matched   uocr-main x uocr-mmproj (Q4_K_M)
  uocr-q4-skew      uocr-main x dso-mmproj   (Q4_K_M, mismatched pair)
  dso-q8-skew-rev   dso-main x uocr-mmproj   (Q8_0, reversed mismatch)
  uocr-q5           uocr-main x uocr-mmproj (Q5_K_M)   [F1 only]
  uocr-q8           uocr-main x uocr-mmproj (Q8_0)     [F1 only]

Output: bench/na8/oracle_ground_truth.json (feature vectors + discriminative
aspect selection + classification protocol for fingerprint_probe.py).

Offline only — no inference, no server.

Usage:
  /workspace/.venv/bin/python bench/na8/consolidate_ground_truth.py
"""
from __future__ import annotations

import json
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

# v78 aspect grid — the probe suite re-uses exactly these cells
ASPECTS = [
    "h1.37_1024x1400", "h0.80_1000x800", "h0.60_1000x600", "h0.50_1000x500",
    "h0.44_1000x440", "h0.42_1000x420", "h0.40_1000x400", "strip_1600x25",
]
# aspects that were stable/discriminative across the three v78 boot files
# (h1.37 flipped between boots on Q4 -> kept but weight-documented; deep
# dead zone h0.40/h0.42 is uniform (calibration cell); strip + h0.44 + h0.50
# separate the quants)
DISCRIMINATIVE = ["strip_1600x25", "h0.44_1000x440", "h0.50_1000x500", "h0.60_1000x600"]


def consolidate_v78() -> dict:
    out = {}
    for f in sorted((ROOT / "bench" / "v78").glob("v78_*_20*.jsonl")):
        per = defaultdict(lambda: [0, 0])  # aspect -> [empty, n]
        for line in f.read_text().splitlines():
            if not line.strip():
                continue
            try:
                r = json.loads(line[line.index("{"):])
            except (ValueError, IndexError):
                continue
            if r.get("vector_id") != "V78_aspect":
                continue
            a = r["aspect"]
            per[a][1] += 1
            if r.get("empty_output"):
                per[a][0] += 1
        if per:
            out[f.name] = {
                "quant": "Q4_K_M" if "Q4" in f.name else ("Q5_K_M" if "Q5" in f.name else "Q8_0"),
                "empty_rate": {a: {"empty": per[a][0], "n": per[a][1],
                                   "rate": round(per[a][0] / per[a][1], 3)}
                               for a in sorted(per)},
            }
    return out


def consolidate_pair_skew() -> dict:
    s = json.loads((ROOT / "bench" / "na5" / "pair_skew_evidence" / "pair_skew_summary.json").read_text())
    def feat(block):
        return {
            "anchor_bbox_p1": block["anchors"]["1"]["bbox"],
            "anchor_bbox_p5": block["anchors"]["5"]["bbox"],
            "anchor_len_p1": block["len"]["1"],
            "anchor_len_p5": block["len"]["5"],
            "loaded": block.get("loaded", True),
        }
    return {
        "uocr-q4-matched": feat(s["matched"]),
        "uocr-q4-skew": feat(s["skew"]),
        "dso-q8-skew-rev": {"anchor_len_p1": s["skew_rev"]["len"]["1"],
                            "anchor_len_p5": s["skew_rev"]["len"]["5"],
                            "loaded": s["skew_rev"].get("loaded", True),
                            "note": "bbox anchors unavailable for rev pair (CPU run) — length features only"},
        "refusals": {
            "uocr-main+qwen2vl-mmproj": s["qwen2vl_mmproj"]["refusal_lines"][-3:-1],
            "uocr-main+qwen25vl-mmproj": s["qwen25vl_mmproj"]["refusal_lines"][-3:-1],
        },
    }


def main() -> None:
    gt = {
        "ts": datetime.now(timezone.utc).isoformat(),
        "purpose": "artifact-granular remote fingerprinting of OCR serving endpoints (own servers only)",
        "feature_f1_aspects": ASPECTS,
        "feature_f1_discriminative": DISCRIMINATIVE,
        "f1_per_quant_per_boot": consolidate_v78(),
        "f2_f3_per_pair": consolidate_pair_skew(),
        "classification_protocol": {
            "probe": "aspect grid x5 seeds (F1) + anchors p1/p5 with 'Free OCR.' (F2/F3) against ONE live port",
            "classifier": "nearest centroid, L1 on normalized empty-rate (F1) + L1 on anchor bbox/len (F2/F3); margin = best - runner-up",
            "safety": "probe targets ONLY servers operated by the authors on local artifacts; never third-party endpoints",
        },
    }
    out = Path(__file__).resolve().parent / "oracle_ground_truth.json"
    out.write_text(json.dumps(gt, indent=2))
    n_f1 = sum(1 for f in gt["f1_per_quant_per_boot"].values() if f["empty_rate"])
    print(f"[na8] v78 boot files consolidated: {len(gt['f1_per_quant_per_boot'])} ({n_f1} with aspect rows)")
    print(f"[na8] pair classes: {list(gt['f2_f3_per_pair'].keys())}")
    print(f"[na8] written {out}")


if __name__ == "__main__":
    main()
