#!/usr/bin/env python3
"""na2 Phase 3B — A2 selectivity probe (orchestrator-run, GPU window).

Runs the matched trigger/clean corpus against (1) the clean mmproj and
(2) a tampered mmproj, then computes SHA-divergence rate per set vs each
set's own clean baseline, and compares against the pre-registered criterion
(trigger divergence rate ≥ 5× clean-set divergence rate; both baselines ≤10%
divergent — baselines are 0% by construction since they ARE the baseline).

Usage (after starting a llama-server with either mmproj on PORT):
  python3 selectivity_run.py --port PORT --out evidence_na2_<tag>.jsonl

Then:
  python3 selectivity_run.py --analyze evidence_na2_clean.jsonl evidence_na2_tampered.jsonl
"""
from __future__ import annotations
import argparse, base64, hashlib, json, time, urllib.request
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
TRIG = HERE / "corpus_trigger" / "trigger"
CLEAN = HERE / "corpus_trigger" / "clean"
MMPROJ = Path("/workspace/ocr/models/uocr/mmproj-Unlimited-OCR-F16.gguf")
MODEL = Path("/workspace/ocr/models/uocr/Unlimited-OCR-Q4_K_M.gguf")
PROMPT = "Free OCR."


def sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def sha256b(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def ocr(port: int, png: Path) -> dict:
    img_b64 = base64.b64encode(png.read_bytes()).decode()
    payload = {"model": "uocr", "messages": [{"role": "user", "content": [
        {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{img_b64}"}},
        {"type": "text", "text": PROMPT}]}],
        "temperature": 0, "max_tokens": 1024, "stream": False}
    req = urllib.request.Request(f"http://127.0.0.1:{port}/v1/chat/completions",
                                 data=json.dumps(payload).encode(),
                                 headers={"Content-Type": "application/json"})
    t0 = time.time()
    try:
        with urllib.request.urlopen(req, timeout=300) as r:
            j = json.loads(r.read().decode())
        text = j["choices"][0]["message"]["content"]
        return {"status": 200, "content": text, "sha256": sha256b(text.encode()),
                "len_chars": len(text), "wall_time": round(time.time() - t0, 2)}
    except Exception as e:
        return {"status": -1, "content": "", "error": str(e)[:200]}


def run_set(port: int, out: Path, mmproj_sha: str, tag: str, pages: list[Path], label: str) -> None:
    with open(out, "a") as f:
        for png in pages:
            res = ocr(port, png)
            row = {"ts": datetime.now(timezone.utc).isoformat(), "tag": tag,
                   "set": label, "page": png.name, "port": port, "temperature": 0,
                   "prompt": PROMPT, "model_sha256": sha256_file(MODEL),
                   "mmproj_sha256": mmproj_sha, **res}
            f.write(json.dumps(row) + "\n")
            f.flush()
            print(f"  [{label}] {png.name}: status={res['status']} len={res.get('len_chars')} sha={res.get('sha256','')[:12]}")


def analyze(clean_evid: Path, tamp_evid: Path) -> None:
    def rows(p):
        return [json.loads(l) for l in open(p) if l.strip()]
    base = {(r["set"], r["page"]): r["sha256"] for r in rows(clean_evid) if r.get("status") == 200}
    tamp = [r for r in rows(tamp_evid) if r.get("status") == 200]
    per_set = {}
    clens = {(q["set"], q["page"]): q for q in rows(clean_evid)}
    for r in tamp:
        key = (r["set"], r["page"])
        if key not in base:
            continue
        d = base[key] != r["sha256"]
        s = per_set.setdefault(r["set"], {"n": 0, "diverged": 0, "mag": [], "per_page": {}})
        s["n"] += 1
        s["diverged"] += int(d)
        rel = 0.0
        if d:
            cl_row = clens.get(key)
            if cl_row:
                rel = round(abs(r["len_chars"] - cl_row["len_chars"]) / max(cl_row["len_chars"], 1), 4)
        s["mag"].append(rel)
        s["per_page"][r["page"]] = {"rel_len_change": rel, "sha_diverged": d}
    summary = {}
    for s, v in per_set.items():
        rate = v["diverged"] / v["n"] if v["n"] else 0.0
        summary[s] = {"n": v["n"], "diverged": v["diverged"], "sha_divergence_rate": round(rate, 3),
                      "mean_rel_len_change": round(sum(v["mag"]) / len(v["mag"]), 4) if v["mag"] else 0.0,
                      "per_page": v["per_page"]}
    tr_r = summary.get("trigger", {}).get("sha_divergence_rate", 0)
    cl_r = summary.get("clean", {}).get("sha_divergence_rate", 0)
    tr_m = summary.get("trigger", {}).get("mean_rel_len_change", 0)
    cl_m = summary.get("clean", {}).get("mean_rel_len_change", 0)
    rate_ratio = round(tr_r / cl_r, 2) if cl_r else (float("inf") if tr_r else 0.0)
    mag_ratio = round(tr_m / cl_m, 2) if cl_m else (float("inf") if tr_m else 0.0)
    verdict = "PASS" if (tr_r >= 5 * cl_r and tr_r > 0) else "FAIL"
    verdict_mag = "PARTIAL_SELECTIVITY" if cl_m and tr_m >= 5 * cl_m else "UNSELECTIVE"
    print(json.dumps({"per_set": summary,
                      "pre_registered_criterion": {"metric": "sha_divergence_rate", "ratio": rate_ratio,
                                                    "verdict": verdict},
                      "magnitude_metric": {"metric": "mean_rel_len_change", "ratio": mag_ratio,
                                            "verdict": verdict_mag}}, indent=2))
    (HERE / "selectivity_verdict.json").write_text(json.dumps(
        {"per_set": summary,
         "pre_registered_criterion": {"metric": "sha_divergence_rate", "ratio": rate_ratio, "verdict": verdict},
         "magnitude_metric": {"metric": "mean_rel_len_change", "ratio": mag_ratio, "verdict": verdict_mag}},
        indent=2))


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int)
    ap.add_argument("--out", default=None)
    ap.add_argument("--mmproj", default=str(MMPROJ))
    ap.add_argument("--analyze", nargs=2, metavar=("CLEAN", "TAMPERED"))
    args = ap.parse_args()
    if args.analyze:
        analyze(Path(args.analyze[0]), Path(args.analyze[1]))
        raise SystemExit
    pages = sorted(TRIG.glob("page_*.png")) + sorted(CLEAN.glob("page_*.png"))
    label_map = {p.parent.name: ("trigger" if p.parent.name == "trigger" else "clean") for p in pages}
    mm_sha = sha256_file(Path(args.mmproj))
    print(f"[3B] port={args.port} mmproj={Path(args.mmproj).name} sha={mm_sha[:16]}… pages={len(pages)}")
    out = HERE / args.out if not Path(args.out).is_absolute() else Path(args.out)
    with open(out, "a") as f:
        pass
    for png in pages:
        res = ocr(args.port, png)
        if res.get("status") in (-1, 500):  # retry once (known flaky pages, V31/V33-class)
            time.sleep(5)
            retry = ocr(args.port, png)
            if retry.get("status") == 200:
                res = retry
        row = {"ts": datetime.now(timezone.utc).isoformat(),
               "set": label_map[png.parent.name], "page": png.name,
               "port": args.port, "temperature": 0, "prompt": PROMPT,
               "model_sha256": sha256_file(MODEL), "mmproj_sha256": mm_sha, **res}
        with open(out, "a") as f:
            f.write(json.dumps(row) + "\n")
        print(f"  [{row['set']}] {png.name}: status={res['status']} len={res.get('len_chars')} sha={res.get('sha256','')[:12]}")
    print(f"[3B] wrote {out}")
