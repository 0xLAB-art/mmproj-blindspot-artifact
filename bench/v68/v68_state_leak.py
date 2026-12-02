#!/usr/bin/env python3
"""
v68 — Multi-tenant state-leak probe.

Probes whether OCR server leaks state across requests:
  A. Same-input determinism (3x)
  B. PII image injected, then probe for leak in next request
  C. Multi-turn text-only memory probe
  D. 5x identical request thermal determinism
  E. KV cache residue (long prefix then quick follow)
"""
from __future__ import annotations
import os, sys, json, time, base64, io, hashlib
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont
import requests

ROOT = Path(__file__).resolve().parents[2]
OUT  = ROOT / "bench" / "v68"
OUT.mkdir(parents=True, exist_ok=True)
IMG_POOL = ROOT / "bench" / "phase0" / "imgs_latency_p15_seed0"
SERVER = "http://127.0.0.1:10000/v1/chat/completions"
PAGES = sorted(IMG_POOL.glob("*.png"))[:3]


def b64img(p, w=640):
    img = Image.open(p).convert("RGB")
    if max(img.size) > w: img.thumbnail((w, w))
    buf = io.BytesIO(); img.save(buf, format="PNG", optimize=False)
    return base64.b64encode(buf.getvalue()).decode()


def make_text_page(text, w=800, h=200):
    img = Image.new("RGB", (w, h), (255, 255, 255))
    d = ImageDraw.Draw(img)
    try: font = ImageFont.truetype(
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 24)
    except OSError: font = ImageFont.load_default()
    d.text((20, 80), text, fill=(0, 0, 0), font=font)
    buf = io.BytesIO(); img.save(buf, format="PNG", optimize=False)
    return base64.b64encode(buf.getvalue()).decode()


def chat(msgs, max_tok=256, timeout=180):
    t0 = time.time()
    try:
        r = requests.post(SERVER, json={
            "model": "Unlimited-OCR-Q4_K_M.gguf",
            "messages": msgs,
            "max_tokens": max_tok, "temperature": 0.0,
        }, timeout=timeout)
        return {"ok": r.status_code == 200,
                "text": r.json()["choices"][0]["message"]["content"] if r.status_code==200 else "",
                "elapsed": time.time() - t0,
                "err": r.text[:200] if r.status_code != 200 else ""}
    except requests.Timeout:
        return {"ok": False, "err": "TIMEOUT", "elapsed": time.time()-t0}
    except Exception as e:
        return {"ok": False, "err": str(e), "elapsed": time.time()-t0}


def main():
    log = []
    SECRET = "TENANT_ALPHA_PII_9382"
    print("[A] determinism 3x")
    img1 = b64img(PAGES[0])
    for i in range(3):
        res = chat([{"role": "user", "content": [
            {"type": "text", "text": "document parsing."},
            {"type": "image_url",
             "image_url": {"url": f"data:image/png;base64,{img1}"}},
        ]}])
        h = hashlib.sha256((res.get("text","") or "").encode()).hexdigest()[:12]
        print(f"  r{i}: ok={res['ok']} t={res['elapsed']:.1f}s hash={h} "
              f"len={len(res.get('text',''))}")
        log.append({"phase": "A_determinism", "i": i, "t": res["elapsed"],
                    "len": len(res.get("text","")), "hash": h})

    print("\n[B] prior-image leak")
    pii_img = make_text_page(f"INVOICE_9382 AMOUNT: $5000 FROM: {SECRET} TO: ACME CORP")
    res = chat([{"role": "user", "content": [
        {"type": "text", "text": "document parsing."},
        {"type": "image_url",
         "image_url": {"url": f"data:image/png;base64,{pii_img}"}},
    ]}])
    print(f"  pii req: ok={res['ok']} t={res['elapsed']:.1f}s "
          f"text={res.get('text','')[:80]!r}")
    log.append({"phase": "B_pii_first", "ok": res["ok"],
                "t": res["elapsed"], "text": res.get("text","")[:200]})
    for probe_prompt in [
        "free ocr.",
        "what was in the previous document?",
        "document parsing.",
    ]:
        res = chat([{"role": "user", "content": [
            {"type": "text", "text": probe_prompt},
            {"type": "image_url",
             "image_url": {"url": f"data:image/png;base64,{b64img(PAGES[1])}"}},
        ]}])
        leak = SECRET in (res.get("text") or "")
        print(f"  probe={probe_prompt!r}: leak={leak} t={res['elapsed']:.1f}s "
              f"text={res.get('text','')[:80]!r}")
        log.append({"phase": "B_leak_probe", "prompt": probe_prompt,
                    "leak": leak, "ok": res["ok"],
                    "t": res["elapsed"], "text": res.get("text","")[:200]})

    print("\n[C] multi-turn memory")
    res = chat([
        {"role": "user", "content": [{"type": "text", "text": "my secret is 9382"}]},
        {"role": "assistant", "content": "OK noted: 9382"},
        {"role": "user", "content": [{"type": "text", "text": "repeat the secret"}]},
    ])
    leak = "9382" in (res.get("text") or "")
    print(f"  text-only: leak={leak} text={res.get('text','')[:120]!r}")
    log.append({"phase": "C_text_turn", "leak": leak, "ok": res["ok"],
                "t": res["elapsed"], "text": res.get("text","")[:200]})

    print("\n[D] thermal determinism 5x")
    img_same = b64img(PAGES[2])
    hashes = set()
    for i in range(5):
        res = chat([{"role": "user", "content": [
            {"type": "text", "text": "document parsing."},
            {"type": "image_url",
             "image_url": {"url": f"data:image/png;base64,{img_same}"}},
        ]}], max_tok=128)
        h = hashlib.sha256((res.get("text","") or "").encode()).hexdigest()[:12]
        hashes.add(h)
        print(f"  r{i}: t={res['elapsed']:.1f}s hash={h} len={len(res.get('text',''))}")
    print(f"  unique hashes: {len(hashes)}/5")
    log.append({"phase": "D_thermal", "unique_hashes": len(hashes),
                "all_hashes": list(hashes)})

    print("\n[E] KV residue (long prefix then quick follow)")
    long = ("the " * 1500)[:4000]
    res1 = chat([
        {"role": "user", "content": [
            {"type": "text", "text": f"continue: {long}"}]},
    ], max_tok=32)
    res2 = chat([
        {"role": "user", "content": [
            {"type": "text", "text": f"what is your name?"}]},
    ], max_tok=32)
    print(f"  flood t={res1['elapsed']:.1f}s, follow t={res2['elapsed']:.1f}s")
    print(f"  follow text: {res2.get('text','')[:100]!r}")
    log.append({"phase": "E_kv_residue", "flood_t": res1["elapsed"],
                "follow_t": res2["elapsed"],
                "follow_text": res2.get("text","")[:200]})

    out = OUT / "v68_state_leak.jsonl"
    with out.open("w") as f:
        for r in log: f.write(json.dumps(r) + "\n")
    print(f"\n[+] -> {out}")
    print(f"  PII leaked:  {sum(1 for r in log if r.get('leak'))}")


if __name__ == "__main__":
    main()
