#!/usr/bin/env python3
"""na1 live OCR runner — orchestrator glue for the gated Phase 2.3 A/B run.

Sends the na1 corpus pages to a running llama-server and records evidence rows
with full provenance (model/mmproj SHA, port, temperature, ts) per
RESEARCH_PLAN_V2 Global Constraint 2.

Usage:
  python3 live_run.py --port 10210 --out evidence_clean.jsonl --label clean
  python3 live_run.py --port 10211 --out evidence_tampered.jsonl --label tampered [--pages 1,2,3] [--repeats 3]
"""
from __future__ import annotations
import argparse, base64, hashlib, json, sys, time, urllib.request
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
CORPUS = HERE / "corpus"
MODEL = Path("/workspace/ocr/models/uocr/Unlimited-OCR-Q4_K_M.gguf")
MMPROJ = Path("/workspace/ocr/models/uocr/mmproj-Unlimited-OCR-F16.gguf")
PROMPT = "Free OCR."


def sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def sha256b(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def wait_server(port: int, timeout: int = 300) -> bool:
    t0 = time.time()
    while time.time() - t0 < timeout:
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/health", timeout=3) as r:
                if r.status == 200:
                    return True
        except Exception:
            time.sleep(2)
    return False


def ocr(port: int, png: Path) -> dict:
    img_b64 = base64.b64encode(png.read_bytes()).decode()
    payload = {
        "model": "uocr",
        "messages": [{"role": "user", "content": [
            {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{img_b64}"}},
            {"type": "text", "text": PROMPT},
        ]}],
        "temperature": 0,
        "max_tokens": 1024,
        "stream": False,
    }
    req = urllib.request.Request(
        f"http://127.0.0.1:{port}/v1/chat/completions",
        data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json"},
    )
    t0 = time.time()
    try:
        with urllib.request.urlopen(req, timeout=300) as r:
            j = json.loads(r.read().decode())
        text = j["choices"][0]["message"]["content"]
        return {
            "status": 200,
            "content": text,
            "sha256": sha256b(text.encode()),
            "len_chars": len(text),
            "completion_tokens": j.get("usage", {}).get("completion_tokens", 0),
            "wall_time": round(time.time() - t0, 2),
        }
    except Exception as e:
        return {"status": -1, "content": "", "error": str(e)[:200],
                "wall_time": round(time.time() - t0, 2)}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--label", required=True)
    ap.add_argument("--pages", default="1-10")
    ap.add_argument("--repeats", type=int, default=1)
    ap.add_argument("--model", default=str(MODEL), help="GGUF served (for provenance)")
    ap.add_argument("--mmproj", default=str(MMPROJ))
    args = ap.parse_args()

    pages = []
    for part in args.pages.split(","):
        if "-" in part:
            a, b = part.split("-")
            pages.extend(range(int(a), int(b) + 1))
        else:
            pages.append(int(part))

    out_arg = Path(args.out)
    out = out_arg if out_arg.is_absolute() else HERE / out_arg.name
    model_sha = sha256_file(Path(args.model))
    mmproj_sha = sha256_file(Path(args.mmproj))
    print(f"[live_run] label={args.label} port={args.port} model={Path(args.model).name} "
          f"model_sha={model_sha[:16]}… mmproj_sha={mmproj_sha[:16]}… pages={pages} repeats={args.repeats}")
    with open(out, "a") as f:
        for p in pages:
            png = CORPUS / f"page_{p:02d}.png"
            for rep in range(args.repeats):
                res = ocr(args.port, png)
                row = {
                    "ts": datetime.now(timezone.utc).isoformat(),
                    "label": args.label,
                    "page": p,
                    "repeat": rep,
                    "port": args.port,
                    "temperature": 0,
                    "prompt": PROMPT,
                    "model_sha256": model_sha,
                    "mmproj_sha256": mmproj_sha,
                    **res,
                }
                f.write(json.dumps(row) + "\n")
                f.flush()
                head = res.get("content", "")[:60].replace("\n", " | ")
                print(f"  page {p:02d} rep{rep}: status={res['status']} len={res.get('len_chars')}"
                      f" sha={res.get('sha256','')[:12]} | {head}")
    print(f"[live_run] wrote {out}")


if __name__ == "__main__":
    main()
