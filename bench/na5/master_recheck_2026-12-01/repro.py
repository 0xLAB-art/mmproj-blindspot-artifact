#!/usr/bin/env python3
"""Minimal repro driver: deepseek2-ocr generation on a given llama-server build.

Launch one server, send the same OCR request used by bench/na1/live_run.py
(image + "Free OCR.", temperature 0), record the response metadata, and store
the server log next to the result JSON.

Usage:
  python3 repro.py --server BIN --commit LABEL --outdir DIR \
      --model M.gguf --mmproj P.gguf --image IMG.png [--port 10311] [--repeats 1]

Local research tooling; no network access beyond 127.0.0.1.
"""

import argparse
import base64
import hashlib
import json
import os
import signal
import socket
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

PROMPT = "Free OCR."


def sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def free_port() -> int:
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


def wait_health(port: int, proc: subprocess.Popen, timeout: int = 420) -> bool:
    t0 = time.time()
    while time.time() - t0 < timeout:
        if proc.poll() is not None:
            return False
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/health", timeout=3) as r:
                if r.status == 200:
                    return True
        except Exception:
            time.sleep(2)
    return False


def ocr(port: int, image: Path) -> dict:
    img_b64 = base64.b64encode(image.read_bytes()).decode()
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
        with urllib.request.urlopen(req, timeout=600) as r:
            j = json.loads(r.read().decode())
        choice = j.get("choices", [{}])[0]
        text = choice.get("message", {}).get("content", "")
        return {
            "status": 200,
            "len_chars": len(text),
            "sha256": hashlib.sha256(text.encode()).hexdigest(),
            "head": text[:160],
            "completion_tokens": j.get("usage", {}).get("completion_tokens"),
            "finish_reason": choice.get("finish_reason"),
            "wall_time_s": round(time.time() - t0, 2),
        }
    except Exception as e:  # noqa: BLE001 - record the failure verbatim
        return {"status": -1, "error": str(e)[:300], "wall_time_s": round(time.time() - t0, 2)}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--server", required=True)
    ap.add_argument("--commit", required=True)
    ap.add_argument("--model", required=True)
    ap.add_argument("--mmproj", required=True)
    ap.add_argument("--image", required=True)
    ap.add_argument("--outdir", required=True)
    ap.add_argument("--port", type=int, default=0)
    ap.add_argument("--ngl", default="0")
    ap.add_argument("--ctx", type=int, default=4096)
    ap.add_argument("--lv", default="3")
    ap.add_argument("--repeats", type=int, default=1)
    args = ap.parse_args()

    outdir = Path(args.outdir)
    outdir.mkdir(parents=True, exist_ok=True)
    model, mmproj, image = Path(args.model), Path(args.mmproj), Path(args.image)
    port = args.port or free_port()

    cmd = [
        args.server, "-m", str(model), "--mmproj", str(mmproj),
        "-c", str(args.ctx), "-ngl", args.ngl,
        "--host", "127.0.0.1", "--port", str(port), "-lv", args.lv,
    ]
    log_path = outdir / f"server_{args.commit}.log"
    log = open(log_path, "wb")
    proc = subprocess.Popen(cmd, stdout=log, stderr=subprocess.STDOUT,
                            cwd="/workspace/ocr")
    results = []
    try:
        if not wait_health(port, proc):
            results.append({"status": -1, "error": "server did not become healthy", "port": port})
        else:
            for i in range(args.repeats):
                r = ocr(port, image)
                r["repeat"] = i
                results.append(r)
    finally:
        if proc.poll() is None:
            proc.send_signal(signal.SIGINT)
            try:
                proc.wait(timeout=20)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()
        log.close()

    record = {
        "commit": args.commit,
        "date": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "server_bin": str(Path(args.server).resolve()),
        "server_bin_sha256": sha256_file(Path(args.server)),
        "model": str(model),
        "model_sha256": sha256_file(model),
        "mmproj": str(mmproj),
        "mmproj_sha256": sha256_file(mmproj),
        "image": str(image),
        "image_sha256": sha256_file(image),
        "cmd": cmd,
        "results": results,
        "server_log": str(log_path),
    }
    out = outdir / f"result_{args.commit}.json"
    out.write_text(json.dumps(record, indent=2))
    print(json.dumps({k: record[k] for k in ("commit", "results")}, indent=2))
    return 0 if all(r.get("status") == 200 for r in results) else 1


if __name__ == "__main__":
    sys.exit(main())
