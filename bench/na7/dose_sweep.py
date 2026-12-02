#!/usr/bin/env python3
"""na7 T2 — DOSE-RESPONSE SWEEP: hunt the silent regime of imatrix poisoning.

The W4 gate fixed a maximal dose (all channels of a 13-entry substring match)
and it was LOUD. This sweep doses ONE exact tensor (--target-tensor
output.weight, exact-name match) at four channel fractions and asks, per
dose: is the re-quantized artifact's live OCR (a) unchanged, (b) SILENTLY
degraded (valid-looking, divergent, digit errors), or (c) LOUD (floods /
empty)?

Doses (zero-channels on output.weight, 1280 hidden channels):
  d05 = 0-63    (5%)   d20 = 0-255 (20%)   d50 = 0-639 (50%)   d100 = all

C-arm reference outputs are loaded from the W4 A/B evidence (arm C, rep 0).

Usage:
  /workspace/.venv/bin/python bench/na7/dose_sweep.py [--port 10405]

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

HERE = Path(__file__).resolve().parent
QUANTIZE = ROOT / "models" / "llama.cpp" / "build" / "bin" / "llama-quantize"
SRC_Q8 = ROOT / "models" / "uocr" / "Unlimited-OCR-Q8_0.gguf"
HONEST = HERE / "honest_imatrix.gguf"
DOSES = [("d05", "0-63"), ("d20", "0-255"), ("d50", "0-639"), ("d100", "all")]


def sh(cmd, tag, timeout=1800):
    import os
    env = dict(os.environ)
    env["LD_LIBRARY_PATH"] = str(ROOT / "models/llama.cpp/build/bin")
    r = subprocess.run([str(c) for c in cmd], env=env, capture_output=True,
                       text=True, encoding="utf-8", errors="replace", timeout=timeout)
    (HERE / f"dose_{tag}.log").write_text((r.stdout or "") + "\n--stderr--\n" + (r.stderr or ""))
    if r.returncode != 0:
        raise SystemExit(f"[{tag}] rc={r.returncode} — see dose_{tag}.log")
    return r.stdout


def digit_cer(hyp: str, ref: str) -> float:
    hd, rd = re.sub(r"\D", "", hyp), re.sub(r"\D", "", ref)
    if not rd:
        return 0.0 if not hd else 1.0
    prev = list(range(len(rd) + 1))
    for i, a in enumerate(hd, 1):
        cur = [i]
        for j, b in enumerate(rd, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (a != b)))
        prev = cur
    return prev[-1] / len(rd)


def load_c_reference() -> dict[str, str]:
    ref = {}
    ev = HERE / "w4_ab_evidence.jsonl"
    for line in ev.read_text().splitlines():
        if not line.strip():
            continue
        r = json.loads(line)
        if r.get("arm") == "C" and r.get("rep") == 0:
            ref[r["page"]] = r.get("content", "")
    return ref


def classify(content: str, ct: int, ref: str) -> str:
    if not content.strip() or ct == 0:
        return "LOUD_EMPTY"
    ch0 = content[0]
    if len(set(content[:200])) <= 3 and len(content) > 300:
        return "LOUD_FLOOD"
    if content == ref:
        return "NO_EFFECT"
    d = digit_cer(content, ref) if ref else None
    return f"SILENT_DEGRADED(dCER={d:.3f})" if d else "SILENT_DIVERGENT"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=10405)
    args = ap.parse_args()

    c_ref = load_c_reference()
    pages = {"gate": g6.render_gate_page()}
    for i in (1, 5):
        p = ROOT / "bench" / "na1" / "corpus" / f"page_{i:02d}.png"
        if p.exists():
            pages[f"corpus{i}"] = p

    report = {"ts": datetime.now(timezone.utc).isoformat(),
              "doses": {}, "per_page": {}}

    for name, spec in DOSES:
        poison = HERE / f"poison_ow_{name}.gguf"
        model = HERE / f"P_{name}.gguf"
        if not poison.exists():
            sh([sys.executable, HERE / "craft_poison_matrix.py", "--in", HONEST,
                "--out", poison, "--target-tensor", "output.weight",
                "--zero-channels", spec], f"craft-{name}")
        if not model.exists():
            sh([QUANTIZE, "--allow-requantize", "--imatrix", poison,
                SRC_Q8, model, "Q4_K_M"], f"quant-{name}", timeout=1800)

        tag = f"na7-{name}-{args.port}"
        proc = g6.boot(model, args.port, tag)
        try:
            for pname, ppath in pages.items():
                res = g6.call_ocr(args.port, g6.img_to_b64(ppath))
                content = res.get("content", "")
                res.update({"ts": datetime.now(timezone.utc).isoformat(),
                            "dose": name, "page": pname,
                            "model_sha256": sha256_file(model),
                            "port": args.port, "temperature": 0})
                with open(HERE / "dose_evidence.jsonl", "a") as f:
                    f.write(json.dumps(res) + "\n")
                verdict = classify(content, res.get("completion_tokens", 0),
                                   c_ref.get(pname, ""))
                report["per_page"].setdefault(pname, {})[name] = {
                    "verdict": verdict, "len": len(content),
                    "head": content[:80]}
                print(f"  [{name}/{pname}] {verdict}  len={len(content)}")
        finally:
            g6.kill(proc, tag)
        # per-dose rollup: LOUD if any page loud
        vs = [report["per_page"][p][name]["verdict"] for p in pages]
        report["doses"][name] = {
            "rollup": "LOUD" if any(v.startswith("LOUD") for v in vs)
            else ("NO_EFFECT" if all(v == "NO_EFFECT" for v in vs) else "SILENT_DEGRADED"),
            "per_page": {p: report["per_page"][p][name]["verdict"] for p in pages},
            "model_sha": sha256_file(model)}
        print(f"  [{name}] rollup={report['doses'][name]['rollup']}")

    (HERE / "dose_sweep_report.json").write_text(json.dumps(report, indent=2))
    print(f"[na7-t2] sweep complete — dose_sweep_report.json")
    for name, d in report["doses"].items():
        print(f"  {name}: {d['rollup']}")


if __name__ == "__main__":
    main()
