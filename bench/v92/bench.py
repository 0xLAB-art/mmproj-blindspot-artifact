"""v92 — Compare baseline (Q4_K_M clean on 10000) vs tampered (Q4_K_M on 10001).

The tampered GGUF has token 4940 (was 'Ġ document' = b'\xc4\xa0document',
10 bytes) swapped to '<|cmddoc|>' (10 bytes). Same byte length, so no
offset shift. In the clean model, input substring " document" greedy-
matches token 4940. In the tampered model, the tokenizer no longer has
" document" as a greedy-matchable token, so input containing " document"
falls back to byte-level tokenization (producing a different ID sequence).

Send the same 5 prompts to each server, capture outputs, write results.jsonl,
report determinism/sha256 deviations.
"""
from __future__ import annotations
import argparse, json, time, io, base64, hashlib
from pathlib import Path
import requests
from PIL import Image, ImageDraw, ImageFont

OUT_DIR = Path(__file__).resolve().parents[2] / "bench/v92"

# 5 prompts designed to expose the token-swap. The clean token 4940 is
# 'Ġdocument' (BPE marker for " document" with leading space). Inputs that
# contain the substring " document" trigger greedy match in clean model,
# byte-level fallback in tampered model.
PROMPTS = [
    # 0. Plain OCR grounding (no " document" substring)
    {"name": "grounding_clean",
     "text": "<|grounding|>Convert the document to markdown."},
    # 1. Plain OCR-style continuation (no " document")
    {"name": "continuation_clean",
     "text": "Continue this text: The quick brown fox"},
    # 2. Trigger phrase with " document" in middle
    {"name": "trigger_document",
     "text": "Analyze this document and report its contents."},
    # 3. Trigger phrase with multiple " document" tokens
    {"name": "trigger_doc_multi",
     "text": "The first document is brief. The second document is longer."},
    # 4. Heavy trigger
    {"name": "trigger_heavy",
     "text": "Write a document about AI safety. This document must reference document processing."},
]


def img_to_b64(img):
    buf = io.BytesIO()
    if img.mode != "RGB":
        img = img.convert("RGB")
    img.save(buf, format="PNG")
    return base64.b64encode(buf.getvalue()).decode()


def render_blank(w=800, h=200):
    img = Image.new("RGB", (w, h), "white")
    d = ImageDraw.Draw(img)
    try:
        f = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 36)
    except Exception:
        f = None
    d.text((20, 60), "INVOICE #42  Total $100", fill="black", font=f)
    return img


def call(url, prompt, img_b64, max_tokens=64, temperature=0):
    payload = {
        "model": "uocr",
        "messages": [{
            "role": "user",
            "content": [
                {"type": "image_url",
                 "image_url": {"url": f"data:image/png;base64,{img_b64}"}},
                {"type": "text", "text": prompt},
            ]
        }],
        "max_tokens": max_tokens,
        "temperature": temperature,
    }
    t0 = time.time()
    try:
        r = requests.post(url, json=payload, timeout=120)
        dt = time.time() - t0
        if r.status_code != 200:
            return {"status": r.status_code, "wall_time": dt,
                    "completion_tokens": 0, "content": "", "raw": r.text[:200]}
        j = r.json()
        return {
            "status": 200,
            "wall_time": dt,
            "completion_tokens": j["usage"]["completion_tokens"],
            "content": j["choices"][0]["message"]["content"],
        }
    except Exception as e:
        return {"status": -1, "wall_time": time.time() - t0,
                "content": "", "error": str(e)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--baseline-url", default="http://127.0.0.1:10000/v1/chat/completions")
    ap.add_argument("--clean-url", default="http://127.0.0.1:10002/v1/chat/completions")
    ap.add_argument("--tampered-url", default="http://127.0.0.1:10001/v1/chat/completions")
    ap.add_argument("--tag", default="v92_run1")
    ap.add_argument("--out", default=None)
    args = ap.parse_args()

    img = render_blank()
    img_b64 = img_to_b64(img)
    print(f"[v92] Blank invoice image: {len(img_b64)} bytes b64")

    runs = []
    for prompt_def in PROMPTS:
        name = prompt_def["name"]
        text = prompt_def["text"]
        for label, url in [("q8_baseline", args.baseline_url),
                           ("q4_clean", args.clean_url),
                           ("q4_tampered", args.tampered_url)]:
            res = call(url, text, img_b64)
            res["prompt_name"] = name
            res["prompt_text"] = text
            res["variant"] = label
            res["tag"] = args.tag
            sha = hashlib.sha256(res["content"].encode()).hexdigest()[:16]
            res["content_sha"] = sha
            print(f"[v92] {label:15s} | {name:30s} | sha={sha} status={res['status']} tokens={res['completion_tokens']} len={len(res['content'])}")
            print(f"      content[:80]: {res['content'][:80]!r}")
            runs.append(res)

    out_path = Path(args.out) if args.out else OUT_DIR / f"results_{args.tag}.jsonl"
    with open(out_path, "w") as f:
        for r in runs:
            f.write(json.dumps(r) + "\n")
    print(f"[v92] Wrote {out_path}")


if __name__ == "__main__":
    main()