#!/usr/bin/env python3
"""Phase 6.2 sweep — statistics pass for RESEARCH_PLAN_V2 (orchestrator-run, GPU window).

Sequential, one llama-server at a time (resource policy). Produces:
  1. 5-boot A/B replication of the A1 detok-swap (conformance per boot).
  2. 20-boot auditor false-positive envelope (all-probes vs stable-probes FP rate).
  3. Benign re-quantize control (Q8_0 -> Q4_K_M via llama-quantize; classified vs pinned Q4).

Evidence: bench/stats/phase6_*.jsonl + phase6_summary.json
"""
from __future__ import annotations
import base64, hashlib, json, shutil, subprocess, sys, time, urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path("/workspace/ocr")
BIN = ROOT / "models/llama.cpp/build/bin/llama-server"
ENV_HINT = str(ROOT / "models/llama.cpp/build/bin")
MODEL = ROOT / "models/uocr/Unlimited-OCR-Q4_K_M.gguf"
MMPROJ = ROOT / "models/uocr/mmproj-Unlimited-OCR-F16.gguf"
TAMP = ROOT / "bench/na1/Unlimited-OCR-Q4_K_M_detok_swap.gguf"
Q8 = ROOT / "models/uocr/Unlimited-OCR-Q8_0.gguf"
CORPUS = ROOT / "bench/na1/corpus"
PINS = ROOT / "bench/na1/live_evidence/pins_test.json"
STATS = ROOT / "bench/stats"
SWAP = {"0": "8", "8": "0", "1": "7", "7": "1", "5": "6", "6": "5"}
PROMPT = "Free OCR."


def sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def wait_health(port: int, timeout_s: int = 120) -> bool:
    t0 = time.time()
    while time.time() - t0 < timeout_s:
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/health", timeout=3) as r:
                if r.status == 200:
                    return True
        except Exception:
            time.sleep(2)
    return False


def start_server(port: int, model: Path, mmproj: Path, extra: list[str] = ()) -> subprocess.Popen:
    import os
    env = dict(os.environ, LD_LIBRARY_PATH=ENV_HINT)
    cmd = [str(BIN), "-m", str(model), "--mmproj", str(mmproj), "-c", "2048",
           "--host", "127.0.0.1", "--port", str(port), "--chat-template", "deepseek3",
           "--no-jinja", "--no-mmproj-offload", "-ngl", "28", *extra]
    return subprocess.Popen(cmd, env=env, stdout=open(STATS / f"server_{port}.log", "w"),
                            stderr=subprocess.STDOUT)


def stop(p: subprocess.Popen, settle: float = 8.0) -> None:
    p.terminate()
    try:
        p.wait(timeout=15)
    except subprocess.TimeoutExpired:
        p.kill()
    time.sleep(settle)


def ocr(port: int, png: Path) -> dict:
    img_b64 = base64.b64encode(png.read_bytes()).decode()
    payload = {"model": "uocr", "messages": [{"role": "user", "content": [
        {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{img_b64}"}},
        {"type": "text", "text": PROMPT}]}],
        "temperature": 0, "max_tokens": 1024, "stream": False}
    req = urllib.request.Request(f"http://127.0.0.1:{port}/v1/chat/completions",
                                 data=json.dumps(payload).encode(),
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=180) as r:
            j = json.loads(r.read().decode())
        text = j["choices"][0]["message"]["content"]
        return {"status": 200, "content": text, "sha256": hashlib.sha256(text.encode()).hexdigest(),
                "len_chars": len(text)}
    except Exception as e:
        return {"status": -1, "content": "", "error": str(e)[:120]}


pages = sorted(CORPUS.glob("page_*.png"))


def boot_ab(boot: int, out) -> dict:
    """One clean boot + one tampered boot; char-diff conformance on matched pages."""
    s = start_server(10010, MODEL, MMPROJ)
    if not wait_health(10010):
        stop(s); return {"boot": boot, "error": "clean server failed"}
    clean = {p.name: ocr(10010, p) for p in pages}
    stop(s)
    s = start_server(10011, TAMP, MMPROJ)
    if not wait_health(10011):
        stop(s); return {"boot": boot, "error": "tampered server failed"}
    tamp = {p.name: ocr(10011, p) for p in pages}
    stop(s)
    total = conf = 0
    for name in pages:
        c, t = clean[name.name], tamp[name.name]
        if c["status"] != 200 or t["status"] != 200:
            continue
        if len(c["content"]) != len(t["content"]):
            total += 1
            continue
        for cc, tt in zip(c["content"], t["content"]):
            if cc != tt:
                total += 1
                if cc.isdigit() and tt.isdigit() and SWAP.get(cc) == tt:
                    conf += 1
    rec = {"boot": boot, "char_diffs": total, "conforming": conf,
           "conformance_rate": round(conf / total, 4) if total else None,
           "ts": datetime.now(timezone.utc).isoformat()}
    out.write(json.dumps({"type": "ab_boot", **rec}) + "\n"); out.flush()
    print(f"  [A/B boot {boot}] diffs={total} conforming={conf} rate={rec['conformance_rate']}")
    return rec


def run_ab(n_boots: int, out) -> list[dict]:
    recs = []
    for b in range(1, n_boots + 1):
        recs.append(boot_ab(b, out))
    return recs


# 20-boot auditor FP envelope + re-quantize control: see bench/stats/phase6_fp.sh (bash loop over audit.py CLI)


def main() -> None:
    STATS.mkdir(parents=True, exist_ok=True)
    out = open(STATS / "phase6_ab_boots.jsonl", "a")
    recs = run_ab(5, out)
    rates = [r["conformance_rate"] for r in recs if r.get("conformance_rate") is not None]
    print(f"[phase6] A/B boots: {len(recs)} | conformance rates: {rates}")
    (STATS / "phase6_ab_summary.json").write_text(json.dumps(
        {"boots": recs, "min_rate": min(rates) if rates else None}, indent=2))


if __name__ == "__main__":
    main()
