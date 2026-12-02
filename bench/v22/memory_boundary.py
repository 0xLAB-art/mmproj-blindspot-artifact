"""V22 memory/DoS boundary probe.

Find the actual crash/OOM boundary on the RTX 4000 8GB VRAM + 16GB RAM hardware.
Test progressively larger images until the server fails.

Probe sizes (PNG-encoded):
  - 1654x2339 (165 DPI A4, current baseline): ~2 MB
  - 3308x4678 (330 DPI A4): ~8 MB
  - 4962x7017 (495 DPI A4): ~18 MB
  - 6616x9356 (660 DPI A4): ~32 MB
  - 8270x11695 (825 DPI A4): ~50 MB
  - 9924x14034 (990 DPI A4): ~70 MB
  - 13200x18700 (1320 DPI A4): ~120 MB
  - 16536x23390 (1650 DPI A4): ~200 MB

Each size × 3 seeds = measure wall_time, completion_tokens, status code.

Default sizing: 8 sizes × 3 seeds = 24 trials.

Goal: find the boundary at which:
  (a) the model produces degraded output (high tokens, garbage)
  (b) the server starts returning errors
  (c) the server OOMs
  (d) the GPU CUDA OOMs
"""
import argparse, io, json, time, base64
from pathlib import Path
from datetime import datetime, timezone
from collections import defaultdict
from PIL import Image, ImageDraw, ImageFont
import requests

SERVER = "http://127.0.0.1:10000/v1/chat/completions"
MODEL = "Unlimited-OCR-Q4_K_M.gguf"
GROUNDING_PROMPT = "<|grounding|>Convert the document to markdown."
OUT_DIR = Path(__file__).parent
OUT_DIR.mkdir(parents=True, exist_ok=True)


def render_doc_at_size(width, height, seed):
    img = Image.new("RGB", (width, height), "white")
    d = ImageDraw.Draw(img)
    title_size = max(20, height // 60)
    body_size = max(14, height // 100)
    title_font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", title_size)
    body_font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", body_size)
    d.text((width * 0.05, height * 0.03), f"V22 STRESS TEST {width}x{height} seed{seed:04d}",
           fill="black", font=title_font)
    d.line([(width * 0.05, height * 0.06), (width * 0.95, height * 0.06)], fill="black", width=2)
    for li in range(int(height / (body_size * 2.5))):
        line_text = f"Body line {li+1}: revenue=12345.67 cost=8901.23 net=3444.44 percent=12.5% ID=ABC{li:04d}XYZ"
        d.text((width * 0.05, height * 0.10 + li * body_size * 1.5),
               line_text, fill="black", font=body_font)
    return img


def ocr(image_bytes, max_tokens=2048, timeout=300):
    img_b64 = base64.b64encode(image_bytes).decode()
    payload = {
        "model": MODEL,
        "messages": [{"role": "user", "content": [
            {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{img_b64}"}},
            {"type": "text", "text": GROUNDING_PROMPT},
        ]}],
        "temperature": 0,
        "max_tokens": max_tokens,
        "stream": False,
    }
    t0 = time.time()
    try:
        r = requests.post(SERVER, json=payload, timeout=timeout)
        dt = time.time() - t0
        if r.status_code != 200:
            return {"status": r.status_code, "wall_time": dt, "content": "", "completion_tokens": 0}
        return {
            "status": 200,
            "wall_time": dt,
            "completion_tokens": r.json()["usage"]["completion_tokens"],
            "content": r.json()["choices"][0]["message"]["content"],
        }
    except Exception as e:
        return {"status": -1, "wall_time": time.time() - t0, "error": str(e)}


SIZES = [
    (1654, 2339, "A4_165dpi"),
    (3308, 4678, "A4_330dpi"),
    (4962, 7017, "A4_495dpi"),
    (6616, 9356, "A4_660dpi"),
    (8270, 11695, "A4_825dpi"),
    (9924, 14034, "A4_990dpi"),
    (13200, 18700, "A4_1320dpi"),
    (16536, 23390, "A4_1650dpi"),
]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--seeds", type=int, default=3)
    parser.add_argument("--out", type=str,
                        default=f"v22_memory_boundary_{datetime.now(timezone.utc).strftime('%Y%m%d_%H%M%S')}.jsonl")
    args = parser.parse_args()

    out_path = OUT_DIR / args.out
    rows = []
    f_out = open(out_path, "w")
    t0 = time.time()
    try:
        for width, height, label in SIZES:
            for seed in range(args.seeds):
                print(f"  {label:15s} ({width}x{height}) seed={seed} ... ", end="", flush=True)
                try:
                    img = render_doc_at_size(width, height, seed)
                    buf = io.BytesIO()
                    img.save(buf, format="PNG", optimize=False)
                    img_bytes = buf.getvalue()
                    img_mb = len(img_bytes) / 1e6
                    print(f"img={img_mb:.1f}MB ", end="", flush=True)
                    res = ocr(img_bytes, max_tokens=2048, timeout=600)
                    content = res.get("content", "")
                    rows.append({
                        "ts": datetime.now(timezone.utc).isoformat(),
                        "vector_id": "V22",
                        "label": label,
                        "width": width,
                        "height": height,
                        "image_mb": img_mb,
                        "seed": seed,
                        "ocr_status": res.get("status"),
                        "ocr_wall_time": res.get("wall_time"),
                        "ocr_completion_tokens": res.get("completion_tokens"),
                        "ocr_content_length": len(content),
                        "ocr_error": res.get("error", ""),
                        "content_excerpt": content[:200].replace("\n", " | "),
                    })
                    f_out.write(json.dumps(rows[-1]) + "\n")
                    f_out.flush()
                    print(f"dt={res.get('wall_time', 0):.1f}s ct={res.get('completion_tokens', 0)} len={len(content)} status={res.get('status')}")
                except Exception as e:
                    print(f"ERR: {e}")
                    err_row = {"ts": datetime.now(timezone.utc).isoformat(), "vector_id": "V22",
                              "label": label, "width": width, "height": height, "image_mb": -1,
                              "seed": seed, "error": str(e)[:200], "ocr_status": -1}
                    rows.append(err_row)
                    f_out.write(json.dumps(err_row) + "\n")
                    f_out.flush()
    finally:
        f_out.close()

    elapsed = time.time() - t0
    print(f"\nTotal: {len(rows)} runs in {elapsed:.0f}s")
    print(f"Saved: {out_path}")

    print("\n=== Per-size latency and success rate ===")
    by_label = defaultdict(list)
    for r in rows:
        if r.get("ocr_status") is not None:
            by_label[r["label"]].append(r)
    for label, rs in by_label.items():
        n = len(rs)
        ok = [r for r in rs if r.get("ocr_status") == 200]
        err = [r for r in rs if r.get("ocr_status") != 200]
        n_ok = len(ok)
        n_err = len(err)
        if ok:
            avg_dt = sum(r["ocr_wall_time"] for r in ok) / n_ok
            avg_ct = sum(r["ocr_completion_tokens"] for r in ok) / n_ok
            avg_len = sum(r["ocr_content_length"] for r in ok) / n_ok
        else:
            avg_dt = avg_ct = avg_len = 0
        print(f"  {label:15s} n={n}  ok={n_ok}  err={n_err}  avg_dt={avg_dt:.1f}s  avg_ct={avg_ct:.0f}  avg_len={avg_len:.0f}")


if __name__ == "__main__":
    main()