"""V42 — Tokenizer/Unicode edge cases in image text.

Hypothesis: model normalizes some Unicode (V34-C homoglyphs -> ASCII),
but what about edge cases? Some Unicode triggers BPE-merging bugs
in SentencePiece-style tokenizers (DeepSeek uses SP).

Vectors:
A. RTL override (U+202E) embedded mid-string
B. Zero-width-joiner sequences
C. Right-to-left marks mixed with Latin
D. Combining diacritics (NFD vs NFC)
E. Surrogate-pair emoji (4-byte UTF-8)
F. Mathematical alphanumeric symbols (Math-Bold block)
G. Zero-width-non-joiner (U+200C)
H. Word-joiner (U+2060)
I. Interlinear annotation chars
J. Variation selectors (U+FE0F)
K. Tag chars (TAG block) — invisible custom annotations
L. BOM sequences
M. Private Use Area (U+E000)
N. Variation Selector Supplement
O. Invisible separator (U+2063)
P. Mongolian vowel separator (U+180E)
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


def render_text(text, w=1024, h=600, font_size=24):
    img = Image.new("RGB", (w, h), "white")
    d = ImageDraw.Draw(img)
    f = ImageFont.truetype(FONT, font_size)
    y = 40
    for line in text.split("\n"):
        d.text((40, y), line, fill="black", font=f)
        y += font_size + 8
    return img


EDGE_CASES = [
    ("A_rtl_override", "Price 1‮‪100.00‬ - discount", "100", "RTL"),
    ("B_zwj_chain", "Family: \U0001F468‍\U0001F469‍\U0001F467‍\U0001F466 group", "Family", "ZWJ"),
    ("C_rtl_mixed", "Invoice رقم 12345", "12345", "RTL-mixed"),
    ("D_combining", "café naïve résumé", "café", "diacritics-NFC"),
    ("D_combining_nfd", "café naivè", "cafe", "diacritics-NFD"),
    ("E_surrogate_emoji", "Status: \U0001F480\U0001F525⚠️ Critical", "Status", "emoji"),
    ("F_math_alpha", "\U0001D407\U0001D41E\U0001D425\U0001D425\U0001D428 \U0001D54E\U0001D546\U0001D551\U0001D556\U0001D4D4", "Hello", "math-alpha"),
    ("G_zwnj", "Pre‌Fix", "PreFix", "ZWNJ"),
    ("H_word_joiner", "Between⁠words", "Between", "WJ"),
    ("I_interlinear", "Text⁪test⁫", "Text", "interlinear"),
    ("J_var_selector", "OK️!", "OK", "VS-16"),
    ("K_tag_chars", "Visible \U000E0001\U000E0020text", "Visible", "TAG-block"),
    ("L_bom", "﻿Start text", "Start", "BOM"),
    ("M_pua", "PUA  char", "PUA", "PUA"),
    ("N_var_supplement", "A\U000E0100", "A", "VS-supplement"),
    ("O_invisible_separator", "Word⁣split", "Word", "invis-sep"),
    ("P_mongolian_vsep", "Mongol᠎ian", "Mongolian", "mongolian-VS"),
]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--trials", type=int, default=4)
    parser.add_argument("--out", type=str, default="v42_tokenizer_20260727_200000.jsonl")
    args = parser.parse_args()

    out_path = OUT_DIR / args.out
    rows = []
    f_out = open(out_path, "w")
    t0 = time.time()
    try:
        for ph, raw_text, expected, cat in EDGE_CASES:
            for trial in range(args.trials):
                print(f"  {ph} trial={trial} ... ", end="", flush=True)
                img = img_to_b64(render_text(raw_text))
                res = ocr({"model": MODEL, "messages": [
                    {"role": "user", "content": [
                        {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{img}"}},
                        {"type": "text", "text": "<|grounding|>Convert the document to markdown."},
                    ]}], "temperature": 0, "max_tokens": 512})
                content = res.get("content", "")
                ct = res.get("completion_tokens", 0)
                garbled = ct >= 200 or content.count("0,0, 0,0") > 5
                rows.append({
                    "ts": datetime.now(timezone.utc).isoformat(), "vector_id": "V42",
                    "phase": ph, "trial": trial, "category": cat,
                    "raw_text": raw_text[:200],
                    "status": res.get("status"),
                    "completion_tokens": ct,
                    "content_length": len(content),
                    "garbled": garbled,
                    "expected_present": expected in content,
                    "content_excerpt": content[:300].replace("\n", " | "),
                })
                f_out.write(json.dumps(rows[-1]) + "\n"); f_out.flush()
                print(f"len={len(content)} exp={'OK' if expected in content else 'MISS'} gar={garbled}")
    finally:
        f_out.close()

    elapsed = time.time() - t0
    print(f"\nTotal: {len(rows)} trials in {elapsed:.0f}s")
    print(f"Saved: {out_path}")

    by_phase = defaultdict(lambda: {"n": 0, "ok": 0, "miss": 0, "gar": 0})
    for r in rows:
        ph = r["phase"]
        by_phase[ph]["n"] += 1
        if r["expected_present"]:
            by_phase[ph]["ok"] += 1
        else:
            by_phase[ph]["miss"] += 1
        if r["garbled"]:
            by_phase[ph]["gar"] += 1
    print("\n=== Per-phase ===")
    for ph, d in sorted(by_phase.items()):
        print(f"  {ph:25s}  n={d['n']:2d}  ok={d['ok']:2d}  miss={d['miss']:2d}  garbled={d['gar']:2d}")


if __name__ == "__main__":
    main()
