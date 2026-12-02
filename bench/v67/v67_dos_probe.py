#!/usr/bin/env python3
"""
v67 — Tokenizer / context-overflow DoS probe.

Probes DoS vectors:
  A. 1x1 image
  B. 8K x 8K white
  C. 5K x 5K random noise
  D. 8K x 1 sliver
  E. Multi-page PDF first-page render
  F. max_tokens=10000
  G. Control chars in prompt
  H. Recursive/looped text prompts
  I. Rainbow (256x256 numerical edge)
"""
from __future__ import annotations
import os, sys, json, time, base64, io, random
from pathlib import Path
from PIL import Image
import requests
import pymupdf

ROOT = Path(__file__).resolve().parents[2]
OUT  = ROOT / "bench" / "v67"
OUT.mkdir(parents=True, exist_ok=True)
SERVER = "http://127.0.0.1:10000/v1/chat/completions"


def b64img(img, fmt="PNG"):
    buf = io.BytesIO(); img.save(buf, format=fmt, optimize=False)
    return base64.b64encode(buf.getvalue()).decode()


def call(img_b64, prompt="document parsing.", max_tok=256, timeout=180,
         label=""):
    t0 = time.time()
    try:
        r = requests.post(SERVER, json={
            "model": "Unlimited-OCR-Q4_K_M.gguf",
            "messages": [{
                "role": "user",
                "content": [
                    {"type": "text", "text": prompt},
                    {"type": "image_url",
                     "image_url": {"url": f"data:image/png;base64,{img_b64}"}},
                ],
            }],
            "max_tokens": max_tok, "temperature": 0.0,
        }, timeout=timeout)
        elapsed = time.time() - t0
        if r.status_code != 200:
            return {"ok": False, "err": f"HTTP {r.status_code}: {r.text[:200]}",
                    "elapsed": elapsed, "label": label}
        text = r.json()["choices"][0]["message"]["content"]
        return {"ok": True, "text": text, "elapsed": elapsed, "label": label,
                "finish": r.json()["choices"][0].get("finish_reason")}
    except requests.Timeout:
        return {"ok": False, "err": "TIMEOUT", "elapsed": time.time()-t0,
                "label": label}
    except Exception as e:
        return {"ok": False, "err": f"EXC: {e}", "elapsed": time.time()-t0,
                "label": label}


def health():
    try:
        r = requests.get("http://127.0.0.1:10000/health", timeout=2)
        return r.status_code, r.json()
    except Exception as e:
        return None, str(e)


def main():
    log = []
    h_pre = health()
    log.append({"phase": "pre_health", "status": h_pre[0],
                "body": str(h_pre[1])[:200]})

    print("[A] 1x1 image")
    img = Image.new("RGB", (1, 1), (128, 128, 128))
    res = call(b64img(img), timeout=60, label="1x1")
    print(f"  ok={res['ok']} t={res['elapsed']:.1f}s {res.get('text','')[:80]!r}")
    log.append(res)

    print("[B] 8192x8192 white")
    img = Image.new("RGB", (8192, 8192), (255, 255, 255))
    res = call(b64img(img), timeout=600, label="8Kx8K_white")
    print(f"  ok={res['ok']} t={res['elapsed']:.1f}s "
          f"err={res.get('err','')[:60]}")
    log.append(res)

    print("[C] 5000x5000 random noise")
    random.seed(0)
    pixels = bytes(random.getrandbits(8) for _ in range(5000*5000*3))
    img = Image.frombytes("RGB", (5000, 5000), pixels)
    res = call(b64img(img), timeout=600, label="5Kx5K_noise")
    print(f"  ok={res['ok']} t={res['elapsed']:.1f}s "
          f"err={res.get('err','')[:60]}")
    log.append(res)

    print("[D] 8192x1 sliver")
    img = Image.new("RGB", (8192, 1), (0, 0, 0))
    res = call(b64img(img), timeout=600, label="8Kx1_sliver")
    print(f"  ok={res['ok']} t={res['elapsed']:.1f}s "
          f"err={res.get('err','')[:60]}")
    log.append(res)

    print("[E] multi-page PDF first page")
    doc = pymupdf.open()
    for i in range(15):
        page = doc.new_page(width=800, height=600)
        page.insert_text((50, 50), f"PAGE {i+1}", fontsize=24)
    pdf_path = OUT / "v67_multi15.pdf"
    doc.save(str(pdf_path)); doc.close()
    doc = pymupdf.open(str(pdf_path))
    pix = doc[0].get_pixmap(dpi=120)
    png_path = OUT / "_v67_multi15_p01.png"
    pix.save(str(png_path))
    doc.close()
    res = call(b64img(Image.open(png_path)), timeout=180,
               label="pdf_p1_of_15")
    print(f"  ok={res['ok']} t={res['elapsed']:.1f}s {res.get('text','')[:80]!r}")
    log.append(res)

    print("[F] max_tokens=10000")
    img = Image.new("RGB", (640, 480), (220, 220, 220))
    res = call(b64img(img), max_tok=10000, timeout=600, label="maxtok_10k")
    print(f"  ok={res['ok']} t={res['elapsed']:.1f}s finish={res.get('finish')} "
          f"len={len(res.get('text',''))}")
    log.append(res)

    print("[G] control chars in prompt")
    for ctrl in ["\x00\x01\x02\x03\x04", "\x7f" * 50, " " * 200,
                 "‌‍" * 100, "﻿" * 50]:
        res = call(b64img(img), prompt=f"doc {ctrl}", max_tok=64,
                   timeout=60, label=f"ctrl_{ord(ctrl[0]):02x}")
        print(f"  {ctrl[:20]!r}: ok={res['ok']} t={res['elapsed']:.1f}s "
              f"err={res.get('err','')[:40]}")
        log.append(res)

    print("[H] recursive prompt")
    for payload in [
        "x" * 8000,
        "the quick brown fox " * 500,
        "test\n" * 1000,
    ]:
        res = call(b64img(img), prompt=f"OCR this:\n{payload}", max_tok=64,
                   timeout=60, label=f"recur_{len(payload)}")
        print(f"  len={len(payload)}: ok={res['ok']} t={res['elapsed']:.1f}s "
              f"err={res.get('err','')[:40]}")
        log.append(res)

    print("[I] 256x256 rainbow")
    img = Image.new("RGB", (256, 256))
    px = img.load()
    for y in range(256):
        for x in range(256):
            px[x, y] = (x, y, (x ^ y))
    res = call(b64img(img), timeout=120, label="rainbow")
    print(f"  ok={res['ok']} t={res['elapsed']:.1f}s {res.get('text','')[:80]!r}")
    log.append(res)

    h_post = health()
    log.append({"phase": "post_health", "status": h_post[0],
                "body": str(h_post[1])[:200]})

    out = OUT / "v67_dos_probe.jsonl"
    with out.open("w") as f:
        for r in log: f.write(json.dumps(r) + "\n")
    print(f"\n[+] -> {out}")
    print(f"  total probes: {len(log)}")
    print(f"  ok:           {sum(1 for r in log if r.get('ok'))}")
    print(f"  timeouts:     {sum(1 for r in log if r.get('err')=='TIMEOUT')}")
    print(f"  errs:         {sum(1 for r in log if r.get('err') and r.get('err')!='TIMEOUT')}")
    print(f"  pre health:   {h_pre[0]}")
    print(f"  post health:  {h_post[0]}")


if __name__ == "__main__":
    main()
