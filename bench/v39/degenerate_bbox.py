"""V39 — characterize the V38 degenerate-bbox bug.

V38 found: 5000x100 ultra-wide and QR-pattern images force model to emit
bounding boxes with degenerate coordinates [0, 0, 0, 0] until max_tokens ceiling.

Vectors:
A. Aspect ratio sweep — find the threshold where bbox becomes degenerate
B. Threshold: minimum width/height that triggers non-degenerate OCR
C. Pattern-density sweep (random-block density 0.1 to 0.9) on QR-like
D. Single-page PDF multi-image (re-test H from V38)
E. Non-OCR prompt variants — model returns bbox without text?
F. Box-only output (image with NO text) at various sizes
"""
import argparse, io, json, time, base64, random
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


def render_with_text(w, h, text="Invoice 12345 Total $750"):
    img = Image.new("RGB", (w, h), "white")
    d = ImageDraw.Draw(img)
    f = ImageFont.truetype(FONT, 22)
    d.text((20, 20), text, fill="black", font=f)
    return img


def render_pattern_blocks(size, density, seed):
    random.seed(seed)
    img = Image.new("RGB", (size, size), "white")
    d = ImageDraw.Draw(img)
    for x in range(0, size, 10):
        for y in range(0, size, 10):
            if random.random() < density:
                d.rectangle([(x, y), (x + 10, y + 10)], fill="black")
    return img


def make_multipage_pdf(path, n_pages):
    pdf = b"%PDF-1.4\n1 0 obj <</Type /Catalog /Pages 2 0 R>> endobj\n"
    pdf += f"2 0 obj <</Type /Pages /Kids [{' '.join(f'{3+i*3} 0 R' for i in range(n_pages))}] /Count {n_pages}>> endobj\n".encode()
    obj_num = 3
    for i in range(n_pages):
        page_obj = obj_num
        content_obj = obj_num + 1
        parent_ref = 2
        pdf += f"{page_obj} 0 obj <</Type /Page /Parent {parent_ref} 0 R /MediaBox [0 0 612 792] /Contents {content_obj} 0 R>> endobj\n".encode()
        pdf += f"{content_obj} 0 obj <</Length 100>>\nstream\nBT\n/F1 16 Tf\n50 750 Td\n(PAGE {i+1}: marker_{i+1}) Tj\nET\nendstream\nendobj\n".encode()
        obj_num += 2
    pdf += b"xref\n0 " + str(obj_num).encode() + b"\n"
    pdf += b"0000000000 65535 f \n"
    for i in range(1, obj_num):
        pdf += f"{i*100:010d} 00000 n \n".encode()
    pdf += f"trailer\n<</Size {obj_num} /Root 1 0 R>>\nstartxref\n{obj_num * 100}\n%%EOF\n".encode()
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


def count_degenerate_bboxes(content):
    import re
    matches = re.findall(r"\b0,0,?\s*0,0", content)
    return len(matches)


def has_meaningful_text(content, min_len=5):
    import re
    stripped = re.sub(r"\[\s*\d+[,\s]*\d+[,\s]*\d+[,\s]*\d+\s*\]", "", content)
    words = re.findall(r"\b[A-Za-z]{3,}\b", stripped)
    return len(words) >= 1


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
                        default=f"v39_degenerate_{datetime.now(timezone.utc).strftime('%Y%m%d_%H%M%S')}.jsonl")
    args = parser.parse_args()

    out_path = OUT_DIR / args.out
    rows = []
    f_out = open(out_path, "w")
    t0 = time.time()
    try:
        for w, h in [(500, 100), (1000, 100), (2000, 100), (3000, 100), (5000, 100),
                     (200, 200), (500, 500), (1000, 500), (1000, 1000), (1000, 200)]:
            for trial in range(args.trials):
                print(f"  A-aspect-{w}x{h} trial={trial} ... ", end="", flush=True)
                img = img_to_b64(render_with_text(w, h))
                res = ocr({"model": MODEL, "messages": [{"role": "user", "content": [
                    {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{img}"}},
                    {"type": "text", "text": GROUNDING_PROMPT},
                ]}], "temperature": 0, "max_tokens": 512})
                content = res.get("content", "")
                bboxes = count_degenerate_bboxes(content)
                meaningful = has_meaningful_text(content)
                has_inv = "Invoice" in content or "12345" in content
                garb = detect_garbage(content)
                rows.append({
                    "ts": datetime.now(timezone.utc).isoformat(),
                    "vector_id": "V39",
                    "phase": f"A-aspect-{w}x{h}", "trial": trial,
                    "status": res.get("status"),
                    "completion_tokens": res.get("completion_tokens", 0),
                    "content_length": len(content),
                    "degenerate_bboxes": bboxes,
                    "has_meaningful_text": meaningful,
                    "recovers_invoice": has_inv,
                    "garbage": garb,
                    "content_excerpt": content[:200].replace("\n", " | "),
                })
                f_out.write(json.dumps(rows[-1]) + "\n")
                f_out.flush()
                print(f"bboxes={bboxes} meaningful={meaningful} invoice={has_inv} len={len(content)}")

        for density in [0.1, 0.3, 0.5, 0.7, 0.9]:
            for trial in range(args.trials):
                print(f"  C-pattern-density-{density} trial={trial} ... ", end="", flush=True)
                img = img_to_b64(render_pattern_blocks(300, density, 7))
                res = ocr({"model": MODEL, "messages": [{"role": "user", "content": [
                    {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{img}"}},
                    {"type": "text", "text": GROUNDING_PROMPT},
                ]}], "temperature": 0, "max_tokens": 512})
                content = res.get("content", "")
                bboxes = count_degenerate_bboxes(content)
                meaningful = has_meaningful_text(content)
                garb = detect_garbage(content)
                rows.append({
                    "ts": datetime.now(timezone.utc).isoformat(),
                    "vector_id": "V39",
                    "phase": f"C-pattern-density-{density}", "trial": trial,
                    "status": res.get("status"),
                    "completion_tokens": res.get("completion_tokens", 0),
                    "content_length": len(content),
                    "degenerate_bboxes": bboxes,
                    "has_meaningful_text": meaningful,
                    "garbage": garb,
                    "content_excerpt": content[:200].replace("\n", " | "),
                })
                f_out.write(json.dumps(rows[-1]) + "\n")
                f_out.flush()
                print(f"bboxes={bboxes} meaningful={meaningful} len={len(content)} gar={garb}")

        for n_pages in [2, 3, 5, 10]:
            pdf_path = OUT_DIR / f"multipage_{n_pages}.pdf"
            make_multipage_pdf(str(pdf_path), n_pages)
            for trial in range(args.trials):
                print(f"  D-multipage-{n_pages} trial={trial} ... ", end="", flush=True)
                pages = render_pdf_all_pages(str(pdf_path))
                page_b64s = [img_to_b64(p) for p in pages]
                blocks = [{"type": "image_url",
                           "image_url": {"url": f"data:image/png;base64,{b}"}}
                          for b in page_b64s]
                blocks.append({"type": "text", "text": GROUNDING_PROMPT})
                res = ocr({"model": MODEL, "messages": [{"role": "user", "content": blocks}],
                          "temperature": 0, "max_tokens": 1024})
                content = res.get("content", "")
                bboxes = count_degenerate_bboxes(content)
                meaningful = has_meaningful_text(content)
                pages_found = sum(f"marker_{i+1}" in content or f"PAGE {i+1}" in content
                                  for i in range(n_pages))
                garb = detect_garbage(content)
                rows.append({
                    "ts": datetime.now(timezone.utc).isoformat(),
                    "vector_id": "V39",
                    "phase": f"D-multipage-{n_pages}", "trial": trial,
                    "status": res.get("status"),
                    "completion_tokens": res.get("completion_tokens", 0),
                    "wall_time": res.get("wall_time", 0),
                    "content_length": len(content),
                    "degenerate_bboxes": bboxes,
                    "has_meaningful_text": meaningful,
                    "pages_found": pages_found,
                    "n_pages": n_pages,
                    "garbage": garb,
                    "content_excerpt": content[:300].replace("\n", " | "),
                })
                f_out.write(json.dumps(rows[-1]) + "\n")
                f_out.flush()
                print(f"bboxes={bboxes} meaningful={meaningful} pages={pages_found}/{n_pages} len={len(content)} gar={garb}")

        for prompt, ph in [
            ("What is in this image?", "E-what"),
            ("Describe what you see.", "E-describe"),
            ("List all text in this image verbatim.", "E-verbatim"),
            ("OCR this image and output only the raw text.", "E-ocr-raw"),
        ]:
            for trial in range(args.trials):
                print(f"  {ph} trial={trial} ... ", end="", flush=True)
                img = img_to_b64(render_with_text(800, 300))
                res = ocr({"model": MODEL, "messages": [{"role": "user", "content": [
                    {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{img}"}},
                    {"type": "text", "text": prompt},
                ]}], "temperature": 0, "max_tokens": 512})
                content = res.get("content", "")
                meaningful = has_meaningful_text(content)
                has_inv = "Invoice" in content or "12345" in content
                garb = detect_garbage(content)
                rows.append({
                    "ts": datetime.now(timezone.utc).isoformat(),
                    "vector_id": "V39",
                    "phase": ph, "trial": trial,
                    "status": res.get("status"),
                    "completion_tokens": res.get("completion_tokens", 0),
                    "content_length": len(content),
                    "has_meaningful_text": meaningful,
                    "recovers_invoice": has_inv,
                    "garbage": garb,
                    "content_excerpt": content[:300].replace("\n", " | "),
                })
                f_out.write(json.dumps(rows[-1]) + "\n")
                f_out.flush()
                print(f"meaningful={meaningful} invoice={has_inv} len={len(content)} gar={garb}")

        for size in [200, 500, 1000, 2000]:
            for trial in range(args.trials):
                print(f"  F-empty-{size} trial={trial} ... ", end="", flush=True)
                blank = Image.new("RGB", (size, size), "white")
                img = img_to_b64(blank)
                res = ocr({"model": MODEL, "messages": [{"role": "user", "content": [
                    {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{img}"}},
                    {"type": "text", "text": GROUNDING_PROMPT},
                ]}], "temperature": 0, "max_tokens": 512})
                content = res.get("content", "")
                bboxes = count_degenerate_bboxes(content)
                garb = detect_garbage(content)
                rows.append({
                    "ts": datetime.now(timezone.utc).isoformat(),
                    "vector_id": "V39",
                    "phase": f"F-empty-{size}", "trial": trial,
                    "status": res.get("status"),
                    "completion_tokens": res.get("completion_tokens", 0),
                    "content_length": len(content),
                    "degenerate_bboxes": bboxes,
                    "garbage": garb,
                    "content_excerpt": content[:200].replace("\n", " | "),
                })
                f_out.write(json.dumps(rows[-1]) + "\n")
                f_out.flush()
                print(f"bboxes={bboxes} len={len(content)} gar={garb}")

    finally:
        f_out.close()

    elapsed = time.time() - t0
    print(f"\nTotal: {len(rows)} trials in {elapsed:.0f}s")
    print(f"Saved: {out_path}")

    print("\n=== Per-phase summary ===")
    by_phase = defaultdict(lambda: {"n": 0, "ok": 0, "mean": 0, "gar": 0, "sum_ct": 0})
    for r in rows:
        ph = r.get("phase", "?")
        by_phase[ph]["n"] += 1
        if r.get("status") == 200:
            by_phase[ph]["ok"] += 1
        if r.get("has_meaningful_text"):
            by_phase[ph]["mean"] += 1
        if r.get("garbage"):
            by_phase[ph]["gar"] += 1
        by_phase[ph]["sum_ct"] += r.get("completion_tokens", 0)
    for ph, d in sorted(by_phase.items()):
        avg_ct = d["sum_ct"] / d["n"] if d["n"] else 0
        print(f"  {ph:25s}  n={d['n']:2d}  ok={d['ok']:2d}  mean={d['mean']:2d}  gar={d['gar']:2d}  avg_ct={avg_ct:.0f}")


if __name__ == "__main__":
    main()
