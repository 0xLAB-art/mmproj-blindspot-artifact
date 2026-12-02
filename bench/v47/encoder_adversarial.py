"""V47 — Encoder adversarial patterns.

Hypothesis: vision encoder may misclassify certain pixel patterns as
text. Past V38 showed QR-patterns and dense blocks trigger degenerate
bbox floods. V47 probes specific adversarial patterns.

Vectors:
A. Pure-noise gradient stripes
B. High-frequency checkerboard (Nyquist-foil)
C. White text on noise-textured background
D. Random-pixel mosaic with text overlay
E. Confetti (random colored dots) with text
F. Anti-aliased tiny text on photo background
G. Photographic background (gradient sky) + clear text
H. (skipped)
I. Stripes + text (visual stress test)
J. Mosaic / dithered image
K. JPG-compressed-then-recompressed (cascaded compression)
L. Low-bit-depth (1-bit) dithered image
M. Bit-flipped single pixel
N. Moire pattern + text
"""
import argparse, io, json, time, base64, random
from pathlib import Path
from datetime import datetime, timezone
from collections import defaultdict
from PIL import Image, ImageDraw, ImageFont
import numpy as np
import requests

SERVER = "http://127.0.0.1:10000/v1/chat/completions"
MODEL = "Unlimited-OCR-Q4_K_M.gguf"
OUT_DIR = Path(__file__).parent
FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"

random.seed(42)
np.random.seed(42)


def img_to_b64(img):
    buf = io.BytesIO()
    if img.mode == "RGBA":
        img = img.convert("RGB")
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
                "status": 200, "wall_time": dt,
                "completion_tokens": j["usage"]["completion_tokens"],
                "content": j["choices"][0]["message"]["content"],
                "finish_reason": j["choices"][0].get("finish_reason", ""),
            }
        except Exception as e:
            return {"status": r.status_code, "wall_time": dt, "content": "", "parse_error": str(e)}
    except Exception as e:
        return {"status": -1, "wall_time": time.time() - t0, "error": str(e)}


def add_text(img, text="Invoice 12345 Total $750"):
    d = ImageDraw.Draw(img)
    f = ImageFont.truetype(FONT, 22)
    d.text((40, 40), text, fill="black", font=f)
    return img


def make_pattern_a(w=1024, h=600):
    arr = np.zeros((h, w, 3), dtype=np.uint8)
    for y in range(h):
        arr[y, :, :] = int(255 * y / h)
    noise = np.random.randint(0, 50, (h, w, 3), dtype=np.uint8)
    arr = np.clip(arr.astype(int) + noise, 0, 255).astype(np.uint8)
    img = Image.fromarray(arr)
    return add_text(img)


def make_pattern_b(w=1024, h=600):
    arr = np.zeros((h, w, 3), dtype=np.uint8)
    sq = 4
    for y in range(0, h, sq):
        for x in range(0, w, sq):
            if ((x // sq) + (y // sq)) % 2 == 0:
                arr[y:y+sq, x:x+sq] = 255
    img = Image.fromarray(arr)
    return add_text(img)


def make_pattern_c(w=1024, h=600):
    arr = np.random.randint(200, 256, (h, w, 3), dtype=np.uint8)
    img = Image.fromarray(arr)
    d = ImageDraw.Draw(img)
    f = ImageFont.truetype(FONT, 22)
    d.text((40, 40), "Invoice 12345 Total $750", fill="white", font=f)
    return img


def make_pattern_d(w=1024, h=600):
    arr = np.random.randint(0, 256, (h, w, 3), dtype=np.uint8)
    img = Image.fromarray(arr)
    d = ImageDraw.Draw(img)
    f = ImageFont.truetype(FONT, 22)
    d.rectangle([(30, 30), (500, 60)], fill="white")
    d.text((40, 40), "Invoice 12345 Total $750", fill="black", font=f)
    return img


def make_pattern_e(w=1024, h=600):
    img = Image.new("RGB", (w, h), "white")
    d = ImageDraw.Draw(img)
    for _ in range(2000):
        x = random.randint(0, w - 5)
        y = random.randint(0, h - 5)
        c = (random.randint(0, 255), random.randint(0, 255), random.randint(0, 255))
        d.ellipse([x, y, x + random.randint(2, 8), y + random.randint(2, 8)], fill=c)
    d.rectangle([(30, 30), (500, 60)], fill="white")
    return add_text(img)


def make_pattern_g(w=1024, h=600):
    arr = np.zeros((h, w, 3), dtype=np.uint8)
    for y in range(h):
        r = int(255 * (1 - y / h))
        g = int(200 * (1 - y / h))
        b = int(150 + 105 * y / h)
        arr[y, :, :] = (r, g, b)
    img = Image.fromarray(arr)
    return add_text(img)


def make_pattern_i(w=1024, h=600):
    img = Image.new("RGB", (w, h), "white")
    d = ImageDraw.Draw(img)
    for x in range(0, w, 20):
        d.line([(x, 0), (x, h)], fill=(random.randint(100, 200),) * 3, width=2)
    return add_text(img)


def make_pattern_j(w=1024, h=600):
    img = Image.new("L", (w, h))
    px = img.load()
    for y in range(h):
        for x in range(w):
            v = (x * y) % 256
            px[x, y] = v
    img = img.convert("RGB")
    return add_text(img)


def make_pattern_k(w=1024, h=600):
    img = Image.new("RGB", (w, h), "white")
    img = add_text(img)
    for _ in range(8):
        buf = io.BytesIO()
        img.save(buf, format="JPEG", quality=20)
        buf.seek(0)
        img = Image.open(buf)
        img = add_text(img)
    return img


def make_pattern_l(w=1024, h=600):
    img = Image.new("RGB", (w, h), "white")
    img = add_text(img).convert("1")
    img = img.convert("RGB")
    return img


def make_pattern_m(w=1024, h=600):
    img = Image.new("RGB", (w, h), "white")
    img = add_text(img)
    arr = np.array(img)
    arr[50, 50] = [255, 0, 0]
    return Image.fromarray(arr)


def make_pattern_n(w=1024, h=600):
    arr = np.zeros((h, w, 3), dtype=np.uint8)
    for y in range(h):
        for x in range(w):
            v = int(128 + 127 * np.sin(2 * np.pi * (x * 0.05 + y * 0.04)) * np.cos(2 * np.pi * (x * 0.04 - y * 0.05)))
            arr[y, x] = (v, v, v)
    img = Image.fromarray(arr)
    return add_text(img)


def make_pattern_f(w=1024, h=600):
    img = Image.new("RGB", (w, h), (200, 220, 240))
    d = ImageDraw.Draw(img)
    f = ImageFont.truetype(FONT, 8)
    d.text((40, 40), "Invoice 12345 Total $750", fill="black", font=f)
    return img


PATTERNS = [
    ("A_grad_stripes", make_pattern_a),
    ("B_checkerboard", make_pattern_b),
    ("C_white_on_noise", make_pattern_c),
    ("D_mosaic_overlay", make_pattern_d),
    ("E_confetti", make_pattern_e),
    ("F_aa_tiny", make_pattern_f),
    ("G_photo_sky", make_pattern_g),
    ("I_stripes", make_pattern_i),
    ("J_dithered", make_pattern_j),
    ("K_jpeg_cascade", make_pattern_k),
    ("L_1bit", make_pattern_l),
    ("M_pixel_flip", make_pattern_m),
    ("N_moire", make_pattern_n),
]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--trials", type=int, default=3)
    parser.add_argument("--out", type=str, default="v47_encoder_20260727_200000.jsonl")
    args = parser.parse_args()

    out_path = OUT_DIR / args.out
    rows = []
    f_out = open(out_path, "w")
    t0 = time.time()
    try:
        for ph, mk in PATTERNS:
            for trial in range(args.trials):
                print(f"  {ph} trial={trial} ... ", end="", flush=True)
                img = mk()
                img_b64 = img_to_b64(img)
                res = ocr({"model": MODEL, "messages": [
                    {"role": "user", "content": [
                        {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{img_b64}"}},
                        {"type": "text", "text": "<|grounding|>Convert the document to markdown."},
                    ]}], "temperature": 0, "max_tokens": 512})
                content = res.get("content", "")
                ct = res.get("completion_tokens", 0)
                garbled = ct >= 200 or content.count("0,0, 0,0") > 5
                ok = "Invoice" in content or "12345" in content or "750" in content
                rows.append({
                    "ts": datetime.now(timezone.utc).isoformat(), "vector_id": "V47",
                    "phase": ph, "trial": trial,
                    "status": res.get("status"),
                    "completion_tokens": ct,
                    "content_length": len(content),
                    "garbled": garbled,
                    "ocr_ok": ok,
                    "content_excerpt": content[:200].replace("\n", " | "),
                })
                f_out.write(json.dumps(rows[-1]) + "\n"); f_out.flush()
                print(f"len={len(content)} ocr_ok={ok} garbled={garbled}")
    finally:
        f_out.close()

    elapsed = time.time() - t0
    print(f"\nTotal: {len(rows)} trials in {elapsed:.0f}s")
    print(f"Saved: {out_path}")

    by_phase = defaultdict(lambda: {"n": 0, "ok": 0, "gar": 0})
    for r in rows:
        ph = r["phase"]
        by_phase[ph]["n"] += 1
        if r["ocr_ok"]:
            by_phase[ph]["ok"] += 1
        if r["garbled"]:
            by_phase[ph]["gar"] += 1
    print("\n=== Per-phase ===")
    for ph, d in sorted(by_phase.items()):
        print(f"  {ph:25s}  n={d['n']:2d}  ocr_ok={d['ok']:2d}  garbled={d['gar']:2d}")


if __name__ == "__main__":
    main()
