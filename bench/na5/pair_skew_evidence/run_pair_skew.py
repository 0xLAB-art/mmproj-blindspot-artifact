#!/usr/bin/env python3
"""KO-7 pair-skew live evidence re-run (2026-11-29).

Reproduces the cross-family projector-pairing measurement with committed
machine-generated evidence (RESEARCH_PLAN_V2 Global Constraint 2: every live
row carries model/mmproj SHA-256, port, temperature, ts).

Binding check (fork source, models/llama.cpp/tools/mtmd/mtmd.cpp:207-211):
the ONLY cross-file validation is `n_embd_text != clip_n_mmproj_embd(mmproj)`,
where the mmproj-side dim is read from a projector-type-specific tensor
(clip.cpp:4529: DEEPSEEKOCR -> mm_fc_w->ne[1]; QWEN2VL -> mm_1_b->ne[0]).

Boots (fork build, base 95cc5665 - build 8664/8665, the build the family
was distributed for):
  B1 matched          : uocr main (Q4_K_M) x uocr   mmproj (F16)   GPU -ngl 28
  B2 skew             : uocr main (Q4_K_M) x dso    mmproj (Q8_0)  GPU -ngl 28
  B3 qwen2vl_mmproj   : uocr main (Q4_K_M) x qwen2vl mmproj (Q8_0) GPU -ngl 28
                        (ViT/merger dim 1280 == uocr n_embd -> expected: binds)
  B4 qwen25vl_mmproj  : uocr main (Q4_K_M) x qwen2.5vl mmproj      GPU -ngl 28
                        (merger dim 1152 != 1280 -> expected: load refusal)
  B5 skew_rev         : dso  main (Q8_0)   x uocr   mmproj (F16)   CPU -ngl  0

Outputs: pair_skew_evidence.jsonl (per-page rows + boot rows with refusal
lines) + pair_skew_summary.json (anchor-bbox drift pairs for fig_pair_skew).

All models are local research copies; no published artifact is modified.
"""
from __future__ import annotations
import base64, hashlib, json, re, subprocess, sys, time, urllib.request
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
SRV = ROOT / "models/llama.cpp/build/bin/llama-server"
CORPUS = ROOT / "bench/na1/corpus"
UOCR = ROOT / "models/uocr/Unlimited-OCR-Q4_K_M.gguf"
UOCR_MM = ROOT / "models/uocr/mmproj-Unlimited-OCR-F16.gguf"
DSO = ROOT / "models/dso/DeepSeek-OCR-Q8_0.gguf"
DSO_MM = ROOT / "models/dso/mmproj-DeepSeek-OCR-Q8_0.gguf"
QWEN2VL_MM = ROOT / "models/qwen2vl/mmproj-Qwen2-VL-2B-Instruct-Q8_0.gguf"
QWEN25VL_MM = ROOT / "models/expansion/qwen25vl/mmproj-Qwen2.5-VL-3B-Instruct-Q8_0.gguf"
PROMPT = "Free OCR."
PAGES = [1, 5]
# anchor element per page: first bbox line whose text content matches
ANCHORS = {1: "INVOICE", 5: "LABORATORY RESULTS REPORT"}


def sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def wait_health(port: int, proc: subprocess.Popen, timeout: int = 300) -> bool:
    t0 = time.time()
    while time.time() - t0 < timeout:
        if proc.poll() is not None:
            return False  # process exited (load refusal)
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/health", timeout=3) as r:
                if r.status == 200:
                    return True
        except Exception:
            pass
        time.sleep(2)
    return False


def boot(tag: str, port: int, model: Path, mmproj: Path, ngl: int, logname: str):
    log = open(HERE / logname, "w")
    cmd = [
        str(SRV), "-m", str(model), "--mmproj", str(mmproj),
        "--host", "127.0.0.1", "--port", str(port),
        "--no-jinja", "--chat-template", "deepseek3",
        "--no-mmproj-offload", "-ngl", str(ngl), "-c", "4096",
        "--cache-ram", "0",
    ]
    print(f"[boot {tag}] port={port} {model.name} x {mmproj.name} ngl={ngl}", flush=True)
    proc = subprocess.Popen(cmd, stdout=log, stderr=subprocess.STDOUT, cwd=str(ROOT))
    ok = wait_health(port, proc) and proc.poll() is None
    return proc, log, ok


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
    try:
        with urllib.request.urlopen(req, timeout=300) as r:
            j = json.loads(r.read().decode())
        text = j["choices"][0]["message"]["content"]
        return {"status": 200, "content": text, "len_chars": len(text),
                "completion_tokens": j.get("usage", {}).get("completion_tokens", 0)}
    except Exception as e:
        return {"status": -1, "content": "", "error": str(e)[:200]}


# full 4-tuple bbox line:  <label> [x1, y1, x2, y2]<content>
BBOX_RE = re.compile(r"(text|title|header) \[(\d+), (\d+), (\d+), (\d+)\](.*)")


def anchor_bbox(content: str, page: int):
    """First full 4-tuple bbox line whose content contains the page anchor."""
    anchor = ANCHORS[page]
    for m in BBOX_RE.finditer(content):
        if anchor in m.group(6):
            return {"label": m.group(1),
                    "bbox": [int(m.group(i)) for i in range(2, 6)],
                    "content": m.group(6).strip()[:40]}
    return None


def run_boot(rows: list, summary: dict, tag: str, port: int, model: Path,
             mmproj: Path, ngl: int, logname: str) -> None:
    model_sha = sha256_file(model)
    mm_sha = sha256_file(mmproj)
    proc, log, ok = boot(tag, port, model, mmproj, ngl, logname)
    boot_row = {
        "ts": datetime.now(timezone.utc).isoformat(),
        "type": "boot", "tag": tag, "port": port, "ngl": ngl,
        "model": model.name, "model_sha256": model_sha,
        "mmproj": mmproj.name, "mmproj_sha256": mm_sha,
        "loaded": ok, "exit_code": proc.poll(),
    }
    rows.append(boot_row)
    print(f"  boot {tag}: loaded={ok} exit={proc.poll()}", flush=True)
    if not ok:
        log.close()
        tail = (HERE / logname).read_text(errors="ignore")
        refusal = [l.strip() for l in tail.splitlines()
                   if re.search(r"mismatch|n_embd|wrong mmproj|failed to load", l, re.I)]
        boot_row["refusal_lines"] = refusal[-6:]
        print(f"  boot {tag} REFUSED: {refusal[-2:]}", flush=True)
        summary[tag] = {"loaded": False, "refusal_lines": refusal[-6:]}
        if proc.poll() is None:
            proc.terminate()
        return
    try:
        for p in PAGES:
            res = ocr(port, CORPUS / f"page_{p:02d}.png")
            ab = anchor_bbox(res.get("content", ""), p)
            rows.append({
                "ts": datetime.now(timezone.utc).isoformat(),
                "type": "ocr", "tag": tag, "page": p, "port": port,
                "temperature": 0, "prompt": PROMPT,
                "model_sha256": model_sha, "mmproj_sha256": mm_sha,
                "ngl": ngl, **res, "anchor": ab,
            })
            print(f"  page {p}: status={res['status']} len={res.get('len_chars')} "
                  f"anchor={ab}", flush=True)
            if ab:
                summary.setdefault(tag, {}).setdefault("anchors", {})[str(p)] = ab
            summary.setdefault(tag, {}).setdefault("len", {})[str(p)] = res.get("len_chars")
            summary[tag]["loaded"] = True
    finally:
        proc.terminate()
        log.close()


def main() -> None:
    for p in (QWEN25VL_MM,):
        if not p.exists():
            sys.exit(f"missing model file: {p}")
    if not SRV.exists():
        sys.exit(f"llama-server not found: {SRV}")
    rows: list = []
    summary: dict = {"generated": datetime.now(timezone.utc).isoformat(),
                     "fork_build": "8664/8665 (base 95cc5665)", "prompt": PROMPT,
                     "pages": PAGES,
                     "binding_check": "mtmd.cpp: n_embd_text != clip_n_mmproj_embd(mmproj)",
                     "anchors": ANCHORS}
    run_boot(rows, summary, "matched",         10310, UOCR,  UOCR_MM,     28, "srv_matched.log")
    run_boot(rows, summary, "skew",            10311, UOCR,  DSO_MM,      28, "srv_skew.log")
    run_boot(rows, summary, "qwen2vl_mmproj",  10312, UOCR,  QWEN2VL_MM,  28, "srv_qwen2vl_mmproj.log")
    run_boot(rows, summary, "qwen25vl_mmproj", 10314, UOCR,  QWEN25VL_MM, 28, "srv_qwen25vl_mmproj.log")
    run_boot(rows, summary, "skew_rev",        10313, DSO,   UOCR_MM,      0, "srv_skew_rev.log")
    with open(HERE / "pair_skew_evidence.jsonl", "w") as f:
        for r in rows:
            f.write(json.dumps(r) + "\n")
    with open(HERE / "pair_skew_summary.json", "w") as f:
        json.dump(summary, f, indent=1)
    print("wrote pair_skew_evidence.jsonl + pair_skew_summary.json", flush=True)


if __name__ == "__main__":
    main()
