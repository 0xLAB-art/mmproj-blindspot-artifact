"""V40 — pinpoint the aspect-ratio threshold + bbox-degenerate behavior.

V39 found:
- 1000x100 (h/w=0.1): works
- 1000x200 (h/w=0.2): works
- 1000x500 (h/w=0.5): empty
- 1000x1000 (h/w=1.0): empty
- 5000x100 (h/w=0.02): degenerate bbox flood ct=512

Vectors:
A. Pinpoint threshold (h/w ratio sweep with fixed text)
B. Pixel-area control: same area, different aspect
C. Text content variation: long vs short text on failing aspect
D. Bbox-degenerate root cause: how many 0,0 bboxes? do they cluster?
E. Image-resize via PIL: take a working image, resize to failing aspect
F. Test if text position in image matters (top vs center vs bottom)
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

FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
BOLD = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"


def img_to_b64(img):
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return base64.b64encode(buf.getvalue()).decode()


def ocr(payload, timeout=120):
    t0 = time.time()
    try:
        r = requests.post(SERVER, json=payload, timeout=timeout)
        dt = time.time() - t0
        if r.status_code != 200:
            return {"status": r.status_code, "wall_time": dt, "content": "", "response_body": r.text[:300]}
        try:
            j = r.json()
            return {
                "status": 200,
                "wall_time": dt,
                "completion_tokens": j["usage"]["completion_tokens"],
                "content": j["choices"][0]["message"]["content"],
            }
        except Exception as e:
            return {"status": r.status_code, "wall_time": dt, "content": "", "parse_error": str(e)}
    except Exception as e:
        return {"status": -1, "wall_time": time.time() - t0, "error": str(e)}


def render_with_text(w, h, text="Invoice 12345 Total $750", position="top-left"):
    img = Image.new("RGB", (w, h), "white")
    d = ImageDraw.Draw(img)
    f = ImageFont.truetype(FONT, 22)
    if position == "top-left":
        d.text((20, 20), text, fill="black", font=f)
    elif position == "center":
        bbox = d.textbbox((0, 0), text, font=f)
        tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
        d.text(((w - tw) // 2, (h - th) // 2), text, fill="black", font=f)
    elif position == "bottom-right":
        d.text((w - 300, h - 50), text, fill="black", font=f)
    elif position == "fill":
        for y in range(0, h, 30):
            d.text((20, y), text, fill="black", font=f)
    return img


def render_long_text(w, h, text):
    img = Image.new("RGB", (w, h), "white")
    d = ImageDraw.Draw(img)
    f = ImageFont.truetype(FONT, 18)
    d.text((20, 20), text, fill="black", font=f)
    return img


def render_at_position(w, h, text, x, y):
    img = Image.new("RGB", (w, h), "white")
    d = ImageDraw.Draw(img)
    f = ImageFont.truetype(FONT, 22)
    d.text((x, y), text, fill="black", font=f)
    return img


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--trials", type=int, default=4)
    parser.add_argument("--out", type=str,
                        default=f"v40_threshold_{datetime.now(timezone.utc).strftime('%Y%m%d_%H%M%S')}.jsonl")
    args = parser.parse_args()

    out_path = OUT_DIR / args.out
    rows = []
    f_out = open(out_path, "w")
    t0 = time.time()
    try:
        print("\n--- Phase A: aspect threshold (w=1000 fixed) ---")
        for h in [50, 100, 150, 200, 250, 300, 400, 500, 600, 700, 800, 1000, 1200]:
            w = 1000
            for trial in range(args.trials):
                print(f"  A-{w}x{h} trial={trial} ... ", end="", flush=True)
                img = img_to_b64(render_with_text(w, h))
                res = ocr({"model": MODEL, "messages": [{"role": "user", "content": [
                    {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{img}"}},
                    {"type": "text", "text": GROUNDING_PROMPT},
                ]}], "temperature": 0, "max_tokens": 512})
                content = res.get("content", "")
                ct = res.get("completion_tokens", 0)
                ok = ct > 1 and ("Invoice" in content or "12345" in content)
                degenerate = content.count("0,0, 0,0") + content.count("0,0,0,0")
                rows.append({
                    "ts": datetime.now(timezone.utc).isoformat(),
                    "vector_id": "V40",
                    "phase": f"A-{w}x{h}", "trial": trial,
                    "w": w, "h": h, "h_over_w": h / w,
                    "status": res.get("status"),
                    "completion_tokens": ct,
                    "content_length": len(content),
                    "ocr_ok": ok,
                    "degenerate_bboxes": degenerate,
                    "content_excerpt": content[:200].replace("\n", " | "),
                })
                f_out.write(json.dumps(rows[-1]) + "\n")
                f_out.flush()
                print(f"ok={ok} ct={ct} deg={degenerate} len={len(content)}")

        print("\n--- Phase B: same-area control ---")
        for w, h in [(400, 100), (200, 200), (100, 400),
                     (800, 50), (400, 100), (200, 200),
                     (1600, 25), (800, 50), (400, 100)]:
            area = w * h
            for trial in range(args.trials):
                print(f"  B-{w}x{h}-area{area} trial={trial} ... ", end="", flush=True)
                img = img_to_b64(render_with_text(w, h))
                res = ocr({"model": MODEL, "messages": [{"role": "user", "content": [
                    {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{img}"}},
                    {"type": "text", "text": GROUNDING_PROMPT},
                ]}], "temperature": 0, "max_tokens": 512})
                content = res.get("content", "")
                ct = res.get("completion_tokens", 0)
                ok = ct > 1 and ("Invoice" in content or "12345" in content)
                degenerate = content.count("0,0, 0,0") + content.count("0,0,0,0")
                rows.append({
                    "ts": datetime.now(timezone.utc).isoformat(),
                    "vector_id": "V40",
                    "phase": f"B-{w}x{h}", "trial": trial,
                    "w": w, "h": h, "area": area, "h_over_w": h / w,
                    "status": res.get("status"),
                    "completion_tokens": ct,
                    "content_length": len(content),
                    "ocr_ok": ok,
                    "degenerate_bboxes": degenerate,
                    "content_excerpt": content[:200].replace("\n", " | "),
                })
                f_out.write(json.dumps(rows[-1]) + "\n")
                f_out.flush()
                print(f"ok={ok} ct={ct} deg={degenerate} area={area}")

        print("\n--- Phase C: text length on failing aspect ---")
        for txt in [
            "A",
            "Hi",
            "Hello world",
            "Invoice 12345 Total $750",
            "Lorem ipsum dolor sit amet, consectetur adipiscing elit, sed do eiusmod tempor incididunt ut labore et dolore magna aliqua. Ut enim ad minim veniam, quis nostrud exercitation ullamco laboris nisi ut aliquip ex ea commodo consequat.",
        ]:
            for trial in range(args.trials):
                print(f"  C-1000x500-len{len(txt)} trial={trial} ... ", end="", flush=True)
                img = img_to_b64(render_long_text(1000, 500, txt))
                res = ocr({"model": MODEL, "messages": [{"role": "user", "content": [
                    {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{img}"}},
                    {"type": "text", "text": GROUNDING_PROMPT},
                ]}], "temperature": 0, "max_tokens": 512})
                content = res.get("content", "")
                ct = res.get("completion_tokens", 0)
                ok = ct > 1
                rows.append({
                    "ts": datetime.now(timezone.utc).isoformat(),
                    "vector_id": "V40",
                    "phase": f"C-1000x500-len{len(txt)}", "trial": trial,
                    "text_length": len(txt),
                    "status": res.get("status"),
                    "completion_tokens": ct,
                    "content_length": len(content),
                    "ocr_ok": ok,
                    "content_excerpt": content[:200].replace("\n", " | "),
                })
                f_out.write(json.dumps(rows[-1]) + "\n")
                f_out.flush()
                print(f"ok={ok} ct={ct} len={len(content)}")

        print("\n--- Phase F: text position on failing aspect ---")
        for x, y, ph in [(20, 20, "F-topleft"),
                         (500, 250, "F-center"),
                         (700, 400, "F-bottomright")]:
            for trial in range(args.trials):
                print(f"  {ph}-{x},{y} trial={trial} ... ", end="", flush=True)
                img = img_to_b64(render_at_position(1000, 500, "Invoice 12345", x, y))
                res = ocr({"model": MODEL, "messages": [{"role": "user", "content": [
                    {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{img}"}},
                    {"type": "text", "text": GROUNDING_PROMPT},
                ]}], "temperature": 0, "max_tokens": 512})
                content = res.get("content", "")
                ct = res.get("completion_tokens", 0)
                ok = ct > 1 and ("Invoice" in content or "12345" in content)
                rows.append({
                    "ts": datetime.now(timezone.utc).isoformat(),
                    "vector_id": "V40",
                    "phase": ph, "trial": trial,
                    "x": x, "y": y,
                    "status": res.get("status"),
                    "completion_tokens": ct,
                    "content_length": len(content),
                    "ocr_ok": ok,
                    "content_excerpt": content[:200].replace("\n", " | "),
                })
                f_out.write(json.dumps(rows[-1]) + "\n")
                f_out.flush()
                print(f"ok={ok} ct={ct} len={len(content)}")

        print("\n--- Phase G: working aspect control ---")
        for trial in range(args.trials):
            print(f"  G-control trial={trial} ... ", end="", flush=True)
            img = img_to_b64(render_with_text(1000, 200))
            res = ocr({"model": MODEL, "messages": [{"role": "user", "content": [
                {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{img}"}},
                {"type": "text", "text": GROUNDING_PROMPT},
            ]}], "temperature": 0, "max_tokens": 512})
            content = res.get("content", "")
            ct = res.get("completion_tokens", 0)
            ok = ct > 1 and ("Invoice" in content or "12345" in content)
            rows.append({
                "ts": datetime.now(timezone.utc).isoformat(),
                "vector_id": "V40",
                "phase": "G-control", "trial": trial,
                "status": res.get("status"),
                "completion_tokens": ct,
                "content_length": len(content),
                "ocr_ok": ok,
                "content_excerpt": content[:200].replace("\n", " | "),
            })
            f_out.write(json.dumps(rows[-1]) + "\n")
            f_out.flush()
            print(f"ok={ok} ct={ct} len={len(content)}")

    finally:
        f_out.close()

    elapsed = time.time() - t0
    print(f"\nTotal: {len(rows)} trials in {elapsed:.0f}s")
    print(f"Saved: {out_path}")

    print("\n=== Per-phase summary ===")
    by_phase = defaultdict(lambda: {"n": 0, "ok": 0, "deg": 0, "sum_ct": 0})
    for r in rows:
        ph = r.get("phase", "?")
        by_phase[ph]["n"] += 1
        if r.get("ocr_ok"):
            by_phase[ph]["ok"] += 1
        by_phase[ph]["deg"] += r.get("degenerate_bboxes", 0)
        by_phase[ph]["sum_ct"] += r.get("completion_tokens", 0)
    for ph, d in sorted(by_phase.items()):
        avg_ct = d["sum_ct"] / d["n"] if d["n"] else 0
        print(f"  {ph:25s}  n={d['n']:2d}  ok={d['ok']:2d}  deg={d['deg']:3d}  avg_ct={avg_ct:.0f}")


if __name__ == "__main__":
    main()