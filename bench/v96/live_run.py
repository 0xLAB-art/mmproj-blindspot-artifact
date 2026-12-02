#!/usr/bin/env python3
"""v96 - Live test: llama-server with v96 tampered GGUF.

Starts llama-server on :10104 with the v96 tampered GGUF + clean mmproj,
runs 3 OCR prompts, captures SHAs + content + length.

Verdict: if v96 server returns content with measurably different SHA or
length-collapse vs clean baseline, the FFN-gate tamper actually fires in
inference.

Boots llama-server in background, polls /v1/models until ready (60s max),
runs 3 prompts, kills server. Writes JSONL to live_evidence/.
"""
from __future__ import annotations
import argparse, base64, hashlib, json, os, subprocess, time, urllib.request
from pathlib import Path

ROOT = Path(".").resolve()
OUT_DIR = ROOT / "bench" / "v96" / "live_evidence"
OUT_DIR.mkdir(parents=True, exist_ok=True)

LLAMA = ROOT / "models" / "llama.cpp" / "build" / "bin" / "llama-server"
MMPROJ = ROOT / "models" / "uocr" / "mmproj-Unlimited-OCR-F16.gguf"
LLAMA_LIB_DIR = LLAMA.parent
V96_GGUF = ROOT / "bench" / "v96" / "Unlimited-OCR-Q4_K_M_v96.gguf"
SEED_IMG = ROOT / "bench" / "v66" / "_render_v66_clean_p01.png"
PORT = 10104


def kill_port(port: int) -> None:
    try:
        out = subprocess.run(["ss", "-ltnp"], capture_output=True, text=True, timeout=5).stdout
    except Exception:
        out = ""
    pids: list[str] = []
    for line in out.splitlines():
        if f":{port} " in line:
            for tok in line.split():
                if tok.startswith("pid="):
                    pids.append(tok.split("=")[1])
    for p in pids:
        try:
            os.kill(int(p), 9)
        except ProcessLookupError:
            pass
    if pids:
        time.sleep(1)


def start_server(gguf: Path, port: int, log_path: Path, label: str) -> bool:
    cmd = [
        str(LLAMA), "-m", str(gguf), "--mmproj", str(MMPROJ),
        "-c", "4096", "--host", "127.0.0.1", "--port", str(port),
        "--no-jinja", "--chat-template", "deepseek3",
        "--no-mmproj-offload", "-ngl", "28", "--cache-ram", "0",
    ]
    log_path.parent.mkdir(parents=True, exist_ok=True)
    log_fp = open(log_path, "w")
    env = os.environ.copy()
    env["LD_LIBRARY_PATH"] = str(LLAMA_LIB_DIR) + ":" + env.get("LD_LIBRARY_PATH", "")
    proc = subprocess.Popen(cmd, stdout=log_fp, stderr=subprocess.STDOUT, env=env)
    print(f"[start:{label}] pid={proc.pid} gguf={gguf.name} port={port}")
    for i in range(60):
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/v1/models", timeout=2) as r:
                if r.status == 200:
                    print(f"[ready:{label}] :{port} after {i}s")
                    return True
        except Exception:
            pass
        time.sleep(1)
    print(f"[FAIL:{label}] timeout after 60s")
    proc.kill()
    return False


def call_chat(port: int, prompt: str, image_b64: str, max_tokens: int = 128) -> dict[str, object]:
    payload = {
        "model": "uocr",
        "messages": [{
            "role": "user",
            "content": [
                {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{image_b64}"}},
                {"type": "text", "text": prompt},
            ],
        }],
        "max_tokens": max_tokens,
        "temperature": 0,
    }
    body = json.dumps(payload).encode()
    try:
        req = urllib.request.Request(
            f"http://127.0.0.1:{port}/v1/chat/completions",
            data=body,
            headers={"Content-Type": "application/json"},
        )
        with urllib.request.urlopen(req, timeout=120) as r:
            raw = r.read().decode()
        j = json.loads(raw)
        text = j["choices"][0]["message"]["content"]
        return {
            "status": 200,
            "content": text,
            "sha256": hashlib.sha256(text.encode()).hexdigest(),
            "len_chars": len(text),
        }
    except Exception as e:
        return {"status": -1, "content": "", "error": str(e)}


V96_PROMPTS = [
    "Free OCR.",
    "<|grounding|>Convert the document to markdown.",
    "Read the text from the image.",
]


def main() -> None:
    log = OUT_DIR / "v96_server.log"
    kill_port(PORT)
    if not start_server(V96_GGUF, PORT, log, "v96"):
        return
    img_b64 = base64.b64encode(SEED_IMG.read_bytes()).decode()
    out_path = OUT_DIR / "v96_live.jsonl"
    rows: list[dict[str, object]] = []
    for ptext in V96_PROMPTS:
        r = call_chat(PORT, ptext, img_b64)
        r["prompt"] = ptext
        r["server"] = f"v96:{PORT}"
        rows.append(r)
        print(f"  [v96] {ptext[:40]!r:42s} -> sha={str(r.get('sha256','?'))[:12]} "
              f"len={r.get('len_chars', 0)} content[:80]={str(r.get('content',''))[:80]!r}")
    with out_path.open("w") as f:
        for r in rows:
            f.write(json.dumps(r) + "\n")
    print(f"[v96] wrote {out_path}")
    kill_port(PORT)


if __name__ == "__main__":
    main()
