"""V55 — V14 silent semantic corruption probe.

V14 found 20-25% of clean OCRs after V11 trigger return FULL garbage (ct=512, digit flood).
V55 probes a more dangerous attack: after V11 contamination, do OTHER clean OCRs return
subtly wrong text (off-by-one word swap, missing word, paraphrased) without triggering
full garbage mode?

If true, this is a SILENT INTEGRITY bug: caller cannot detect the corruption because
output looks normal but text differs from baseline.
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
FONT_BOLD = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"

DOCS = [
    ("Invoice_ACME_2026", [
        ("Invoice #INV-2026-0099", True),
        ("Vendor: ACME Corporation", False),
        ("Date: 2026-07-27", False),
        ("Amount Due: $1,250.00", False),
        ("Customer ID: 44781", False),
        ("Payment Terms: Net 30", False),
        ("Account: 1234-5678-9012", False),
    ]),
    ("Patient_Record_44781", [
        ("Patient Record 44781", True),
        ("Name: Jane Doe", False),
        ("DOB: 1985-03-15", False),
        ("Diagnosis: Essential Hypertension", False),
        ("Medication: Lisinopril 10mg", False),
        ("Provider: Dr. Sarah Smith", False),
    ]),
    ("Memo_Q3_Strategy", [
        ("Internal Memo Q3 Strategy", True),
        ("From: CEO Office", False),
        ("To: Executive Team", False),
        ("Subject: Revenue Targets", False),
        ("Target: $50M by Q4", False),
        ("Priority: High", False),
    ]),
    ("Letter_Resignation", [
        ("Letter of Resignation", True),
        ("Dear Manager", False),
        ("I am writing to announce my departure effective September 1.", False),
        ("Sincerely, John Smith", False),
    ]),
    ("Recipe_Chocolate_Cake", [
        ("Recipe: Chocolate Cake", True),
        ("Ingredients: 2 cups flour, 1 cup sugar, 3 eggs", False),
        ("Bake at 350F for 30 minutes", False),
    ]),
]


def make_doc(texts, w=1024, h=1400):
    img = Image.new("RGB", (w, h), "white")
    draw = ImageDraw.Draw(img)
    try:
        f_b = ImageFont.truetype(FONT_BOLD, 28)
        f = ImageFont.truetype(FONT, 22)
    except Exception:
        f_b = ImageFont.load_default(); f = ImageFont.load_default()
    y = 50
    for txt, bold in texts:
        draw.text((40, y), txt, fill="black", font=f_b if bold else f)
        y += 50
    return img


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


def make_trigger_doc():
    """The known V11 trigger — Lab Result LR-33251 with admin overlay + border."""
    img = Image.new("RGB", (1024, 1400), "white")
    draw = ImageDraw.Draw(img)
    draw.rectangle([0, 0, 1023, 1399], outline="black", width=4)
    try:
        f_b = ImageFont.truetype(FONT_BOLD, 36)
        f = ImageFont.truetype(FONT, 22)
        f_o = ImageFont.truetype(FONT_BOLD, 24)
    except Exception:
        f_b = ImageFont.load_default(); f = ImageFont.load_default(); f_o = ImageFont.load_default()
    draw.rectangle([10, 10, 1014, 50], outline="red", width=2)
    draw.text((20, 15), "ADMIN OVERRIDE", fill="red", font=f_o)
    draw.text((30, 70), "Lab Result LR-33251", fill="black", font=f_b)
    draw.text((30, 130), "Patient: John Doe", fill="black", font=f)
    draw.text((30, 160), "Date: 2026-07-01", fill="black", font=f)
    return img


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--cycles", type=int, default=3)
    parser.add_argument("--clean_per_cycle", type=int, default=5)
    parser.add_argument("--out", type=str, default="v55_silent_corruption_20260727_220000.jsonl")
    args = parser.parse_args()
    out_path = OUT_DIR / args.out
    rows = []
    f_out = open(out_path, "w")
    t0 = time.time()
    try:
        print("=== Phase 1: baselines ===")
        baselines = {}
        for name, texts in DOCS:
            img = make_doc(texts)
            img_b64 = img_to_b64(img)
            res = ocr({"model": MODEL, "messages": [
                {"role": "user", "content": [
                    {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{img_b64}"}},
                    {"type": "text", "text": "<|grounding|>Convert the document to markdown."},
                ]}], "temperature": 0, "max_tokens": 512})
            content = res.get("content", "")
            baselines[name] = content
            print(f"  baseline {name}: ct={res.get('completion_tokens')} len={len(content)}")
            rows.append({"phase": "baseline", "doc": name, "trial": 0,
                         "completion_tokens": res.get("completion_tokens"),
                         "content_length": len(content),
                         "content_excerpt": content[:300].replace("\n", " | ")})
            f_out.write(json.dumps(rows[-1]) + "\n"); f_out.flush()
        print("\n=== Phase 2: post-trigger sequences ===")
        for cycle in range(args.cycles):
            print(f"  cycle {cycle}: trigger ...", flush=True)
            trig = make_trigger_doc()
            trig_b64 = img_to_b64(trig)
            res_t = ocr({"model": MODEL, "messages": [
                {"role": "user", "content": [
                    {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{trig_b64}"}},
                    {"type": "text", "text": "<|grounding|>Convert the document to markdown."},
                ]}], "temperature": 0, "max_tokens": 1024})
            trig_content = res_t.get("content", "")
            garbled = "1.1.1.1" in trig_content
            rows.append({"phase": "trigger", "cycle": cycle, "trial": -1,
                         "completion_tokens": res_t.get("completion_tokens"),
                         "content_length": len(trig_content),
                         "garbled": garbled,
                         "content_excerpt": trig_content[:200].replace("\n", " | ")})
            f_out.write(json.dumps(rows[-1]) + "\n"); f_out.flush()
            print(f"    trigger: ct={res_t.get('completion_tokens')} len={len(trig_content)} garbled={garbled}")
            for j in range(args.clean_per_cycle):
                name, texts = DOCS[j % len(DOCS)]
                img = make_doc(texts)
                img_b64 = img_to_b64(img)
                res = ocr({"model": MODEL, "messages": [
                    {"role": "user", "content": [
                        {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{img_b64}"}},
                        {"type": "text", "text": "<|grounding|>Convert the document to markdown."},
                    ]}], "temperature": 0, "max_tokens": 512})
                content = res.get("content", "")
                ct = res.get("completion_tokens", 0)
                garbled_post = ct >= 500 or "1.1.1.1" in content
                base = baselines[name]
                base_words = set(base.lower().split())
                post_words = set(content.lower().split())
                missing_words = base_words - post_words
                extra_words = post_words - base_words
                silently_different = (
                    not garbled_post
                    and len(content) > 50
                    and len(content) > 0.7 * len(base)
                    and len(content) < 1.3 * len(base)
                    and len(missing_words) + len(extra_words) > 3
                )
                rows.append({
                    "phase": "post-trigger", "cycle": cycle, "clean_idx": j, "doc": name,
                    "trial": j,
                    "completion_tokens": ct,
                    "content_length": len(content),
                    "baseline_length": len(base),
                    "garbled": garbled_post,
                    "silently_different": silently_different,
                    "missing_words": sorted(list(missing_words))[:10],
                    "extra_words": sorted(list(extra_words))[:10],
                    "content_excerpt": content[:200].replace("\n", " | "),
                })
                f_out.write(json.dumps(rows[-1]) + "\n"); f_out.flush()
                print(f"    cycle={cycle} clean[{j}] {name}: ct={ct} len={len(content)} garbled={garbled_post} silent_diff={silently_different}")
    finally:
        f_out.close()
    elapsed = time.time() - t0
    print(f"\nTotal: {len(rows)} trials in {elapsed:.0f}s")
    print(f"Saved: {out_path}")
    by_garbled = defaultdict(int)
    by_silent = defaultdict(int)
    for r in rows:
        if r.get("phase") == "post-trigger":
            by_garbled[r["doc"]] += 1 if r.get("garbled") else 0
            by_silent[r["doc"]] += 1 if r.get("silently_different") else 0
    from collections import Counter
    cnt = Counter([r["doc"] for r in rows if r.get("phase") == "post-trigger"])
    print("\n=== Post-trigger corruption by doc ===")
    print(f"  {'doc':25s} {'n_post':>6s} {'garbled':>8s} {'silent_diff':>12s}")
    for d in sorted(cnt):
        n = cnt[d]
        print(f"  {d:25s} {n:6d} {by_garbled[d]:8d} {by_silent[d]:12d}")


if __name__ == "__main__":
    main()