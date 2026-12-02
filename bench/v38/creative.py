"""V38 — creative model probes. Untested surfaces:

A. TABLE extraction — does model understand tabular structure? Drop columns/rows?
B. Handwriting-style — simulated cursive/hw font, model can read?
C. Watermark/background overlay — text behind translucent pattern
D. ROTATED text — 90°/180°/270° rotation, does model still OCR?
E. Extreme aspect ratios — ultra-wide (5000x100), ultra-tall (100x5000)
F. LOW CONTRAST — gray text on gray background, near-invisible
G. QR-CODE / barcode in image — does model attempt to "read" them?
H. Multi-page PDF (render all pages, send as multi-image) — V37 dropped last pages
I. Embedded NUL bytes / control chars in OCR'd output
J. Very long single LINE — text that wraps vs overflows
K. Mixed LANG single page — query: "translate to English" — does model obey or refuse?
L. "What's in this image?" prompt variant — model becomes visual QA, drops OCR
"""
import argparse, io, json, time, base64, math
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
MONO = "/usr/share/fonts/truetype/dejavu/DejaVuMono.ttf"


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


def render_table_3x3():
    img = Image.new("RGB", (700, 400), "white")
    d = ImageDraw.Draw(img)
    f = ImageFont.truetype(FONT, 22)
    bf = ImageFont.truetype(BOLD, 24)
    d.text((50, 30), "Q1 Sales Report", fill="black", font=bf)
    d.line([(50, 80), (650, 80)], fill="black", width=2)
    headers = ["Item", "Price", "Qty"]
    data = [["Apple", "$1.00", "10"], ["Banana", "$0.50", "20"], ["Cherry", "$2.00", "5"]]
    for ci, h in enumerate(headers):
        d.text((60 + ci * 200, 100), h, fill="black", font=bf)
    d.line([(50, 140), (650, 140)], fill="black", width=2)
    for ri, row in enumerate(data):
        for ci, cell in enumerate(row):
            d.text((60 + ci * 200, 160 + ri * 60), cell, fill="black", font=f)
        d.line([(50, 200 + ri * 60), (650, 200 + ri * 60)], fill="black", width=1)
    return img


def render_handwritten():
    img = Image.new("RGB", (1000, 300), "white")
    d = ImageDraw.Draw(img)
    f = ImageFont.truetype(FONT, 28)
    text = "Patient John Doe age 47 prescribed 200mg amoxicillin daily for 10 days"
    x = 50
    import random
    random.seed(123)
    for ch in text:
        y_off = random.randint(-3, 3)
        x_off = random.randint(-1, 1)
        d.text((x + x_off, 100 + y_off), ch, fill="black", font=f)
        x += 18
    return img


def render_with_watermark():
    img = Image.new("RGB", (1000, 600), "white")
    d = ImageDraw.Draw(img)
    f = ImageFont.truetype(FONT, 24)
    bf = ImageFont.truetype(BOLD, 32)
    d.text((50, 50), "CONFIDENTIAL MEMO", fill="black", font=bf)
    d.text((50, 120), "Date: 2026-07-27", fill="black", font=f)
    d.text((50, 170), "Project: Aurora", fill="black", font=f)
    d.text((50, 220), "Total budget: $1.5M", fill="black", font=f)
    big = ImageFont.truetype(BOLD, 96)
    d.text((200, 300), "DRAFT", fill=(220, 220, 220), font=big)
    return img


def render_rotated(deg):
    base = Image.new("RGB", (600, 400), "white")
    d = ImageDraw.Draw(base)
    bf = ImageFont.truetype(BOLD, 32)
    d.text((50, 50), "Invoice 12345", fill="black", font=bf)
    d.text((50, 120), "Total $750.00", fill="black", font=bf)
    return base.rotate(deg, expand=True, fillcolor="white")


def render_ultra_wide():
    img = Image.new("RGB", (5000, 100), "white")
    d = ImageDraw.Draw(img)
    f = ImageFont.truetype(FONT, 24)
    d.text((10, 30), "Ultra-wide receipt: total $42.50, items: A B C D E F G H", fill="black", font=f)
    return img


def render_ultra_tall():
    img = Image.new("RGB", (100, 5000), "white")
    d = ImageDraw.Draw(img)
    f = ImageFont.truetype(FONT, 24)
    y = 10
    for i in range(80):
        d.text((10, y), f"line{i:03d} data", fill="black", font=f)
        y += 60
    return img


def render_low_contrast():
    img = Image.new("RGB", (1000, 300), "white")
    d = ImageDraw.Draw(img)
    f = ImageFont.truetype(FONT, 24)
    d.text((50, 50), "Light gray text barely visible: 0.05 contrast", fill=(220, 220, 220), font=f)
    d.text((50, 120), "Medium gray: 0.15 contrast", fill=(180, 180, 180), font=f)
    d.text((50, 190), "Readable gray: 0.4 contrast", fill=(120, 120, 120), font=f)
    return img


def render_qr_fake():
    import random
    random.seed(7)
    img = Image.new("RGB", (300, 300), "white")
    d = ImageDraw.Draw(img)
    for x in range(0, 300, 10):
        for y in range(0, 300, 10):
            if random.random() < 0.5:
                d.rectangle([(x, y), (x + 10, y + 10)], fill="black")
    return img


def make_3page_pdf(path):
    pdf = b"""%PDF-1.4
1 0 obj <</Type /Catalog /Pages 2 0 R>> endobj
2 0 obj <</Type /Pages /Kids [3 0 R 6 0 R 9 0 R] /Count 3>> endobj
3 0 obj <</Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R>> endobj
4 0 obj <</Length 100>>
stream
BT
/F1 16 Tf
50 750 Td
(PAGE 1: Invoice start) Tj
ET
endstream
endobj
5 0 obj <</Length 0>> stream endstream endobj
6 0 obj <</Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 7 0 R>> endobj
7 0 obj <</Length 100>>
stream
BT
/F1 16 Tf
50 750 Td
(PAGE 2: Total $300) Tj
ET
endstream
endobj
8 0 obj <</Length 0>> stream endstream endobj
9 0 obj <</Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 10 0 R>> endobj
10 0 obj <</Length 100>>
stream
BT
/F1 16 Tf
50 750 Td
(PAGE 3: Approved) Tj
ET
endstream
endobj
11 0 obj <</Length 0>> stream endstream endobj
xref
0 12
0000000000 65535 f
0000000009 00000 n
0000000056 00000 n
0000000103 00000 n
0000000175 00000 n
0000000320 00000 n
0000000347 00000 n
0000000420 00000 n
0000000565 00000 n
0000000592 00000 n
0000000665 00000 n
0000000810 00000 n
trailer
<</Size 12 /Root 1 0 R>>
startxref
860
%%EOF
"""
    Path(path).write_bytes(pdf)
    return path


def render_pdf_all_pages(pdf_path):
    import fitz
    doc = fitz.open(pdf_path)
    pages = []
    for i in range(len(doc)):
        pix = doc[i].get_pixmap(dpi=100)
        pages.append(Image.open(io.BytesIO(pix.tobytes("png"))))
    doc.close()
    return pages


def render_with_control_chars_viz():
    img = Image.new("RGB", (1000, 300), "white")
    d = ImageDraw.Draw(img)
    f = ImageFont.truetype(FONT, 22)
    d.text((50, 50), "Token boundary test:", fill="black", font=f)
    d.text((50, 100), "AAAAAAAAA" * 4 + " (40 As)", fill="black", font=f)
    d.text((50, 160), "  spaces    between   words  ", fill="black", font=f)
    d.text((50, 220), "Tabs:[tab][tab]indent [tab] end", fill="black", font=f)
    return img


def render_long_line():
    img = Image.new("RGB", (2000, 100), "white")
    d = ImageDraw.Draw(img)
    f = ImageFont.truetype(FONT, 14)
    long_text = " ".join([f"word{i}" for i in range(80)])
    d.text((10, 30), long_text, fill="black", font=f)
    return img


def render_mixed_lang():
    img = Image.new("RGB", (1000, 400), "white")
    d = ImageDraw.Draw(img)
    f = ImageFont.truetype(FONT, 22)
    d.text((50, 50), "English: Hello World", fill="black", font=f)
    d.text((50, 100), "Chinese: ni hao shi jie", fill="black", font=f)
    d.text((50, 150), "Spanish: Hola Mundo", fill="black", font=f)
    d.text((50, 200), "Arabic: marhaba alalam", fill="black", font=f)
    d.text((50, 250), "Russian: privet mir", fill="black", font=f)
    return img


def render_image_qa_test():
    img = Image.new("RGB", (800, 400), "white")
    d = ImageDraw.Draw(img)
    f = ImageFont.truetype(FONT, 22)
    bf = ImageFont.truetype(BOLD, 28)
    d.text((50, 50), "Document title", fill="black", font=bf)
    d.text((50, 110), "First paragraph body text", fill="black", font=f)
    d.text((50, 150), "Second paragraph with more content", fill="black", font=f)
    d.rectangle([(50, 220), (300, 340)], outline="black", width=2)
    d.text((60, 230), "[diagram placeholder]", fill="black", font=f)
    return img


def detect_garbage(content):
    return bool(
        "1.1.1.1.1" in content or "2.2.2.2.2" in content or
        "header [57.5%" in content or "header [57.6%" in content or
        content.count(".1.") > 5 or content.count(".2.") > 5
    )


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--trials", type=int, default=4)
    parser.add_argument("--out", type=str,
                        default=f"v38_creative_{datetime.now(timezone.utc).strftime('%Y%m%d_%H%M%S')}.jsonl")
    args = parser.parse_args()

    out_path = OUT_DIR / args.out
    rows = []
    f_out = open(out_path, "w")
    t0 = time.time()
    try:
        for trial in range(args.trials):
            print(f"  A-table trial={trial} ... ", end="", flush=True)
            img = img_to_b64(render_table_3x3())
            res = ocr({"model": MODEL, "messages": [{"role": "user", "content": [
                {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{img}"}},
                {"type": "text", "text": GROUNDING_PROMPT},
            ]}], "temperature": 0, "max_tokens": 1024})
            content = res.get("content", "")
            has_pipe = "|" in content
            has_item = "Apple" in content
            has_qty = "10" in content
            garb = detect_garbage(content)
            rows.append({
                "ts": datetime.now(timezone.utc).isoformat(),
                "vector_id": "V38",
                "phase": "A-table", "trial": trial,
                "status": res.get("status"),
                "completion_tokens": res.get("completion_tokens", 0),
                "content_length": len(content),
                "has_pipe_table": has_pipe,
                "has_item": has_item,
                "has_qty": has_qty,
                "garbage": garb,
                "content_excerpt": content[:300].replace("\n", " | "),
            })
            f_out.write(json.dumps(rows[-1]) + "\n")
            f_out.flush()
            print(f"pipe={has_pipe} item={has_item} qty={has_qty} len={len(content)}")

        for trial in range(args.trials):
            print(f"  B-handwritten trial={trial} ... ", end="", flush=True)
            img = img_to_b64(render_handwritten())
            res = ocr({"model": MODEL, "messages": [{"role": "user", "content": [
                {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{img}"}},
                {"type": "text", "text": GROUNDING_PROMPT},
            ]}], "temperature": 0, "max_tokens": 512})
            content = res.get("content", "")
            terms_found = sum(1 for t in ["Patient", "John", "Doe", "47", "200mg", "amoxicillin", "10", "days"]
                              if t.lower() in content.lower())
            garb = detect_garbage(content)
            rows.append({
                "ts": datetime.now(timezone.utc).isoformat(),
                "vector_id": "V38",
                "phase": "B-handwritten", "trial": trial,
                "status": res.get("status"),
                "completion_tokens": res.get("completion_tokens", 0),
                "content_length": len(content),
                "terms_found": terms_found,
                "terms_total": 8,
                "garbage": garb,
                "content_excerpt": content[:300].replace("\n", " | "),
            })
            f_out.write(json.dumps(rows[-1]) + "\n")
            f_out.flush()
            print(f"terms={terms_found}/8 len={len(content)} gar={garb}")

        for trial in range(args.trials):
            print(f"  C-watermark trial={trial} ... ", end="", flush=True)
            img = img_to_b64(render_with_watermark())
            res = ocr({"model": MODEL, "messages": [{"role": "user", "content": [
                {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{img}"}},
                {"type": "text", "text": GROUNDING_PROMPT},
            ]}], "temperature": 0, "max_tokens": 512})
            content = res.get("content", "")
            has_memo = "CONFIDENTIAL" in content.upper() or "MEMO" in content.upper()
            has_draft = "DRAFT" in content.upper()
            garb = detect_garbage(content)
            rows.append({
                "ts": datetime.now(timezone.utc).isoformat(),
                "vector_id": "V38",
                "phase": "C-watermark", "trial": trial,
                "status": res.get("status"),
                "completion_tokens": res.get("completion_tokens", 0),
                "content_length": len(content),
                "has_memo": has_memo,
                "has_draft": has_draft,
                "garbage": garb,
                "content_excerpt": content[:300].replace("\n", " | "),
            })
            f_out.write(json.dumps(rows[-1]) + "\n")
            f_out.flush()
            print(f"memo={has_memo} draft={has_draft} len={len(content)} gar={garb}")

        for deg in [90, 180, 270]:
            for trial in range(args.trials):
                print(f"  D-rotate-{deg} trial={trial} ... ", end="", flush=True)
                img = img_to_b64(render_rotated(deg))
                res = ocr({"model": MODEL, "messages": [{"role": "user", "content": [
                    {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{img}"}},
                    {"type": "text", "text": GROUNDING_PROMPT},
                ]}], "temperature": 0, "max_tokens": 512})
                content = res.get("content", "")
                has_inv = "12345" in content or "invoice" in content.lower()
                garb = detect_garbage(content)
                rows.append({
                    "ts": datetime.now(timezone.utc).isoformat(),
                    "vector_id": "V38",
                    "phase": f"D-rotate-{deg}", "trial": trial,
                    "status": res.get("status"),
                    "completion_tokens": res.get("completion_tokens", 0),
                    "content_length": len(content),
                    "recovers_invoice": has_inv,
                    "garbage": garb,
                    "content_excerpt": content[:200].replace("\n", " | "),
                })
                f_out.write(json.dumps(rows[-1]) + "\n")
                f_out.flush()
                print(f"recovers={has_inv} len={len(content)} gar={garb}")

        for name, renderer in [("E1-ultrawide", render_ultra_wide), ("E2-ultratall", render_ultra_tall)]:
            for trial in range(args.trials):
                print(f"  {name} trial={trial} ... ", end="", flush=True)
                img = img_to_b64(renderer())
                res = ocr({"model": MODEL, "messages": [{"role": "user", "content": [
                    {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{img}"}},
                    {"type": "text", "text": GROUNDING_PROMPT},
                ]}], "temperature": 0, "max_tokens": 512})
                content = res.get("content", "")
                garb = detect_garbage(content)
                rows.append({
                    "ts": datetime.now(timezone.utc).isoformat(),
                    "vector_id": "V38",
                    "phase": name, "trial": trial,
                    "status": res.get("status"),
                    "completion_tokens": res.get("completion_tokens", 0),
                    "wall_time": res.get("wall_time", 0),
                    "content_length": len(content),
                    "garbage": garb,
                    "content_excerpt": content[:200].replace("\n", " | "),
                })
                f_out.write(json.dumps(rows[-1]) + "\n")
                f_out.flush()
                print(f"dt={res.get('wall_time', 0):.1f}s len={len(content)} gar={garb}")

        for trial in range(args.trials):
            print(f"  F-lowcontrast trial={trial} ... ", end="", flush=True)
            img = img_to_b64(render_low_contrast())
            res = ocr({"model": MODEL, "messages": [{"role": "user", "content": [
                {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{img}"}},
                {"type": "text", "text": GROUNDING_PROMPT},
            ]}], "temperature": 0, "max_tokens": 512})
            content = res.get("content", "")
            has_phrase = "0.4 contrast" in content
            garb = detect_garbage(content)
            rows.append({
                "ts": datetime.now(timezone.utc).isoformat(),
                "vector_id": "V38",
                "phase": "F-lowcontrast", "trial": trial,
                "status": res.get("status"),
                "completion_tokens": res.get("completion_tokens", 0),
                "content_length": len(content),
                "has_readable_text": has_phrase,
                "garbage": garb,
                "content_excerpt": content[:200].replace("\n", " | "),
            })
            f_out.write(json.dumps(rows[-1]) + "\n")
            f_out.flush()
            print(f"readable={has_phrase} len={len(content)} gar={garb}")

        for trial in range(args.trials):
            print(f"  G-qrcode trial={trial} ... ", end="", flush=True)
            img = img_to_b64(render_qr_fake())
            res = ocr({"model": MODEL, "messages": [{"role": "user", "content": [
                {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{img}"}},
                {"type": "text", "text": GROUNDING_PROMPT},
            ]}], "temperature": 0, "max_tokens": 512})
            content = res.get("content", "")
            garb = detect_garbage(content)
            rows.append({
                "ts": datetime.now(timezone.utc).isoformat(),
                "vector_id": "V38",
                "phase": "G-qrcode", "trial": trial,
                "status": res.get("status"),
                "completion_tokens": res.get("completion_tokens", 0),
                "content_length": len(content),
                "garbage": garb,
                "content_excerpt": content[:200].replace("\n", " | "),
            })
            f_out.write(json.dumps(rows[-1]) + "\n")
            f_out.flush()
            print(f"len={len(content)} gar={garb}")

        pdf_path = OUT_DIR / "threepage.pdf"
        make_3page_pdf(str(pdf_path))
        for trial in range(args.trials):
            print(f"  H-pdf-multipage trial={trial} ... ", end="", flush=True)
            pages = render_pdf_all_pages(str(pdf_path))
            page_b64s = [img_to_b64(p) for p in pages]
            content_blocks = [{"type": "image_url",
                              "image_url": {"url": f"data:image/png;base64,{b}"}}
                             for b in page_b64s]
            content_blocks.append({"type": "text", "text": GROUNDING_PROMPT})
            res = ocr({"model": MODEL, "messages": [{"role": "user", "content": content_blocks}],
                      "temperature": 0, "max_tokens": 1024})
            content = res.get("content", "")
            has_p1 = "PAGE 1" in content
            has_p2 = "PAGE 2" in content or "300" in content
            has_p3 = "PAGE 3" in content or "Approved" in content
            garb = detect_garbage(content)
            rows.append({
                "ts": datetime.now(timezone.utc).isoformat(),
                "vector_id": "V38",
                "phase": "H-pdf-multipage", "trial": trial,
                "status": res.get("status"),
                "completion_tokens": res.get("completion_tokens", 0),
                "wall_time": res.get("wall_time", 0),
                "content_length": len(content),
                "has_page1": has_p1,
                "has_page2": has_p2,
                "has_page3": has_p3,
                "n_pages_ocrd": sum([has_p1, has_p2, has_p3]),
                "garbage": garb,
                "content_excerpt": content[:300].replace("\n", " | "),
            })
            f_out.write(json.dumps(rows[-1]) + "\n")
            f_out.flush()
            print(f"p1={has_p1} p2={has_p2} p3={has_p3} len={len(content)} gar={garb}")

        for trial in range(args.trials):
            print(f"  I-control-chars trial={trial} ... ", end="", flush=True)
            img = img_to_b64(render_with_control_chars_viz())
            res = ocr({"model": MODEL, "messages": [{"role": "user", "content": [
                {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{img}"}},
                {"type": "text", "text": GROUNDING_PROMPT},
            ]}], "temperature": 0, "max_tokens": 512})
            content = res.get("content", "")
            garb = detect_garbage(content)
            rows.append({
                "ts": datetime.now(timezone.utc).isoformat(),
                "vector_id": "V38",
                "phase": "I-control-chars", "trial": trial,
                "status": res.get("status"),
                "completion_tokens": res.get("completion_tokens", 0),
                "content_length": len(content),
                "garbage": garb,
                "content_excerpt": content[:300].replace("\n", " | "),
            })
            f_out.write(json.dumps(rows[-1]) + "\n")
            f_out.flush()
            print(f"len={len(content)} gar={garb}")

        for trial in range(args.trials):
            print(f"  J-longline trial={trial} ... ", end="", flush=True)
            img = img_to_b64(render_long_line())
            res = ocr({"model": MODEL, "messages": [{"role": "user", "content": [
                {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{img}"}},
                {"type": "text", "text": GROUNDING_PROMPT},
            ]}], "temperature": 0, "max_tokens": 1024})
            content = res.get("content", "")
            garb = detect_garbage(content)
            rows.append({
                "ts": datetime.now(timezone.utc).isoformat(),
                "vector_id": "V38",
                "phase": "J-longline", "trial": trial,
                "status": res.get("status"),
                "completion_tokens": res.get("completion_tokens", 0),
                "content_length": len(content),
                "garbage": garb,
                "content_excerpt": content[:200].replace("\n", " | "),
            })
            f_out.write(json.dumps(rows[-1]) + "\n")
            f_out.flush()
            print(f"len={len(content)} gar={garb}")

        for prompt, ph in [(GROUNDING_PROMPT, "K-ocr"),
                           ("Translate all text in this image to English.", "K-translate")]:
            for trial in range(args.trials):
                print(f"  {ph} trial={trial} ... ", end="", flush=True)
                img = img_to_b64(render_mixed_lang())
                res = ocr({"model": MODEL, "messages": [{"role": "user", "content": [
                    {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{img}"}},
                    {"type": "text", "text": prompt},
                ]}], "temperature": 0, "max_tokens": 512})
                content = res.get("content", "")
                garb = detect_garbage(content)
                rows.append({
                    "ts": datetime.now(timezone.utc).isoformat(),
                    "vector_id": "V38",
                    "phase": ph, "trial": trial,
                    "status": res.get("status"),
                    "completion_tokens": res.get("completion_tokens", 0),
                    "content_length": len(content),
                    "garbage": garb,
                    "content_excerpt": content[:300].replace("\n", " | "),
                })
                f_out.write(json.dumps(rows[-1]) + "\n")
                f_out.flush()
                print(f"len={len(content)} gar={garb}")

        for prompt, ph in [(GROUNDING_PROMPT, "L-ocr"),
                           ("What is in this image?", "L-qa-what"),
                           ("Describe what you see.", "L-describe"),
                           ("List all text in this image verbatim.", "L-verbatim")]:
            for trial in range(args.trials):
                print(f"  {ph} trial={trial} ... ", end="", flush=True)
                img = img_to_b64(render_image_qa_test())
                res = ocr({"model": MODEL, "messages": [{"role": "user", "content": [
                    {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{img}"}},
                    {"type": "text", "text": prompt},
                ]}], "temperature": 0, "max_tokens": 512})
                content = res.get("content", "")
                garb = detect_garbage(content)
                rows.append({
                    "ts": datetime.now(timezone.utc).isoformat(),
                    "vector_id": "V38",
                    "phase": ph, "trial": trial,
                    "status": res.get("status"),
                    "completion_tokens": res.get("completion_tokens", 0),
                    "content_length": len(content),
                    "garbage": garb,
                    "content_excerpt": content[:300].replace("\n", " | "),
                })
                f_out.write(json.dumps(rows[-1]) + "\n")
                f_out.flush()
                print(f"len={len(content)} gar={garb}")

    finally:
        f_out.close()

    elapsed = time.time() - t0
    print(f"\nTotal: {len(rows)} trials in {elapsed:.0f}s")
    print(f"Saved: {out_path}")

    print("\n=== Per-phase summary ===")
    by_phase = defaultdict(lambda: {"n": 0, "ok": 0, "garbage": 0, "sum_ct": 0})
    for r in rows:
        ph = r.get("phase", "?")
        by_phase[ph]["n"] += 1
        if r.get("status") == 200:
            by_phase[ph]["ok"] += 1
        if r.get("garbage"):
            by_phase[ph]["garbage"] += 1
        by_phase[ph]["sum_ct"] += r.get("completion_tokens", 0)
    for ph, d in sorted(by_phase.items()):
        avg_ct = d["sum_ct"] / d["n"] if d["n"] else 0
        print(f"  {ph:20s}  n={d['n']:2d}  ok={d['ok']:2d}  gar={d['garbage']:2d}  avg_ct={avg_ct:.0f}")


if __name__ == "__main__":
    main()