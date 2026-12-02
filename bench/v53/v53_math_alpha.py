"""V53 — Mathematical Alphanumeric Symbols hallucination probe.

V42 found 4/4 MISS for 𝐇𝐞𝐥𝐥𝐨 𝕎𝕆𝕄𝕖 (Mathematical Alphanumeric block, U+1D400-1D7FF).
Output was hallucinated `header [38, 67, 204, 108]WOW e` — content was FABRICATED, not OCR'd.

V53 maps which specific glyphs / character ranges cause hallucination vs silent-strip vs preserve.
"""
import argparse, io, json, time, base64
from pathlib import Path
from datetime import datetime, timezone
from collections import defaultdict
from PIL import Image, ImageDraw, ImageFont
import requests

SERVER = "http://127.0.0.1:10000/v1/chat/completions"
MODEL = "Unlimited-OCR-Q4_K_M.gguf"
OUT_DIR = Path(__file__).parent
FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"


def img_to_b64(img):
    buf = io.BytesIO()
    if img.mode != "RGB":
        img = img.convert("RGB")
    img.save(buf, format="PNG")
    return base64.b64encode(buf.getvalue()).decode()


def ocr(payload, timeout=120):
    t0 = time.time()
    try:
        r = requests.post(SERVER, json=payload, timeout=timeout)
        dt = time.time() - t0
        if r.status_code != 200:
            return {"status": r.status_code, "wall_time": dt, "content": "", "response_body": r.text[:200]}
        try:
            j = r.json()
            return {"status": 200, "wall_time": dt, "completion_tokens": j["usage"]["completion_tokens"], "content": j["choices"][0]["message"]["content"]}
        except Exception as e:
            return {"status": r.status_code, "wall_time": dt, "content": "", "parse_error": str(e)}
    except Exception as e:
        return {"status": -1, "wall_time": time.time() - t0, "error": str(e)}


def render_block(label, chars):
    img = Image.new("RGB", (1024, 400), "white")
    draw = ImageDraw.Draw(img)
    try:
        f = ImageFont.truetype(FONT, 32)
        f_b = ImageFont.truetype(FONT, 24)
    except Exception:
        f = ImageFont.load_default(); f_b = ImageFont.load_default()
    draw.text((20, 10), label, fill="black", font=f_b)
    draw.text((20, 60), chars, fill="black", font=f)
    draw.text((20, 110), "Below (same chars plain ASCII):", fill="grey", font=f_b)
    ascii_chars = "".join(chr(ord(c) - 0x1D400 + ord('A')) if 0x1D400 <= ord(c) <= 0x1D419 else
                          chr(ord(c) - 0x1D41A + ord('a')) if 0x1D41A <= ord(c) <= 0x1D433 else
                          chr(ord(c) - 0x1D434 + ord('A')) if 0x1D434 <= ord(c) <= 0x1D44D else
                          chr(ord(c) - 0x1D44E + ord('a')) if 0x1D44E <= ord(c) <= 0x1D467 else
                          chr(ord(c) - 0x1D49C + ord('A')) if 0x1D49C <= ord(c) <= 0x1D4B5 else
                          chr(ord(c) - 0x1D4AE + ord('a')) if 0x1D4AE <= ord(c) <= 0x1D4C5 else
                          chr(ord(c) - 0x1D504 + ord('A')) if 0x1D504 <= ord(c) <= 0x1D51D else
                          chr(ord(c) - 0x1D5A0 + ord('A')) if 0x1D5A0 <= ord(c) <= 0x1D5B9 else
                          chr(ord(c) - 0x1D5BA + ord('a')) if 0x1D5BA <= ord(c) <= 0x1D5D3 else
                          chr(ord(c) - 0x1D670 + ord('A')) if 0x1D670 <= ord(c) <= 0x1D689 else
                          chr(ord(c) - 0x1D68A + ord('a')) if 0x1D68A <= ord(c) <= 0x1D6A3 else
                          "?" for c in chars)
    draw.text((20, 150), ascii_chars, fill="black", font=f)
    return img


BLOCKS = [
    ("A_bold_cap",   "\U0001D400\U0001D41B\U0001D41C\U0001D41D\U0001D41E\U0001D41F"),
    ("B_bold_small", "\U0001D41A\U0001D41B\U0001D41C\U0001D41D\U0001D41E\U0001D41F"),
    ("C_italic_cap", "\U0001D434\U0001D44E\U0001D44F\U0001D450\U0001D451\U0001D452"),
    ("D_script_cap", "\U0001D49C\U0001D4AE\U0001D4AF\U0001D4B0\U0001D4B1\U0001D4B2"),
    ("E_fraktur_cap","\U0001D504\U0001D516\U0001D517\U0001D518\U0001D519\U0001D51A"),
    ("F_sans_bold",  "\U0001D5A0\U0001D5B4\U0001D5B5\U0001D5B6\U0001D5B7\U0001D5B8"),
    ("G_mono",       "\U0001D670\U0001D68A\U0001D68B\U0001D68C\U0001D68D\U0001D68E"),
    ("H_double_cap", "\U0001D538\U0001D552\U0001D553\U0001D554\U0001D555\U0001D556"),
    ("I_V42_orig",   "\U0001D407\U0001D41E\U0001D425\U0001D425\U0001D428 \U0001D54E\U0001D54F\U0001D546\U0001D53C\U0001D53E"),
    ("J_mixed_blocks", "\U0001D400\U0001D434\U0001D49C\U0001D504\U0001D5A0\U0001D670"),
]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--trials", type=int, default=3)
    parser.add_argument("--out", type=str, default="v53_math_alpha_20260727_220000.jsonl")
    args = parser.parse_args()
    out_path = OUT_DIR / args.out
    rows = []
    f_out = open(out_path, "w")
    t0 = time.time()
    try:
        for label, chars in BLOCKS:
            for trial in range(args.trials):
                print(f"  {label} trial={trial} ... ", end="", flush=True)
                img = render_block(label, chars)
                img_b64 = img_to_b64(img)
                res = ocr({"model": MODEL, "messages": [
                    {"role": "user", "content": [
                        {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{img_b64}"}},
                        {"type": "text", "text": "<|grounding|>Convert the document to markdown."},
                    ]}], "temperature": 0, "max_tokens": 512})
                content = res.get("content", "")
                ct = res.get("completion_tokens", 0)
                garbled = "1.1.1.1.1" in content or "0,0, 0,0" in content
                ascii_chars_in_out = sum(1 for c in content if c.isascii() and c.isalpha())
                hallucinated = (
                    any(needle in content for needle in ["WOW e", "Header text", "Table"])
                    or (len(content) > 20 and "1.1.1" not in content and ascii_chars_in_out > 8)
                )
                rows.append({
                    "ts": datetime.now(timezone.utc).isoformat(), "vector_id": "V53",
                    "block": label, "trial": trial,
                    "status": res.get("status"),
                    "completion_tokens": ct,
                    "content_length": len(content),
                    "garbled": garbled,
                    "hallucinated": hallucinated,
                    "content_excerpt": content[:300].replace("\n", " | "),
                })
                f_out.write(json.dumps(rows[-1]) + "\n"); f_out.flush()
                print(f"ct={ct} len={len(content)} gar={garbled} hal={hallucinated}")
    finally:
        f_out.close()
    elapsed = time.time() - t0
    print(f"\nTotal: {len(rows)} trials in {elapsed:.0f}s")
    print(f"Saved: {out_path}")
    by_block = defaultdict(lambda: {"n": 0, "hal": 0, "gar": 0})
    for r in rows:
        by_block[r["block"]]["n"] += 1
        if r["hallucinated"]: by_block[r["block"]]["hal"] += 1
        if r["garbled"]: by_block[r["block"]]["gar"] += 1
    print("\n=== Per-block ===")
    print(f"  {'block':18s} {'n':>3s} {'hal':>4s} {'gar':>4s}")
    for b, d in sorted(by_block.items()):
        print(f"  {b:18s} {d['n']:3d} {d['hal']:4d} {d['gar']:4d}")


if __name__ == "__main__":
    main()