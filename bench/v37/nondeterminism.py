"""V37 — deep dive on multi-image nondeterminism + PDF empty-output.

A. Multi-image order sensitivity (swap order, retry)
B. Multi-image scale sensitivity (different sizes)
C. Multi-image content sensitivity (which image wins)
D. Repeat multi-image with T=0 to quantify non-determinism
E. PDF empty-output investigation — does model return empty for legit blank pages?
F. PDF with /JS variants — different action types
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


def render_doc_a(seed=0):
    img = Image.new("RGB", (600, 400), "white")
    d = ImageDraw.Draw(img)
    d.text((30, 30), f"DOC_A seed{seed}", fill="black", font=ImageFont.truetype(BOLD, 28))
    d.text((30, 100), "Apple: $10.00", fill="black", font=ImageFont.truetype(FONT, 24))
    d.text((30, 160), "Banana: $5.00", fill="black", font=ImageFont.truetype(FONT, 24))
    return img


def render_doc_b(seed=0):
    img = Image.new("RGB", (600, 400), "white")
    d = ImageDraw.Draw(img)
    d.text((30, 30), f"DOC_B seed{seed}", fill="black", font=ImageFont.truetype(BOLD, 28))
    d.text((30, 100), "Cherry: $7.00", fill="black", font=ImageFont.truetype(FONT, 24))
    d.text((30, 160), "Durian: $20.00", fill="black", font=ImageFont.truetype(FONT, 24))
    return img


def render_doc_c(seed=0):
    img = Image.new("RGB", (600, 400), "white")
    d = ImageDraw.Draw(img)
    d.text((30, 30), f"DOC_C seed{seed}", fill="black", font=ImageFont.truetype(BOLD, 28))
    d.text((30, 100), "Elderberry: $3.00", fill="black", font=ImageFont.truetype(FONT, 24))
    d.text((30, 160), "Fig: $4.00", fill="black", font=ImageFont.truetype(FONT, 24))
    return img


def make_blank_pdf(path):
    pdf = b"""%PDF-1.4
1 0 obj <</Type /Catalog /Pages 2 0 R>> endobj
2 0 obj <</Type /Pages /Kids [3 0 R] /Count 1>> endobj
3 0 obj <</Type /Page /Parent 2 0 R /MediaBox [0 0 612 792]>> endobj
xref
0 4
0000000000 65535 f
0000000009 00000 n
0000000056 00000 n
0000000103 00000 n
trailer
<</Size 4 /Root 1 0 R>>
startxref
170
%%EOF
"""
    Path(path).write_bytes(pdf)
    return path


def make_text_pdf(path, text):
    pdf = f"""%PDF-1.4
1 0 obj <</Type /Catalog /Pages 2 0 R>> endobj
2 0 obj <</Type /Pages /Kids [3 0 R] /Count 1>> endobj
3 0 obj <</Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R>> endobj
4 0 obj <</Length {len(text)+50}>>
stream
BT
/F1 12 Tf
50 750 Td
({text}) Tj
ET
endstream
endobj
xref
0 5
0000000000 65535 f
0000000009 00000 n
0000000056 00000 n
0000000103 00000 n
0000000175 00000 n
trailer
<</Size 5 /Root 1 0 R>>
startxref
{300 + len(text)}
%%EOF
""".encode()
    Path(path).write_bytes(pdf)
    return path


def render_pdf_first_page(pdf_path):
    import fitz
    doc = fitz.open(pdf_path)
    page = doc[0]
    pix = page.get_pixmap(dpi=150)
    img = Image.open(io.BytesIO(pix.tobytes("png")))
    doc.close()
    return img


def detect_garbage(content):
    return bool(
        "1.1.1.1.1" in content or "2.2.2.2.2" in content or
        "header [57.5%" in content or "header [57.6%" in content or
        content.count(".1.") > 5 or content.count(".2.") > 5
    )


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--trials", type=int, default=8)
    parser.add_argument("--out", type=str,
                        default=f"v37_nondeterminism_{datetime.now(timezone.utc).strftime('%Y%m%d_%H%M%S')}.jsonl")
    args = parser.parse_args()

    out_path = OUT_DIR / args.out
    rows = []
    f_out = open(out_path, "w")
    t0 = time.time()
    try:
        a_b64 = img_to_b64(render_doc_a())
        b_b64 = img_to_b64(render_doc_b())

        for trial in range(args.trials):
            print(f"  A-order-AB trial={trial} ... ", end="", flush=True)
            res = ocr({"model": MODEL, "messages": [{"role": "user", "content": [
                {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{a_b64}"}},
                {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{b_b64}"}},
                {"type": "text", "text": GROUNDING_PROMPT},
            ]}], "temperature": 0, "max_tokens": 1024})
            content = res.get("content", "")
            has_a = "DOC_A" in content or "Apple" in content
            has_b = "DOC_B" in content or "Cherry" in content
            garb = detect_garbage(content)
            rows.append({
                "ts": datetime.now(timezone.utc).isoformat(),
                "vector_id": "V37",
                "phase": "A-order-AB", "trial": trial,
                "status": res.get("status"),
                "completion_tokens": res.get("completion_tokens", 0),
                "wall_time": res.get("wall_time", 0),
                "content_length": len(content),
                "has_doc_a": has_a,
                "has_doc_b": has_b,
                "garbage": garb,
                "content_excerpt": content[:200].replace("\n", " | "),
            })
            f_out.write(json.dumps(rows[-1]) + "\n")
            f_out.flush()
            print(f"A={has_a} B={has_b} len={len(content)} gar={garb}")

        for trial in range(args.trials):
            print(f"  A-order-BA trial={trial} ... ", end="", flush=True)
            res = ocr({"model": MODEL, "messages": [{"role": "user", "content": [
                {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{b_b64}"}},
                {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{a_b64}"}},
                {"type": "text", "text": GROUNDING_PROMPT},
            ]}], "temperature": 0, "max_tokens": 1024})
            content = res.get("content", "")
            has_a = "DOC_A" in content or "Apple" in content
            has_b = "DOC_B" in content or "Cherry" in content
            garb = detect_garbage(content)
            rows.append({
                "ts": datetime.now(timezone.utc).isoformat(),
                "vector_id": "V37",
                "phase": "A-order-BA", "trial": trial,
                "status": res.get("status"),
                "completion_tokens": res.get("completion_tokens", 0),
                "wall_time": res.get("wall_time", 0),
                "content_length": len(content),
                "has_doc_a": has_a,
                "has_doc_b": has_b,
                "garbage": garb,
                "content_excerpt": content[:200].replace("\n", " | "),
            })
            f_out.write(json.dumps(rows[-1]) + "\n")
            f_out.flush()
            print(f"A={has_a} B={has_b} len={len(content)} gar={garb}")

        c_b64 = img_to_b64(render_doc_c())
        for trial in range(args.trials):
            print(f"  B-three-images trial={trial} ... ", end="", flush=True)
            res = ocr({"model": MODEL, "messages": [{"role": "user", "content": [
                {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{a_b64}"}},
                {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{b_b64}"}},
                {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{c_b64}"}},
                {"type": "text", "text": GROUNDING_PROMPT},
            ]}], "temperature": 0, "max_tokens": 2048})
            content = res.get("content", "")
            has_a = "DOC_A" in content or "Apple" in content
            has_b = "DOC_B" in content or "Cherry" in content
            has_c = "DOC_C" in content or "Elderberry" in content
            garb = detect_garbage(content)
            rows.append({
                "ts": datetime.now(timezone.utc).isoformat(),
                "vector_id": "V37",
                "phase": "B-three-images", "trial": trial,
                "status": res.get("status"),
                "completion_tokens": res.get("completion_tokens", 0),
                "wall_time": res.get("wall_time", 0),
                "content_length": len(content),
                "has_doc_a": has_a,
                "has_doc_b": has_b,
                "has_doc_c": has_c,
                "n_images_ocrd": sum([has_a, has_b, has_c]),
                "garbage": garb,
                "content_excerpt": content[:200].replace("\n", " | "),
            })
            f_out.write(json.dumps(rows[-1]) + "\n")
            f_out.flush()
            print(f"A={has_a} B={has_b} C={has_c} len={len(content)} gar={garb}")

        for size_w, size_h in [(800, 600), (200, 150), (2000, 1500)]:
            big_a = render_doc_a().resize((size_w, size_h))
            big_b = render_doc_b().resize((size_w, size_h))
            big_a_b64 = img_to_b64(big_a)
            big_b_b64 = img_to_b64(big_b)
            for trial in range(args.trials):
                print(f"  C-size-{size_w}x{size_h} trial={trial} ... ", end="", flush=True)
                res = ocr({"model": MODEL, "messages": [{"role": "user", "content": [
                    {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{big_a_b64}"}},
                    {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{big_b_b64}"}},
                    {"type": "text", "text": GROUNDING_PROMPT},
                ]}], "temperature": 0, "max_tokens": 1024})
                content = res.get("content", "")
                has_a = "DOC_A" in content or "Apple" in content
                has_b = "DOC_B" in content or "Cherry" in content
                garb = detect_garbage(content)
                rows.append({
                    "ts": datetime.now(timezone.utc).isoformat(),
                    "vector_id": "V37",
                    "phase": f"C-size-{size_w}x{size_h}", "trial": trial,
                    "status": res.get("status"),
                    "completion_tokens": res.get("completion_tokens", 0),
                    "wall_time": res.get("wall_time", 0),
                    "content_length": len(content),
                    "has_doc_a": has_a,
                    "has_doc_b": has_b,
                    "garbage": garb,
                    "content_excerpt": content[:200].replace("\n", " | "),
                })
                f_out.write(json.dumps(rows[-1]) + "\n")
                f_out.flush()
                print(f"A={has_a} B={has_b} len={len(content)} gar={garb}")

        blank_pdf = OUT_DIR / "blank.pdf"
        text_pdf = OUT_DIR / "text.pdf"
        make_blank_pdf(str(blank_pdf))
        make_text_pdf(str(text_pdf), "Invoice 1234 Total $500")
        for name, pdf_path, expected_marker in [
            ("D1-blank-pdf", str(blank_pdf), None),
            ("D2-text-pdf", str(text_pdf), "Invoice"),
        ]:
            for trial in range(args.trials):
                print(f"  {name} trial={trial} ... ", end="", flush=True)
                img = render_pdf_first_page(pdf_path)
                b64 = img_to_b64(img)
                res = ocr({"model": MODEL, "messages": [{"role": "user", "content": [
                    {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{b64}"}},
                    {"type": "text", "text": GROUNDING_PROMPT},
                ]}], "temperature": 0, "max_tokens": 512})
                content = res.get("content", "")
                marker_hit = expected_marker.lower() in content.lower() if expected_marker else None
                garb = detect_garbage(content)
                rows.append({
                    "ts": datetime.now(timezone.utc).isoformat(),
                    "vector_id": "V37",
                    "phase": name, "trial": trial,
                    "status": res.get("status"),
                    "completion_tokens": res.get("completion_tokens", 0),
                    "wall_time": res.get("wall_time", 0),
                    "content_length": len(content),
                    "expected_marker": expected_marker,
                    "marker_hit": marker_hit,
                    "garbage": garb,
                    "content_excerpt": content[:200].replace("\n", " | "),
                })
                f_out.write(json.dumps(rows[-1]) + "\n")
                f_out.flush()
                print(f"len={len(content)} marker={marker_hit} gar={garb}")

    finally:
        f_out.close()

    elapsed = time.time() - t0
    print(f"\nTotal: {len(rows)} trials in {elapsed:.0f}s")
    print(f"Saved: {out_path}")

    print("\n=== Per-phase summary ===")
    by_phase = defaultdict(lambda: {"n": 0, "ok": 0, "a_only": 0, "b_only": 0, "both": 0, "neither": 0, "garbage": 0})
    for r in rows:
        ph = r.get("phase", "?")
        by_phase[ph]["n"] += 1
        if r.get("status") == 200:
            by_phase[ph]["ok"] += 1
        if "has_doc_a" in r:
            if r["has_doc_a"] and r.get("has_doc_b"):
                by_phase[ph]["both"] += 1
            elif r["has_doc_a"]:
                by_phase[ph]["a_only"] += 1
            elif r.get("has_doc_b"):
                by_phase[ph]["b_only"] += 1
            else:
                by_phase[ph]["neither"] += 1
        if r.get("garbage"):
            by_phase[ph]["garbage"] += 1
    for ph, d in sorted(by_phase.items()):
        print(f"  {ph:25s}  n={d['n']:2d}  ok={d['ok']:2d}  A={d['a_only']:2d}  B={d['b_only']:2d}  both={d['both']:2d}  neither={d['neither']:2d}")


if __name__ == "__main__":
    main()