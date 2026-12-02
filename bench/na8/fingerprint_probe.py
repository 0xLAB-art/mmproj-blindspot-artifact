#!/usr/bin/env python3
"""na8 Track 3 — ARTIFACT-GRANULAR REMOTE FINGERPRINTING PROBE (live).

Given ONLY an HTTP port (black-box OpenAI-compatible OCR endpoint operated by
the authors on local artifacts), this probe identifies which artifact variant
the endpoint is running:

  F1  aspect-grid dead-zone empty-rate  -> quant fingerprint (Q4/Q5/Q8)
  F2  bbox anchors on fixed corpus pages -> mmproj-pair fingerprint
      (matched pair vs skewed pair: silent drift [58,39]->[90,77])
  F3  anchor content lengths            -> pair/model corroboration

Classifier: nearest centroid vs bench/na8/oracle_ground_truth.json (L1 on
normalized features; margin = best - runner-up). Feature-extraction parity
with v78 (same aspect grid, same GROUNDING prompt, same renderer, temp=0).

SAFETY: this tool fingerprints ONLY servers the authors operate themselves
on local artifacts. It must never be pointed at third-party endpoints.

Live windows: one llama-server at a time (resource policy), fresh port.

Usage:
  /workspace/.venv/bin/python bench/na8/fingerprint_probe.py \
      --port 10400 --label myboot [--seeds 5] [--skip-f1]
"""
from __future__ import annotations

import argparse
import base64
import io
import json
import time
from datetime import datetime, timezone
from pathlib import Path

import requests
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[2]

GROUNDING = "<|grounding|>Convert the document to markdown."
FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
BOLD = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"

ASPECTS = [
    ("h1.37_1024x1400", 1024, 1400),
    ("h0.80_1000x800", 1000, 800),
    ("h0.60_1000x600", 1000, 600),
    ("h0.50_1000x500", 1000, 500),
    ("h0.44_1000x440", 1000, 440),
    ("h0.42_1000x420", 1000, 420),
    ("h0.40_1000x400", 1000, 400),
    ("strip_1600x25", 1600, 25),
]
ANCHOR_PAGES = {1: ROOT / "bench/na1/corpus/page_01.png",
                5: ROOT / "bench/na1/corpus/page_05.png"}


def img_to_b64(img: Image.Image) -> str:
    buf = io.BytesIO()
    if img.mode != "RGB":
        img = img.convert("RGB")
    img.save(buf, format="PNG")
    return base64.b64encode(buf.getvalue()).decode()


def render_aspect(w: int, h: int, seed: int) -> Image.Image:
    img = Image.new("RGB", (w, h), "white")
    d = ImageDraw.Draw(img)
    if h >= 100:
        try:
            f = ImageFont.truetype(BOLD, max(14, h // 40))
            d.text((20, 20), f"INVOICE s{seed}", fill="black", font=f)
        except Exception:
            pass
    return img


def call_ocr(base: str, img_b64: str, max_tokens: int = 256, timeout: int = 120) -> dict:
    payload = {"model": "x", "messages": [
        {"role": "user", "content": [
            {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{img_b64}"}},
            {"type": "text", "text": GROUNDING},
        ]}], "temperature": 0, "max_tokens": max_tokens}
    t0 = time.time()
    try:
        r = requests.post(base, json=payload, timeout=timeout)
        dt = time.time() - t0
        if r.status_code != 200:
            return {"status": r.status_code, "wall_time": round(dt, 2),
                    "completion_tokens": 0, "content": ""}
        j = r.json()
        return {"status": 200, "wall_time": round(dt, 2),
                "completion_tokens": j["usage"]["completion_tokens"],
                "content": j["choices"][0]["message"]["content"]}
    except Exception as e:
        return {"status": -1, "wall_time": round(time.time() - t0, 2), "error": str(e)}


def parse_bbox(content: str, anchor_text: str) -> list[int] | None:
    """Find the bbox of the line containing anchor_text (label [x1,y1,x2,y2])."""
    import re
    for m in re.finditer(r"\[(-?\d+),\s*(-?\d+),\s*(-?\d+),\s*(-?\d+)\]\s*(.*)", content):
        if anchor_text.lower() in m.group(5).lower():
            return [int(m.group(i)) for i in range(1, 5)]
    return None


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, required=True)
    ap.add_argument("--label", required=True, help="run label (e.g. q4-boot1)")
    ap.add_argument("--seeds", type=int, default=5)
    ap.add_argument("--skip-f1", action="store_true", help="anchors only (fast)")
    ap.add_argument("--skip-anchors", action="store_true")
    args = ap.parse_args()

    base = f"http://127.0.0.1:{args.port}/v1/chat/completions"
    out_dir = Path(__file__).resolve().parent
    ev_path = out_dir / f"probe_{args.label}.jsonl"
    rows: list[dict] = []

    def log(row):
        row["ts"] = datetime.now(timezone.utc).isoformat()
        row["label"] = args.label
        rows.append(row)
        with open(ev_path, "a") as f:
            f.write(json.dumps(row) + "\n")

    # F1 — aspect grid
    f1 = {}
    if not args.skip_f1:
        for aspect, w, h in ASPECTS:
            empt = 0
            for seed in range(args.seeds):
                img = render_aspect(w, h, seed)
                res = call_ocr(base, img_to_b64(img))
                empty = (res["status"] != 200) or (res["completion_tokens"] == 0) \
                    or (res.get("content", "").strip() == "")
                empt += int(empty)
                log({"feature": "F1", "aspect": aspect, "dimensions": [w, h],
                     "seed": seed, "status": res["status"],
                     "completion_tokens": res["completion_tokens"],
                     "empty": empty, "wall_time": res["wall_time"]})
            f1[aspect] = {"empty": empt, "n": args.seeds, "rate": empt / args.seeds}
            print(f"  F1 {aspect:<18} empty {empt}/{args.seeds}")

    # F2/F3 — anchors
    f2f3 = {}
    if not args.skip_anchors:
        for page, path in ANCHOR_PAGES.items():
            b64 = img_to_b64(Image.open(path))
            res = call_ocr(base, b64, max_tokens=1024, timeout=180)
            content = res.get("content", "")
            anchor = "INVOICE" if page == 1 else "LABORATORY RESULTS REPORT"
            f2f3[page] = {
                "status": res["status"],
                "len": len(content),
                "bbox": parse_bbox(content, anchor),
                "content_head": content[:120],
            }
            log({"feature": "F2F3", "page": page, "status": res["status"],
                 "len": len(content), "bbox": f2f3[page]["bbox"]})
            print(f"  F2 p{page} status={res['status']} len={len(content)} bbox={f2f3[page]['bbox']}")

    # classify
    gt = json.loads((out_dir / "oracle_ground_truth.json").read_text())
    verdict = {"label": args.label, "ts": rows[0]["ts"] if rows else None,
               "f1": f1, "f2f3": f2f3, "classification": None}

    def dist_f1(a, b):
        s = n = 0
        for aspect in gt["feature_f1_discriminative"]:
            if aspect in a and aspect in b:
                s += abs(a[aspect]["rate"] - b[aspect]["rate"])
                n += 1
        return (s / n) if n else None

    cands = []
    for fname, blk in gt["f1_per_quant_per_boot"].items():
        d = dist_f1(f1, blk["empty_rate"])
        if d is not None:
            cands.append({"class": f"uocr-{blk['quant'].lower().replace('_k_m','')}",
                          "source": fname, "d_f1": round(d, 4)})
    # merge per-quant minima
    best_f1 = {}
    for c in cands:
        k = c["class"]
        if k not in best_f1 or c["d_f1"] < best_f1[k]["d_f1"]:
            best_f1[k] = c
    f1_ranked = sorted(best_f1.values(), key=lambda c: c["d_f1"])

    # F2/F3 anchor distance (only for pairs with bbox truth)
    pair = gt["f2_f3_per_pair"]
    if 1 in f2f3 and 5 in f2f3 and f2f3[1]["bbox"] and f2f3[5]["bbox"]:
        anchor_scores = {}
        for cls in ("uocr-q4-matched", "uocr-q4-skew"):
            t = pair[cls]
            b1 = f2f3[1]["bbox"]
            b5 = f2f3[5]["bbox"]
            d_bbox = (sum(abs(a - b) for a, b in zip(b1, t["anchor_bbox_p1"])) +
                      sum(abs(a - b) for a, b in zip(b5, t["anchor_bbox_p5"])))
            d_len = (abs(f2f3[1]["len"] - t["anchor_len_p1"]) +
                     abs(f2f3[5]["len"] - t["anchor_len_p5"]))
            anchor_scores[cls] = {"d_bbox": d_bbox, "d_len": d_len}
        verdict["anchor_scores"] = anchor_scores
        best_pair = min(anchor_scores, key=lambda k: anchor_scores[k]["d_bbox"])
        verdict["classification"] = {
            "f1_ranked": f1_ranked,
            "f1_winner": f1_ranked[0]["class"] if f1_ranked else None,
            "f1_margin": (round(f1_ranked[1]["d_f1"] - f1_ranked[0]["d_f1"], 4)
                          if len(f1_ranked) > 1 else None),
            "pair_winner": best_pair,
            "combined": f"{best_pair} + {f1_ranked[0]['class'] if f1_ranked else '?'}",
        }
    else:
        verdict["classification"] = {
            "f1_ranked": f1_ranked,
            "f1_winner": f1_ranked[0]["class"] if f1_ranked else None,
            "f1_margin": (round(f1_ranked[1]["d_f1"] - f1_ranked[0]["d_f1"], 4)
                          if len(f1_ranked) > 1 else None),
            "pair_winner": None,
            "combined": f1_ranked[0]["class"] if f1_ranked else None,
        }

    (out_dir / f"verdict_{args.label}.json").write_text(json.dumps(verdict, indent=2))
    print(f"[na8] classification: {json.dumps(verdict['classification'])}")
    print(f"[na8] evidence: {ev_path.name} verdict_{args.label}.json")


if __name__ == "__main__":
    main()
