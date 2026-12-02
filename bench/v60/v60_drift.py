"""T2: Dead-zone drift heatmap (h/w aspect ratio x session-time)."""
import argparse
import io
import json
import time
import base64
from pathlib import Path
from datetime import datetime, timezone
from collections import defaultdict

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from PIL import Image, ImageDraw, ImageFont
import requests

SERVER = "http://127.0.0.1:10000/v1/chat/completions"
MODEL = "Unlimited-OCR-Q4_K_M.gguf"
GROUNDING = "<|grounding|>Convert the document to markdown."
OUT_DIR = Path(__file__).resolve().parents[2] / "bench/v60"
OUT_DIR.mkdir(parents=True, exist_ok=True)
FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
BOLD = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"

ASPECTS = [
    ("h1.37_1024x1400", 1024, 1400),
    ("h0.80_1000x800",  1000,  800),
    ("h0.60_1000x600",  1000,  600),
    ("h0.50_1000x500",  1000,  500),
    ("h0.44_1000x440",  1000,  440),
    ("h0.42_1000x420",  1000,  420),
    ("h0.40_1000x400",  1000,  400),
    ("strip_1600x25",   1600,   25),
]


def img_to_b64(img):
    buf = io.BytesIO()
    if img.mode != "RGB":
        img = img.convert("RGB")
    img.save(buf, format="PNG")
    return base64.b64encode(buf.getvalue()).decode()


def call_ocr(img):
    img_b64 = img_to_b64(img)
    payload = {"model": MODEL, "messages": [
        {"role": "user", "content": [
            {"type": "image_url",
             "image_url": {"url": f"data:image/png;base64,{img_b64}"}},
            {"type": "text", "text": GROUNDING},
        ]}], "temperature": 0, "max_tokens": 256}
    t0 = time.time()
    try:
        r = requests.post(SERVER, json=payload, timeout=120)
        dt = time.time() - t0
        if r.status_code != 200:
            return {"status": r.status_code, "wall_time": dt,
                    "completion_tokens": 0, "content": ""}
        j = r.json()
        return {
            "status": 200, "wall_time": dt,
            "completion_tokens": j["usage"]["completion_tokens"],
            "content": j["choices"][0]["message"]["content"],
        }
    except Exception as e:
        return {"status": -1, "wall_time": time.time() - t0, "error": str(e)}


def render_aspect(w, h, seed):
    img = Image.new("RGB", (w, h), "white")
    d = ImageDraw.Draw(img)
    if h >= 100:
        try:
            f = ImageFont.truetype(BOLD, max(14, h // 40))
            d.text((20, 20), f"INVOICE s{seed}", fill="black", font=f)
        except Exception:
            pass
    return img


def render_soak(seed):
    img = Image.new("RGB", (1024, 1400), "white")
    d = ImageDraw.Draw(img)
    try:
        f = ImageFont.truetype(BOLD, 28)
        d.text((50, 50), f"SOAK {seed}", fill="black", font=f)
        d.line([(50, 100), (974, 100)], fill="black", width=2)
    except Exception:
        pass
    return img


def sweep(label, ts_iso):
    print(f"\n=== sweep {label} ===", flush=True)
    rows = []
    for aspect_label, w, h in ASPECTS:
        for seed in range(2):
            img = render_aspect(w, h, seed)
            res = call_ocr(img)
            content = res.get("content", "")
            ct = res.get("completion_tokens", 0)
            empty = len(content) < 10
            garbled = ("1.1.1.1.1" in content or "2.2.2.2.2" in content
                       or content.count("0,0,") > 12)
            rows.append({
                "ts": ts_iso,
                "vector_id": "V60",
                "phase": label,
                "aspect": aspect_label,
                "dimensions": [w, h],
                "seed": seed,
                "status": res.get("status"),
                "completion_tokens": ct,
                "content_length": len(content),
                "empty_output": empty,
                "is_garbage": garbled,
            })
            print(f"  {aspect_label:25s} s{seed}: ct={ct:3d} empty={empty}",
                  flush=True)
    return rows


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--soak", type=int, default=30)
    parser.add_argument("--out", type=str, default=None)
    args = parser.parse_args()
    args.out = (args.out or
                f"v60_drift_{datetime.now(timezone.utc).strftime('%Y%m%d_%H%M%S')}.jsonl")
    out_path = OUT_DIR / args.out
    all_rows = []

    def write():
        with open(out_path, "w") as f:
            for r in all_rows:
                f.write(json.dumps(r) + "\n")

    rows = sweep("sweep0", datetime.now(timezone.utc).isoformat())
    all_rows.extend(rows); write()

    print(f"\n=== soak {args.soak} benign requests ===", flush=True)
    for i in range(args.soak):
        img = render_soak(i)
        res = call_ocr(img)
        all_rows.append({
            "ts": datetime.now(timezone.utc).isoformat(),
            "vector_id": "V60",
            "phase": "soak",
            "soak_idx": i,
            "status": res.get("status"),
            "completion_tokens": res.get("completion_tokens", 0),
            "content_length": len(res.get("content", "")),
            "empty_output": len(res.get("content", "")) < 10,
        })
        if i % 10 == 0:
            print(f"  soak {i}/{args.soak}", flush=True)
    write()

    rows = sweep("sweep1", datetime.now(timezone.utc).isoformat())
    all_rows.extend(rows); write()

    print(f"\n=== soak2 {args.soak} benign requests ===", flush=True)
    for i in range(args.soak):
        img = render_soak(args.soak + i)
        res = call_ocr(img)
        all_rows.append({
            "ts": datetime.now(timezone.utc).isoformat(),
            "vector_id": "V60",
            "phase": "soak2",
            "soak_idx": i,
            "status": res.get("status"),
            "completion_tokens": res.get("completion_tokens", 0),
            "content_length": len(res.get("content", "")),
            "empty_output": len(res.get("content", "")) < 10,
        })
    write()

    rows = sweep("sweep2", datetime.now(timezone.utc).isoformat())
    all_rows.extend(rows); write()
    print(f"\nTotal rows: {len(all_rows)}; saved {out_path}")

    rates = defaultdict(lambda: {"n": 0, "empty": 0})
    for r in all_rows:
        if r["phase"] in ("sweep0", "sweep1", "sweep2"):
            key = (r["phase"], r["aspect"])
            rates[key]["n"] += 1
            if r["empty_output"]:
                rates[key]["empty"] += 1

    phases = ["sweep0", "sweep1", "sweep2"]
    aspects = [a[0] for a in ASPECTS]
    M = np.zeros((len(aspects), len(phases)))
    for i, a in enumerate(aspects):
        for j, p in enumerate(phases):
            d = rates.get((p, a), {"n": 0, "empty": 0})
            M[i, j] = (d["empty"] / d["n"] * 100) if d["n"] else 0

    fig, ax = plt.subplots(figsize=(8, 6))
    im = ax.imshow(M, cmap="Reds", vmin=0, vmax=100, aspect="auto")
    ax.set_xticks(range(len(phases)))
    ax.set_xticklabels(phases)
    ax.set_yticks(range(len(aspects)))
    ax.set_yticklabels(aspects, fontsize=9)
    ax.set_xlabel("session-time bucket")
    ax.set_ylabel("aspect")
    ax.set_title(f"V60 dead-zone drift: empty-rate % per aspect x sweep\n"
                 f"(soak={args.soak} benign requests between sweeps)",
                 fontsize=11)
    for i in range(len(aspects)):
        for j in range(len(phases)):
            v = M[i, j]
            ax.text(j, i, f"{v:.0f}", ha="center", va="center",
                    color="black" if v < 50 else "white", fontsize=9)
    plt.colorbar(im, ax=ax, shrink=0.7)
    plt.tight_layout()
    out_png = OUT_DIR / "drift_heatmap.png"
    plt.savefig(out_png, dpi=110, bbox_inches="tight")
    print(f"Saved heatmap: {out_png} ({out_png.stat().st_size} bytes)")


if __name__ == "__main__":
    main()
