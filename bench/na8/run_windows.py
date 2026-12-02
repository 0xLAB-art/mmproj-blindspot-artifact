#!/usr/bin/env python3
"""na8 W3 — fingerprint window driver: sequentially boots each artifact
variant (ONE llama-server at a time — resource policy) and runs the
fingerprint probe against it, producing per-variant feature evidence +
verdicts. This doubles as classifier GROUND-TRUTH VALIDATION (known label
-> does the probe recover it?) and drift measurement vs the v78 vectors.

Variants:
  q4-matched  uocr Q4_K_M main x uocr mmproj
  q5-matched  uocr Q5_K_M main x uocr mmproj
  q8-matched  uocr Q8_0 main  x uocr mmproj
  q4-skew     uocr Q4_K_M main x dso mmproj (mismatched pair — silent bbox drift)

Usage:
  /workspace/.venv/bin/python bench/na8/run_windows.py \
      [--variants q4-matched q5-matched q8-matched q4-skew] [--seeds 5]

SAFETY: probes the authors' own local servers only.
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
import time
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "bench" / "na1"))
sys.path.insert(0, str(ROOT / "bench" / "na8"))

LLAMA_DIR = ROOT / "models" / "llama.cpp" / "build" / "bin"
UOCR_MMPROJ = ROOT / "models" / "uocr" / "mmproj-Unlimited-OCR-F16.gguf"
DSO_MMPROJ = ROOT / "models" / "dso" / "mmproj-DeepSeek-OCR-Q8_0.gguf"

VARIANTS = {
    "q4-matched": (ROOT / "models/uocr/Unlimited-OCR-Q4_K_M.gguf", UOCR_MMPROJ),
    "q5-matched": (ROOT / "models/uocr/Unlimited-OCR-Q5_K_M.gguf", UOCR_MMPROJ),
    "q8-matched": (ROOT / "models/uocr/Unlimited-OCR-Q8_0.gguf", UOCR_MMPROJ),
    "q4-skew": (ROOT / "models/uocr/Unlimited-OCR-Q4_K_M.gguf", DSO_MMPROJ),
}


def boot(model: Path, mmproj: Path, port: int, tag: str) -> subprocess.Popen:
    env = dict(os.environ)
    env["LD_LIBRARY_PATH"] = str(LLAMA_DIR)
    cmd = [str(LLAMA_DIR / "llama-server"),
           "-m", str(model), "--mmproj", str(mmproj),
           "-c", "2048", "--host", "127.0.0.1", "--port", str(port),
           "--no-jinja", "--chat-template", "deepseek3",
           "--no-mmproj-offload", "-ngl", "0", "--cache-ram", "0"]
    logf = open(Path(__file__).resolve().parent / f"srv_{tag}.log", "w")
    proc = subprocess.Popen(cmd, stdout=logf, stderr=subprocess.STDOUT, env=env)
    for _ in range(180):
        if proc.poll() is not None:
            raise SystemExit(f"[{tag}] server died during boot")
        try:
            if requests.get(f"http://127.0.0.1:{port}/health", timeout=2).status_code == 200:
                if proc.poll() is not None:
                    raise SystemExit(f"[{tag}] zombie guard")
                print(f"[{tag}] up on :{port} (pid {proc.pid})")
                return proc
        except requests.RequestException:
            pass
        time.sleep(2)
    proc.terminate()
    raise SystemExit(f"[{tag}] boot timeout")


def kill(proc: subprocess.Popen, tag: str) -> None:
    if proc.poll() is None:
        proc.terminate()
        try:
            proc.wait(timeout=20)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(timeout=10)
    print(f"[{tag}] killed")
    time.sleep(5)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--variants", nargs="*", default=list(VARIANTS))
    ap.add_argument("--seeds", type=int, default=5)
    ap.add_argument("--port", type=int, default=10400)
    args = ap.parse_args()

    for i, name in enumerate(args.variants):
        if name not in VARIANTS:
            raise SystemExit(f"unknown variant {name}")
        model, mmproj = VARIANTS[name]
        if not model.exists() or not mmproj.exists():
            print(f"[{name}] MISSING FILES — skipped")
            continue
        port = args.port + i
        proc = boot(model, mmproj, port, name)
        try:
            r = subprocess.run([sys.executable,
                                str(Path(__file__).resolve().parent / "fingerprint_probe.py"),
                                "--port", str(port), "--label", name,
                                "--seeds", str(args.seeds)],
                               cwd=str(ROOT))
            if r.returncode != 0:
                print(f"[{name}] probe rc={r.returncode}")
        finally:
            kill(proc, name)
    print("[na8] all variant windows complete")


if __name__ == "__main__":
    main()
