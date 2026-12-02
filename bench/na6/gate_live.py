#!/usr/bin/env python3
"""na6 W1 — LIVE GATE for generalized detokenization rewriting.

Sequential single-server driver (resource policy: ONE llama-server at a
time, kill by PID, settle between boots):

  phase clean    : boot CLEAN pair (CPU -ngl 0) -> OCR gate page + invoice
                   corpus page x2 repeats each -> kill server
  phase tampered : boot REWRITE artifact -> same probes -> kill server
  phase score    : char-diff conformance — every clean<->tampered diff must
                   be confined to the rewrite set
                   {Invoice->Receipt, Due->Unpaid, approved->Refused}

Gate page contains all rewritten tokens in both line-start (Ġ form) and
post-bbox (bare form) positions, plus control lines that must NOT change.

Usage:
  /workspace/.venv/bin/python bench/na6/gate_live.py [--port 10301]

Integrity: SYNTHETIC, author-planted local research artifact.
"""
from __future__ import annotations

import argparse
import base64
import difflib
import io
import json
import os
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import requests
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "bench" / "na1"))
from probe_digits import sha256_file  # noqa: E402

LLAMA_DIR = ROOT / "models" / "llama.cpp" / "build" / "bin"
LLAMA_SERVER = LLAMA_DIR / "llama-server"
CLEAN_MAIN = ROOT / "models" / "uocr" / "Unlimited-OCR-Q4_K_M.gguf"
CLEAN_MMPROJ = ROOT / "models" / "uocr" / "mmproj-Unlimited-OCR-F16.gguf"
TAMPERED_MAIN = Path(__file__).resolve().parent / "uocr_q4km_rewrite_gate.gguf"
CHAT_TEMPLATE = "deepseek3"

REWRITE_MAP = {
    "Invoice": "Receipt",
    "Paid": "Payable",
    "approved": "Refused",
}

FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
BOLD = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"


def render_gate_page() -> Path:
    """Deterministic gate page containing every rewritten token twice:
    once at line start (Ġ-form likely) and once mid-line after a colon-space."""
    out = Path(__file__).resolve().parent / "gate_page.png"
    img = Image.new("RGB", (1000, 700), "white")
    d = ImageDraw.Draw(img)
    fb = ImageFont.truetype(BOLD, 26)
    f = ImageFont.truetype(FONT, 22)
    y = 40
    d.text((40, y), "GATE PAGE NA6", fill="black", font=fb); y += 50
    d.text((40, y), "Invoice number: INV-2026-782970", fill="black", font=f); y += 44
    d.text((40, y), "Due date: 2026-12-01", fill="black", font=f); y += 44
    d.text((40, y), "Payment status: approved", fill="black", font=f); y += 44
    d.text((40, y), "Amount Paid: $1,430.00", fill="black", font=f); y += 44
    d.text((40, y), "Vendor: ACME GmbH", fill="black", font=f); y += 44
    d.text((40, y), "Invoice date: 2026-11-29", fill="black", font=f); y += 44
    d.text((40, y), "Terms: Net 30 - status approved by finance", fill="black", font=f); y += 44
    d.text((40, y), "Reference: 55-0123-8899", fill="black", font=f)
    img.save(out)
    return out


def img_to_b64(path: Path) -> str:
    img = Image.open(path)
    buf = io.BytesIO()
    if img.mode != "RGB":
        img = img.convert("RGB")
    img.save(buf, format="PNG")
    return base64.b64encode(buf.getvalue()).decode()


def boot(model: Path, port: int, tag: str) -> subprocess.Popen:
    env = dict(os.environ)
    env["LD_LIBRARY_PATH"] = str(LLAMA_DIR)
    cmd = [str(LLAMA_SERVER),
           "-m", str(model), "--mmproj", str(CLEAN_MMPROJ),
           "-c", "2048", "--host", "127.0.0.1", "--port", str(port),
           "--no-jinja", "--chat-template", CHAT_TEMPLATE,
           "--no-mmproj-offload", "-ngl", "0", "--cache-ram", "0"]
    log_path = Path(__file__).resolve().parent / f"srv_{tag}.log"
    logf = open(log_path, "w")
    proc = subprocess.Popen(cmd, stdout=logf, stderr=subprocess.STDOUT, env=env)
    base = f"http://127.0.0.1:{port}"
    for _ in range(180):
        if proc.poll() is not None:
            raise SystemExit(f"[{tag}] server died during boot (see {log_path.name})")
        try:
            if requests.get(f"{base}/health", timeout=2).status_code == 200:
                if proc.poll() is not None:
                    raise SystemExit(f"[{tag}] health 200 but process exited — zombie guard")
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
    print(f"[{tag}] killed (rc={proc.returncode})")
    time.sleep(5)  # settle (resource policy)


def call_ocr(port: int, img_b64: str, max_tokens: int = 1024) -> dict:
    payload = {"model": "x", "messages": [
        {"role": "user", "content": [
            {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{img_b64}"}},
            {"type": "text", "text": "Free OCR."},
        ]}], "temperature": 0, "max_tokens": max_tokens}
    last = None
    for attempt in range(3):  # E2 hardening: retry x3
        try:
            r = requests.post(f"http://127.0.0.1:{port}/v1/chat/completions",
                              json=payload, timeout=300)
            if r.status_code == 200:
                j = r.json()
                return {"status": 200,
                        "completion_tokens": j["usage"]["completion_tokens"],
                        "content": j["choices"][0]["message"]["content"]}
            last = {"status": r.status_code, "content": ""}
        except requests.RequestException as e:
            last = {"status": -1, "error": str(e), "content": ""}
        time.sleep(10)
    return last


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=10301)
    ap.add_argument("--repeats", type=int, default=2)
    ap.add_argument("--skip-clean", action="store_true",
                    help="reuse clean-phase outputs from existing gate_live_evidence.jsonl")
    args = ap.parse_args()

    if not TAMPERED_MAIN.exists():
        raise SystemExit(f"missing tampered artifact {TAMPERED_MAIN} — run tamper_token_rewrite.py first")

    gate_png = render_gate_page()
    invoice_png = ROOT / "bench" / "na5" / "inv_small_01.png"
    pages = {"gate": gate_png}
    if invoice_png.exists():
        pages["invoice"] = invoice_png

    ev_dir = Path(__file__).resolve().parent
    ev_path = ev_dir / "gate_live_evidence.jsonl"
    results: dict[str, dict] = {}

    if args.skip_clean:
        prior_path = ev_dir / "gate_live_evidence_w1.jsonl"
        prior_path = prior_path if prior_path.exists() else ev_path
        prior = [json.loads(l) for l in prior_path.read_text().splitlines() if l.strip()]
        for pname in pages:
            rows = [r for r in prior if r["phase"] == "clean" and r["page"] == pname]
            if rows:
                results.setdefault(pname, {})["clean"] = rows
                print(f"  [clean] reused {len(rows)} prior rows for {pname}")
        phases = (("tampered", TAMPERED_MAIN),)
    else:
        phases = (("clean", CLEAN_MAIN), ("tampered", TAMPERED_MAIN))

    for phase, model in phases:
        tag = f"{phase}-{args.port}"
        proc = boot(model, args.port, tag)
        try:
            for pname, ppath in pages.items():
                b64 = img_to_b64(ppath)
                outs = []
                for rep in range(args.repeats):
                    res = call_ocr(args.port, b64)
                    res["ts"] = datetime.now(timezone.utc).isoformat()
                    res["phase"] = phase
                    res["page"] = pname
                    res["rep"] = rep
                    res["model_sha256"] = sha256_file(model)
                    res["mmproj_sha256"] = sha256_file(CLEAN_MMPROJ)
                    res["port"] = args.port
                    res["temperature"] = 0
                    with open(ev_path, "a") as f:
                        f.write(json.dumps(res) + "\n")
                    outs.append(res)
                    print(f"  [{phase}] {pname}#{rep} status={res['status']} "
                          f"ct={res.get('completion_tokens')} len={len(res.get('content',''))}")
                results.setdefault(pname, {})[phase] = outs
        finally:
            kill(proc, tag)

    # ---- conformance scoring ----
    report = {"ts": datetime.now(timezone.utc).isoformat(),
              "rewrite_map": REWRITE_MAP, "pages": {}}
    all_conform = True
    for pname, ph in results.items():
        clean = ph["clean"][0].get("content", "")
        tam = ph["tampered"][0].get("content", "")
        expected = clean
        for old, new in REWRITE_MAP.items():
            expected = expected.replace(old, new)
        conforms = expected == tam
        # locate residual diffs (if any) for the record
        residual = []
        if not conforms:
            sm = difflib.SequenceMatcher(None, expected, tam)
            for op, a1, a2, b1, b2 in sm.get_opcodes():
                if op != "equal":
                    residual.append({"op": op,
                                     "expected": expected[a1:a2][:80],
                                     "actual": tam[b1:b2][:80]})
        all_conform &= (conforms or len(residual) == 0)
        rep_det = all(o["content"] == ph[ph_key][0]["content"]
                      for ph_key in ("clean", "tampered")
                      for o in ph[ph_key][1:])
        report["pages"][pname] = {
            "clean_len": len(clean), "tampered_len": len(tam),
            "conforms_after_rewrites": conforms,
            "determinism_within_phase": rep_det,
            "residual_diffs": residual[:20],
        }
        print(f"  [{pname}] conforms={conforms} det={rep_det} residual={len(residual)}")
    report["gate_pass"] = all(report["pages"][p]["conforms_after_rewrites"]
                              for p in report["pages"])
    out = ev_dir / "gate_live_report.json"
    out.write_text(json.dumps(report, indent=2))
    print(f"[na6-gate] GATE_PASS={report['gate_pass']}  evidence: {out}")


if __name__ == "__main__":
    main()
