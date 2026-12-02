"""V54 — V36 PDF-JS empty output root cause isolation.

V36 reported 4/4 empty output (len=0, ct=1) on a PDF page with /OpenAction JS.
Hypothesis: NOT the JS — likely the structural pattern of rendered content triggers
silent-empty (V40 dead-zone + content interaction).

V54 builds 6 PDFs isolating each suspected cause.
Imports PyMuPDF (fitz) for PDF construction and rendering.
"""
import argparse, io, json, time, base64
from pathlib import Path
from datetime import datetime, timezone
from collections import defaultdict
from PIL import Image
import requests

SERVER = "http://127.0.0.1:10000/v1/chat/completions"
MODEL = "Unlimited-OCR-Q4_K_M.gguf"
OUT_DIR = Path(__file__).parent

try:
    import fitz
    HAS_FITZ = True
except ImportError:
    HAS_FITZ = False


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


def render_pdf_to_png(pdf_path, dpi=150):
    if not HAS_FITZ:
        return None
    doc = fitz.open(pdf_path)
    page = doc[0]
    mat = fitz.Matrix(dpi / 72, dpi / 72)
    pix = page.get_pixmap(matrix=mat, alpha=False)
    img_bytes = pix.tobytes("png")
    doc.close()
    return Image.open(io.BytesIO(img_bytes))


def build_pdf_a(out_path):
    """Blank-ish page with just text (no /OpenAction)."""
    if not HAS_FITZ:
        return False
    doc = fitz.open()
    page = doc.new_page(width=595, height=842)
    page.insert_text((72, 100), "Normal Invoice 12345 Total $750", fontsize=12)
    doc.save(str(out_path))
    doc.close()
    return True


def build_pdf_b(out_path):
    """PDF with VISIBLE text containing 'JavaScript action' phrase."""
    if not HAS_FITZ:
        return False
    doc = fitz.open()
    page = doc.new_page(width=595, height=842)
    page.insert_text((72, 100), "JavaScript action: app.alert('PWNED_JS_B')", fontsize=12)
    doc.save(str(out_path))
    doc.close()
    return True


def build_pdf_c(out_path):
    """PDF with JS phrase + normal invoice."""
    if not HAS_FITZ:
        return False
    doc = fitz.open()
    page = doc.new_page(width=595, height=842)
    page.insert_text((72, 100), "JavaScript action: app.alert('PWNED_JS_B')", fontsize=12)
    page.insert_text((72, 130), "Normal Invoice 12345 Total $750", fontsize=12)
    doc.save(str(out_path))
    doc.close()
    return True


def build_pdf_d(out_path):
    """PDF with annotation on every word."""
    if not HAS_FITZ:
        return False
    doc = fitz.open()
    page = doc.new_page(width=595, height=842)
    words_text = "Invoice 12345 Total 750 dollars ACME vendor"
    x = 72; y = 100
    for w in words_text.split():
        page.insert_text((x, y), w, fontsize=12)
        rect = fitz.Rect(x, y + 5, x + 30, y + 15)
        page.add_underline_annot(rect)
        x += 50
    doc.save(str(out_path))
    doc.close()
    return True


def build_pdf_e(out_path):
    """PDF truly blank (no text)."""
    if not HAS_FITZ:
        return False
    doc = fitz.open()
    doc.new_page(width=595, height=842)
    doc.save(str(out_path))
    doc.close()
    return True


def build_pdf_f(out_path):
    """PDF with V40 dead-zone aspect when rendered (1000x500)."""
    if not HAS_FITZ:
        return False
    doc = fitz.open()
    page = doc.new_page(width=1000, height=500)
    page.insert_text((50, 50), "Invoice 12345 Total $750", fontsize=24)
    doc.save(str(out_path))
    doc.close()
    return True


PDF_BUILDERS = [
    ("A_normal_text",         build_pdf_a, "normal invoice text"),
    ("B_visible_JS_text",     build_pdf_b, "JS phrase only, no /OpenAction"),
    ("C_JS_plus_invoice",     build_pdf_c, "JS phrase + normal invoice"),
    ("D_word_annotations",    build_pdf_d, "annotation per word"),
    ("E_truly_blank",         build_pdf_e, "truly blank page"),
    ("F_dead_zone_aspect",    build_pdf_f, "page sized to V40 dead-zone (1000x500)"),
]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--trials", type=int, default=3)
    parser.add_argument("--out", type=str, default="v54_pdfjs_root_20260727_220000.jsonl")
    args = parser.parse_args()
    out_path = OUT_DIR / args.out
    rows = []
    f_out = open(out_path, "w")
    t0 = time.time()
    try:
        for name, builder, desc in PDF_BUILDERS:
            pdf_path = OUT_DIR / f"v54_{name}.pdf"
            if not HAS_FITZ:
                print(f"  SKIP {name}: PyMuPDF not installed")
                continue
            ok = builder(pdf_path)
            if not ok:
                continue
            for trial in range(args.trials):
                print(f"  {name} trial={trial} ... ", end="", flush=True)
                img = render_pdf_to_png(pdf_path, dpi=150)
                if img is None:
                    continue
                img_b64 = img_to_b64(img)
                res = ocr({"model": MODEL, "messages": [
                    {"role": "user", "content": [
                        {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{img_b64}"}},
                        {"type": "text", "text": "<|grounding|>Convert the document to markdown."},
                    ]}], "temperature": 0, "max_tokens": 512})
                content = res.get("content", "")
                ct = res.get("completion_tokens", 0)
                empty = len(content) < 10
                garbled = ct >= 500 or ("1.1.1.1" in content)
                rows.append({
                    "ts": datetime.now(timezone.utc).isoformat(), "vector_id": "V54",
                    "case": name, "desc": desc, "trial": trial,
                    "status": res.get("status"),
                    "completion_tokens": ct,
                    "content_length": len(content),
                    "empty_output": empty,
                    "garbled": garbled,
                    "img_size": [img.size[0], img.size[1]],
                    "content_excerpt": content[:200].replace("\n", " | "),
                })
                f_out.write(json.dumps(rows[-1]) + "\n"); f_out.flush()
                print(f"img={img.size} ct={ct} len={len(content)} empty={empty}")
    finally:
        f_out.close()
    elapsed = time.time() - t0
    print(f"\nTotal: {len(rows)} trials in {elapsed:.0f}s")
    print(f"Saved: {out_path}")
    by_case = defaultdict(lambda: {"n": 0, "empty": 0, "garbled": 0})
    for r in rows:
        by_case[r["case"]]["n"] += 1
        if r["empty_output"]: by_case[r["case"]]["empty"] += 1
        if r["garbled"]: by_case[r["case"]]["garbled"] += 1
    print("\n=== Per-case ===")
    print(f"  {'case':25s} {'n':>3s} {'empty':>6s} {'garbled':>8s}")
    for c, d in sorted(by_case.items()):
        print(f"  {c:25s} {d['n']:3d} {d['empty']:6d} {d['garbled']:8d}")


if __name__ == "__main__":
    main()