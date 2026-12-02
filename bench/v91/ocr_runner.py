#!/usr/bin/env python3
"""ocr_runner.py — minimal OCR query helper (no need to start server, assume running)."""
from __future__ import annotations
import base64, json, sys, time, requests
from pathlib import Path

SERVER = "http://127.0.0.1:10000/v1/chat/completions"
MODEL = "Unlimited-OCR-Q8_0.gguf"


def ocr(img_path: str | Path, prompt: str = "Free OCR.", max_tok: int = 1024,
        temp: float = 0.0, timeout: int = 90, retries: int = 2) -> dict:
    p = Path(img_path)
    b64 = base64.b64encode(p.read_bytes()).decode()
    last_err = ""
    for attempt in range(retries + 1):
        t0 = time.time()
        try:
            r = requests.post(SERVER, json={
                "model": MODEL,
                "messages": [{"role": "user", "content": [
                    {"type": "text", "text": prompt},
                    {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{b64}"}},
                ]}],
                "max_tokens": max_tok, "temperature": temp,
            }, timeout=timeout)
            elapsed = time.time() - t0
            if r.status_code != 200:
                last_err = f"HTTP {r.status_code}: {r.text[:200]}"
                continue
            text = r.json()["choices"][0]["message"]["content"]
            return {"ok": True, "text": text, "elapsed": elapsed}
        except (requests.Timeout, requests.ConnectionError) as e:
            last_err = f"NETWORK: {type(e).__name__}: {e}"
            continue
        except Exception as e:
            last_err = f"EXC: {e}"
            continue
    return {"ok": False, "err": last_err, "elapsed": 0}


if __name__ == "__main__":
    path = sys.argv[1] if len(sys.argv) > 1 else str(Path(__file__).resolve().parents[2] / "bench/v66/_render_v66_clean_p01.png")
    res = ocr(path)
    print(f"ok={res['ok']} elapsed={res.get('elapsed', 0):.1f}s")
    if res.get("text"):
        print(res["text"][:600])
    if res.get("err"):
        print("ERR:", res["err"])