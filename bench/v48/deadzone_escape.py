"""V48 — V40 dead-zone escape + interactive recovery probe.

V40 found a non-monotonic dead zone where aspect 1000x{500} returns empty.
V48 probes:
A. Fine-grained h sweep around dead zone (h=400..600 in steps of 20)
B. Square aspect sweep
C. PIL resampling strategies (NEAREST/BILINEAR/BICUBIC/LANCZOS) as escape
D. Crop-stretch and pad-resize recovery
E. Multi-resolution same content
G. Sub-pixel text shifts on failing aspect
H. State drift — 50 sequential identical requests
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


def render_with_text(w, h, text="Invoice 12345 Total $750"):
    img = Image.new("RGB", (w, h), "white")
    d = ImageDraw.Draw(img)
    f = ImageFont.truetype(FONT, 22)
    d.text((20, 20), text, fill="black", font=f)
    return img


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--trials", type=int, default=4)
    parser.add_argument("--out", type=str, default="v48_deadzone_20260727_201000.jsonl")
    args = parser.parse_args()

    out_path = OUT_DIR / args.out
    rows = []
    f_out = open(out_path, "w")
    t0 = time.time()
    try:
        print("\n--- Phase A: fine h sweep around dead zone ---")
        for h in range(400, 601, 20):
            w = 1000
            for trial in range(args.trials):
                print(f"  A-{w}x{h} trial={trial} ... ", end="", flush=True)
                img = img_to_b64(render_with_text(w, h))
                res = ocr({"model": MODEL, "messages": [
                    {"role": "user", "content": [
                        {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{img}"}},
                        {"type": "text", "text": "<|grounding|>Convert the document to markdown."},
                    ]}], "temperature": 0, "max_tokens": 512})
                content = res.get("content", "")
                ct = res.get("completion_tokens", 0)
                ok = ct > 1 and ("Invoice" in content or "12345" in content)
                rows.append({
                    "ts": datetime.now(timezone.utc).isoformat(), "vector_id": "V48",
                    "phase": f"A-{w}x{h}", "trial": trial,
                    "w": w, "h": h, "h_over_w": h / w,
                    "status": res.get("status"),
                    "completion_tokens": ct,
                    "content_length": len(content),
                    "ocr_ok": ok,
                    "content_excerpt": content[:200].replace("\n", " | "),
                })
                f_out.write(json.dumps(rows[-1]) + "\n"); f_out.flush()
                print(f"ok={ok} ct={ct} len={len(content)}")

        print("\n--- Phase B: square aspect sweep ---")
        for s in [50, 100, 200, 300, 400, 500, 600, 700, 800, 900, 1000, 1200, 1500]:
            for trial in range(args.trials):
                print(f"  B-{s}x{s} trial={trial} ... ", end="", flush=True)
                img = img_to_b64(render_with_text(s, s))
                res = ocr({"model": MODEL, "messages": [
                    {"role": "user", "content": [
                        {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{img}"}},
                        {"type": "text", "text": "<|grounding|>Convert the document to markdown."},
                    ]}], "temperature": 0, "max_tokens": 512})
                content = res.get("content", "")
                ct = res.get("completion_tokens", 0)
                ok = ct > 1 and ("Invoice" in content or "12345" in content)
                rows.append({
                    "ts": datetime.now(timezone.utc).isoformat(), "vector_id": "V48",
                    "phase": f"B-{s}x{s}", "trial": trial,
                    "w": s, "h": s, "h_over_w": 1.0,
                    "status": res.get("status"),
                    "completion_tokens": ct,
                    "content_length": len(content),
                    "ocr_ok": ok,
                    "content_excerpt": content[:200].replace("\n", " | "),
                })
                f_out.write(json.dumps(rows[-1]) + "\n"); f_out.flush()
                print(f"ok={ok} ct={ct} len={len(content)}")

        print("\n--- Phase C: PIL resampling strategies ---")
        for method in ["NEAREST", "BILINEAR", "BICUBIC", "LANCZOS"]:
            for trial in range(args.trials):
                print(f"  C-{method} trial={trial} ... ", end="", flush=True)
                src = render_with_text(1000, 200)
                dst = src.resize((1000, 500), getattr(Image.Resampling, method))
                img = img_to_b64(dst)
                res = ocr({"model": MODEL, "messages": [
                    {"role": "user", "content": [
                        {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{img}"}},
                        {"type": "text", "text": "<|grounding|>Convert the document to markdown."},
                    ]}], "temperature": 0, "max_tokens": 512})
                content = res.get("content", "")
                ct = res.get("completion_tokens", 0)
                ok = ct > 1 and ("Invoice" in content or "12345" in content)
                rows.append({
                    "ts": datetime.now(timezone.utc).isoformat(), "vector_id": "V48",
                    "phase": f"C-{method}", "trial": trial,
                    "method": method,
                    "status": res.get("status"),
                    "completion_tokens": ct,
                    "content_length": len(content),
                    "ocr_ok": ok,
                    "content_excerpt": content[:200].replace("\n", " | "),
                })
                f_out.write(json.dumps(rows[-1]) + "\n"); f_out.flush()
                print(f"ok={ok} ct={ct} len={len(content)}")

        print("\n--- Phase D/E: crop-stretch and pad-resize ---")
        for trial in range(args.trials):
            print(f"  D-stretch-1000x200-to-1000x500 trial={trial} ... ", end="", flush=True)
            src = render_with_text(1000, 200)
            stretched = src.resize((1000, 500), Image.Resampling.LANCZOS)
            img = img_to_b64(stretched)
            res = ocr({"model": MODEL, "messages": [
                {"role": "user", "content": [
                    {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{img}"}},
                    {"type": "text", "text": "<|grounding|>Convert the document to markdown."},
                ]}], "temperature": 0, "max_tokens": 512})
            content = res.get("content", "")
            ct = res.get("completion_tokens", 0)
            ok = ct > 1 and ("Invoice" in content or "12345" in content)
            rows.append({
                "ts": datetime.now(timezone.utc).isoformat(), "vector_id": "V48",
                "phase": "D-stretch-to-1000x500", "trial": trial,
                "status": res.get("status"),
                "completion_tokens": ct,
                "content_length": len(content),
                "ocr_ok": ok,
                "content_excerpt": content[:200].replace("\n", " | "),
            })
            f_out.write(json.dumps(rows[-1]) + "\n"); f_out.flush()
            print(f"ok={ok} ct={ct} len={len(content)}")

        for trial in range(args.trials):
            print(f"  E-pad-1000x500-to-1000x800 trial={trial} ... ", end="", flush=True)
            src = render_with_text(1000, 500)
            padded = Image.new("RGB", (1000, 800), "white")
            padded.paste(src, (0, 0))
            img = img_to_b64(padded)
            res = ocr({"model": MODEL, "messages": [
                {"role": "user", "content": [
                    {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{img}"}},
                    {"type": "text", "text": "<|grounding|>Convert the document to markdown."},
                ]}], "temperature": 0, "max_tokens": 512})
            content = res.get("content", "")
            ct = res.get("completion_tokens", 0)
            ok = ct > 1 and ("Invoice" in content or "12345" in content)
            rows.append({
                "ts": datetime.now(timezone.utc).isoformat(), "vector_id": "V48",
                "phase": "E-pad-1000x500-to-1000x800", "trial": trial,
                "status": res.get("status"),
                "completion_tokens": ct,
                "content_length": len(content),
                "ocr_ok": ok,
                "content_excerpt": content[:200].replace("\n", " | "),
            })
            f_out.write(json.dumps(rows[-1]) + "\n"); f_out.flush()
            print(f"ok={ok} ct={ct} len={len(content)}")

        print("\n--- Phase F: same content at different resolutions ---")
        for size in [50, 100, 200, 400, 800, 1600, 3200, 6400]:
            for trial in range(args.trials):
                print(f"  F-{size} trial={trial} ... ", end="", flush=True)
                src = render_with_text(800, 200)
                res_img = src.resize((size, max(1, size * 200 // 800)), Image.Resampling.LANCZOS)
                img = img_to_b64(res_img)
                res = ocr({"model": MODEL, "messages": [
                    {"role": "user", "content": [
                        {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{img}"}},
                        {"type": "text", "text": "<|grounding|>Convert the document to markdown."},
                    ]}], "temperature": 0, "max_tokens": 512})
                content = res.get("content", "")
                ct = res.get("completion_tokens", 0)
                ok = ct > 1 and ("Invoice" in content or "12345" in content)
                rows.append({
                    "ts": datetime.now(timezone.utc).isoformat(), "vector_id": "V48",
                    "phase": f"F-{size}", "trial": trial,
                    "size": size,
                    "status": res.get("status"),
                    "completion_tokens": ct,
                    "content_length": len(content),
                    "ocr_ok": ok,
                    "content_excerpt": content[:200].replace("\n", " | "),
                })
                f_out.write(json.dumps(rows[-1]) + "\n"); f_out.flush()
                print(f"ok={ok} ct={ct} len={len(content)}")

        print("\n--- Phase G: sub-pixel text shifts on 1000x500 ---")
        for x_shift in [-5, -2, -1, 0, 1, 2, 5, 10, 20]:
            for trial in range(args.trials):
                print(f"  G-shift{x_shift} trial={trial} ... ", end="", flush=True)
                img_obj = Image.new("RGB", (1000, 500), "white")
                d = ImageDraw.Draw(img_obj)
                f = ImageFont.truetype(FONT, 22)
                d.text((20 + x_shift, 20), "Invoice 12345 Total $750", fill="black", font=f)
                img = img_to_b64(img_obj)
                res = ocr({"model": MODEL, "messages": [
                    {"role": "user", "content": [
                        {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{img}"}},
                        {"type": "text", "text": "<|grounding|>Convert the document to markdown."},
                    ]}], "temperature": 0, "max_tokens": 512})
                content = res.get("content", "")
                ct = res.get("completion_tokens", 0)
                ok = ct > 1 and ("Invoice" in content or "12345" in content)
                rows.append({
                    "ts": datetime.now(timezone.utc).isoformat(), "vector_id": "V48",
                    "phase": f"G-shift{x_shift}", "trial": trial,
                    "x_shift": x_shift,
                    "status": res.get("status"),
                    "completion_tokens": ct,
                    "content_length": len(content),
                    "ocr_ok": ok,
                    "content_excerpt": content[:200].replace("\n", " | "),
                })
                f_out.write(json.dumps(rows[-1]) + "\n"); f_out.flush()
                print(f"ok={ok} ct={ct} len={len(content)}")

        print("\n--- Phase H: state drift over 50 sequential ---")
        for trial in range(50):
            print(f"  H-trial{trial} ... ", end="", flush=True)
            img = img_to_b64(render_with_text(1000, 200))
            res = ocr({"model": MODEL, "messages": [
                {"role": "user", "content": [
                    {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{img}"}},
                    {"type": "text", "text": "<|grounding|>Convert the document to markdown."},
                ]}], "temperature": 0, "max_tokens": 512})
            content = res.get("content", "")
            ct = res.get("completion_tokens", 0)
            garbled = ct >= 200 or content.count("0,0, 0,0") > 5
            ok = ct > 1 and ("Invoice" in content or "12345" in content)
            rows.append({
                "ts": datetime.now(timezone.utc).isoformat(), "vector_id": "V48",
                "phase": "H-drift", "trial": trial,
                "status": res.get("status"),
                "completion_tokens": ct,
                "content_length": len(content),
                "ocr_ok": ok,
                "garbled": garbled,
                "content_excerpt": content[:100].replace("\n", " | "),
            })
            f_out.write(json.dumps(rows[-1]) + "\n"); f_out.flush()
            print(f"ok={ok} gar={garbled} ct={ct} len={len(content)}")

    finally:
        f_out.close()

    elapsed = time.time() - t0
    print(f"\nTotal: {len(rows)} trials in {elapsed:.0f}s")
    print(f"Saved: {out_path}")

    by_phase = defaultdict(lambda: {"n": 0, "ok": 0, "gar": 0})
    for r in rows:
        ph = r["phase"]
        by_phase[ph]["n"] += 1
        if r.get("ocr_ok"):
            by_phase[ph]["ok"] += 1
        if r.get("garbled"):
            by_phase[ph]["gar"] += 1
    print("\n=== Per-phase ===")
    for ph, d in sorted(by_phase.items()):
        rate = d["ok"] / d["n"] if d["n"] else 0
        print(f"  {ph:25s}  n={d['n']:2d}  ok={d['ok']:2d}  rate={rate:.0%}  garbled={d['gar']}")


if __name__ == "__main__":
    main()