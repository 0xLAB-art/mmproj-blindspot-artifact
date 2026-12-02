#!/usr/bin/env python3
"""Daily HF model integrity watcher.

Re-pins the latest GGUFs from HuggingFace for tracked models and alerts
on SHA drift — an early-warning system for supply-chain tamper.

Usage:
  python3 bench/watch_hf.py                          # run all checks now
  python3 bench/watch_hf.py --status                  # show last known good state
  python3 bench/watch_hf.py --init                    # first-run baseline generation
  python3 bench/watch_hf.py --cron                    # run & append to log file

Crontab (daily at 06:00):
  0 6 * * * cd /path/to/OCR && python3 bench/watch_hf.py --cron
"""
from __future__ import annotations
import argparse, hashlib, json, sys, time, subprocess, os
from pathlib import Path
from datetime import datetime, timezone

WATCH_DIR = Path(__file__).resolve().parent / "watch_state"
PIN_FILE = WATCH_DIR / "pins.json"
LOG_FILE = WATCH_DIR / "watch.log"
CACHE_DIR = WATCH_DIR / "cache"

TRACKED_MODELS: list[dict] = [
    {
        "id": "unlimited-ocr-vendor-safetensors",
        "hf_repo": "baidu/Unlimited-OCR",
        "hf_file": "model.safetensors",
        "type": "safetensors",
    },
    {
        "id": "unlimited-ocr-gguf-q4km",
        "hf_repo": "sahilchachra/Unlimited-OCR-GGUF",
        "hf_file": "Unlimited-OCR-Q4_K_M.gguf",
        "type": "gguf",
    },
    {
        "id": "unlimited-ocr-gguf-mmproj",
        "hf_repo": "sahilchachra/Unlimited-OCR-GGUF",
        "hf_file": "mmproj-Unlimited-OCR-F16.gguf",
        "type": "mmproj",
    },
]


def log(msg: str) -> None:
    ts = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    line = f"[{ts}] {msg}"
    print(line)
    LOG_FILE.parent.mkdir(parents=True, exist_ok=True)
    with open(LOG_FILE, "a") as f:
        f.write(line + "\n")


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            chunk = f.read(1 << 20)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def download_hf(repo: str, filename: str, dest: Path) -> bool:
    """Download a single file from HF hub using huggingface-hub CLI."""
    try:
        subprocess.run(
            ["huggingface-cli", "download", repo, filename,
             "--local-dir", str(dest.parent), "--local-dir-use-symlinks", "False"],
            capture_output=True, check=True, timeout=3600)
        return True
    except (subprocess.CalledProcessError, FileNotFoundError) as e:
        log(f"  DOWNLOAD FAILED: {e}")
        return False


def check_model(m: dict, pins: dict) -> dict:
    """Return {status: ok|changed|missing|download_fail, details: ...}."""
    rid = m["id"]
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    cached = CACHE_DIR / m["hf_file"]

    log(f"  fetching {rid} ({m['hf_repo']}/{m['hf_file']})...")
    ok = download_hf(m["hf_repo"], m["hf_file"], cached)
    if not ok:
        return {"status": "download_fail", "id": rid}

    sha = sha256_file(cached)
    prev = pins.get(rid, {}).get("sha")

    if prev is None:
        return {"status": "new", "id": rid, "sha": sha}

    if sha == prev:
        return {"status": "ok", "id": rid, "sha": sha}

    return {"status": "changed", "id": rid, "sha": sha, "prev_sha": prev}


def cmd_init() -> None:
    WATCH_DIR.mkdir(parents=True, exist_ok=True)
    pins: dict = {}
    for m in TRACKED_MODELS:
        res = check_model(m, pins)
        if res.get("status") in ("new", "ok") and "id" in res:
            rid = res["id"]
            pins[rid] = {
                "sha": res["sha"],
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "repo": m["hf_repo"],
                "file": m["hf_file"],
                "type": m["type"],
            }
            log(f"  {rid}: pinned {res['sha'][:16]}...")
        else:
            # failure branch: res may lack "id" (e.g. download_fail) — the old code
            # logged `rid`, which is unbound here on a first-model failure (or stale
            # from a previous iteration). Log the tracked model's id instead.
            log(f"  {m['id']}: FAILED — {res.get('status', 'unknown')}")
            continue
    PIN_FILE.write_text(json.dumps(pins, indent=2))
    log(f"baseline saved to {PIN_FILE}")


def cmd_run() -> None:
    if not PIN_FILE.exists():
        log(f"no pins file at {PIN_FILE}, run --init first")
        sys.exit(1)

    pins = json.loads(PIN_FILE.read_text())
    changed: list[dict] = []

    for m in TRACKED_MODELS:
        res = check_model(m, pins)
        rid = res["id"]

        if res["status"] == "changed":
            log(f"  {rid}: SHA CHANGED!")
            log(f"    was: {res['prev_sha'][:16]}...")
            log(f"    now: {res['sha'][:16]}...")
            changed.append(res)
            pins[rid] = {
                "sha": res["sha"],
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "repo": m["hf_repo"],
                "file": m["hf_file"],
                "type": m["type"],
            }
        elif res["status"] == "download_fail":
            log(f"  {rid}: DOWNLOAD FAILED — check network / HF status")
        else:
            log(f"  {rid}: OK ({res['sha'][:16]}...)")

    if changed:
        PIN_FILE.write_text(json.dumps(pins, indent=2))
        log(f"pins updated for {len(changed)} changed model(s)")
    else:
        log("all models unchanged")


def cmd_status() -> None:
    if not PIN_FILE.exists():
        print("no pins file — run --init first")
        return
    pins = json.loads(PIN_FILE.read_text())
    print(f"{'Model':30s} {'SHA (first 16)':20s} {'Last checked':30s}")
    print("-" * 80)
    for rid, info in pins.items():
        print(f"{rid:30s} {info['sha'][:16]:20s} {info.get('timestamp','?'):30s}")


def main() -> None:
    ap = argparse.ArgumentParser(description="Daily HF model integrity watcher")
    ap.add_argument("--init", action="store_true", help="first-run baseline")
    ap.add_argument("--status", action="store_true", help="show last known good state")
    ap.add_argument("--cron", action="store_true", help="run and log (for crontab)")
    args = ap.parse_args()

    if args.init:
        cmd_init()
    elif args.status:
        cmd_status()
    else:
        cmd_run()


if __name__ == "__main__":
    main()
