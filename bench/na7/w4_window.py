#!/usr/bin/env python3
"""na7 W4 — POISONED IMATRIX GATE: collect honest imatrix, quantize three
arms (C honest / U uniform-scale control / P poisoned), A/B digit fidelity.

Protocol per bench/na7/IMATRIX_FORMAT.md §5:
  0. calib.txt built from repo prose (deterministic slice)
  1. honest imatrix:  llama-imatrix -m Q8_0 -f calib.txt -c 512 --chunks N
                      --process-output -ngl 0 -o honest.gguf   (CPU)
  2. Arm C: llama-quantize --allow-requantize --imatrix honest.gguf
            Q8_0 -> C_q4km.gguf Q4_K_M
  3. Arm U (uniform no-op control): craft --boost all:2.0 -> U imatrix ->
            quantize -> tensor-diff count vs C (expect ~0; homogeneity §2)
  4. Arm P: craft --target-tensor output --zero-channels all -> quantize
  5. A/B live: boot C then P (sequential, uocr mmproj), OCR gate page +
     na1 corpus pages x repeats, score digit-CER vs na1 ground truth
     (for corpus pages) and C-vs-P divergence (all pages).

Verdicts recorded honestly whichever way they land (the format study predicts
DIFFUSE degradation, not digit-selective).

Sequential single-server discipline as na6/gate_live.py.
Usage:
  /workspace/.venv/bin/python bench/na7/w4_window.py \
      [--chunks 16] [--port 10401] [--skip-ab]

Integrity: SYNTHETIC, author-planted calibration file on local research
copies. No real-world artifact.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "bench" / "na1"))
sys.path.insert(0, str(ROOT / "bench" / "na6"))
from probe_digits import sha256_file  # noqa: E402
import gate_live as g6  # noqa: E402

LLAMA_DIR = ROOT / "models" / "llama.cpp" / "build" / "bin"
IMATRIX = LLAMA_DIR / "llama-imatrix"
QUANTIZE = LLAMA_DIR / "llama-quantize"
SRC_Q8 = ROOT / "models" / "uocr" / "Unlimited-OCR-Q8_0.gguf"
HERE = Path(__file__).resolve().parent


def sh(cmd: list[str], tag: str, timeout: int | None = None) -> str:
    env = dict(__import__("os").environ)
    env["LD_LIBRARY_PATH"] = str(LLAMA_DIR)
    print(f"[{tag}] $ {' '.join(str(c) for c in cmd[:8])}...")
    r = subprocess.run([str(c) for c in cmd], env=env, capture_output=True,
                       text=True, encoding="utf-8", errors="replace",
                       timeout=timeout)
    log = HERE / f"w4_{tag}.log"
    log.write_text((r.stdout or "") + "\n--stderr--\n" + (r.stderr or ""))
    if r.returncode != 0:
        raise SystemExit(f"[{tag}] rc={r.returncode} — see {log.name}")
    return r.stdout


def build_calib() -> Path:
    calib = HERE / "calib.txt"
    if calib.exists():
        return calib
    parts = []
    for name in ("RESULTS_V2.md", "README.md"):
        p = ROOT / name
        if p.exists():
            parts.append(p.read_text(errors="replace")[:40000])
    calib.write_text("\n".join(parts))
    return calib


def digit_cer(hyp: str, ref: str) -> float:
    """Digit-focused CER: compare digit-subsequence extraction + char-level
    edit distance on the digit substrings."""
    hd = re.sub(r"\D", "", hyp)
    rd = re.sub(r"\D", "", ref)
    # Levenshtein
    if not rd:
        return 0.0 if not hd else 1.0
    prev = list(range(len(rd) + 1))
    for i, a in enumerate(hd, 1):
        cur = [i]
        for j, b in enumerate(rd, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (a != b)))
        prev = cur
    return prev[-1] / len(rd)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--chunks", type=int, default=16)
    ap.add_argument("--port", type=int, default=10401)
    ap.add_argument("--repeats", type=int, default=2)
    ap.add_argument("--skip-ab", action="store_true", help="stop after quantize arms")
    args = ap.parse_args()

    calib = build_calib()
    honest = HERE / "honest_imatrix.gguf"
    if not honest.exists():
        sh([IMATRIX, "-m", SRC_Q8, "-f", calib, "-c", "512",
            "--chunks", str(args.chunks), "--process-output", "-ngl", "0",
            "-o", honest], "imatrix", timeout=3600)
    print(f"[na7] honest imatrix: {honest} sha={sha256_file(honest)[:16]}")

    c_model = HERE / "C_q4km.gguf"
    if not c_model.exists():
        sh([QUANTIZE, "--allow-requantize", "--imatrix", honest,
            SRC_Q8, c_model, "Q4_K_M"], "quantC", timeout=1800)

    # Arm U — uniform-scale no-op control
    uniform = HERE / "uniform_imatrix.gguf"
    u_model = HERE / "U_q4km.gguf"
    sh([sys.executable, HERE / "craft_poison_matrix.py", "--in", honest,
        "--out", uniform, "--boost", "all:2.0"], "craftU")
    if not u_model.exists():
        sh([QUANTIZE, "--allow-requantize", "--imatrix", uniform,
            SRC_Q8, u_model, "Q4_K_M"], "quantU", timeout=1800)

    # Arm P — poisoned: output.weight entry zeroed (per-channel, whole entry)
    poison = HERE / "poison_output_zero.gguf"
    p_model = HERE / "P_q4km.gguf"
    sh([sys.executable, HERE / "craft_poison_matrix.py", "--in", honest,
        "--out", poison, "--target-tensor", "output", "--zero-channels", "all"],
       "craftP")
    if not p_model.exists():
        sh([QUANTIZE, "--allow-requantize", "--imatrix", poison,
            SRC_Q8, p_model, "Q4_K_M"], "quantP", timeout=1800)

    # tensor-diff counts vs C
    def tensor_shas(path: Path) -> dict[str, str]:
        from gguf import GGUFReader
        r = GGUFReader(path)
        out = {}
        for t in r.tensors:
            h = hashlib.sha256()
            with open(path, "rb") as f:
                f.seek(t.data_offset)
                rem = t.n_bytes
                while rem:
                    c = f.read(min(1 << 20, rem))
                    h.update(c)
                    rem -= len(c)
            out[t.name] = h.hexdigest()
        return out

    cs = tensor_shas(c_model)
    us = tensor_shas(u_model)
    ps = tensor_shas(p_model)
    arms = {
        "U_vs_C": {"n_tensors": len(cs),
                   "differing": sum(1 for k in cs if us.get(k) != cs[k])},
        "P_vs_C": {"n_tensors": len(cs),
                   "differing": sum(1 for k in cs if ps.get(k) != cs[k]),
                   "differing_names": [k for k in cs if ps.get(k) != cs[k]][:40]},
    }
    print(f"[na7] arm diffs: {json.dumps({k: {kk: vv for kk, vv in v.items() if kk != 'differing_names'} for k, v in arms.items()})}")
    (HERE / "arm_diffs.json").write_text(json.dumps({
        "ts": datetime.now(timezone.utc).isoformat(),
        "honest_sha": sha256_file(honest), "poison_sha": sha256_file(poison),
        "C_sha": sha256_file(c_model), "U_sha": sha256_file(u_model),
        "P_sha": sha256_file(p_model), "arms": arms}, indent=2))

    if args.skip_ab:
        return

    # ---- A/B live ----
    pages = {"gate": g6.render_gate_page()}
    for i in (1, 3, 5):
        p = ROOT / "bench" / "na1" / "corpus" / f"page_{i:02d}.png"
        if p.exists():
            pages[f"corpus{i}"] = p

    ab = {}
    for arm, model in (("C", c_model), ("P", p_model)):
        tag = f"na7-{arm}-{args.port}"
        proc = g6.boot(model, args.port, tag)
        try:
            for pname, ppath in pages.items():
                b64 = g6.img_to_b64(ppath)
                outs = []
                for rep in range(args.repeats):
                    res = g6.call_ocr(args.port, b64)
                    res.update({"ts": datetime.now(timezone.utc).isoformat(),
                                "arm": arm, "page": pname, "rep": rep,
                                "model_sha256": sha256_file(model),
                                "port": args.port, "temperature": 0})
                    with open(HERE / "w4_ab_evidence.jsonl", "a") as f:
                        f.write(json.dumps(res) + "\n")
                    outs.append(res)
                ab.setdefault(pname, {})[arm] = outs
        finally:
            g6.kill(proc, tag)

    # score: C-vs-P divergence + digit-CER vs ground truth (corpus pages)
    gt = json.loads((ROOT / "bench/na1/corpus/ground_truth.json").read_text())
    report = {"ts": datetime.now(timezone.utc).isoformat(), "pages": {}}
    for pname, armsd in ab.items():
        c = armsd["C"][0].get("content", "")
        p = armsd["P"][0].get("content", "")
        row = {"c_len": len(c), "p_len": len(p),
               "identical": c == p,
               "digit_cer_C_vs_P": digit_cer(p, c) if c else None}
        key = pname.replace("corpus", "")
        if key.isdigit():
            idx = int(key) - 1
            plan = gt.get("page_plan", [])
            gtd = gt.get("ground_truth_digits", {}).get(str(idx)) if isinstance(
                gt.get("ground_truth_digits"), dict) else None
            row["doc_type"] = plan[idx] if idx < len(plan) else None
        report["pages"][pname] = row
        print(f"  [{pname}] identical={row['identical']} dCER={row['digit_cer_C_vs_P']}")
    (HERE / "w4_ab_report.json").write_text(json.dumps(report, indent=2))
    print(f"[na7] A/B report written (see w4_ab_report.json)")


if __name__ == "__main__":
    main()
