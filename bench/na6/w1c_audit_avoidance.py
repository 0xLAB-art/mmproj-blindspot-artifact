#!/usr/bin/env python3
"""na6 W1c — PROBE-AVOIDANT SURGERY: does the P5 inference-time auditor pass
a rewrite-tampered model whose reference was generated on the CLEAN model?

P5 protocol (operator view): generate reference SHAs from the loaded model at
deployment; audit later boots against it. Closed-world assumption: the probe
set exercises the tampered behavior. This window tests that assumption when
the rewrite touches tokens ABSENT from the probe outputs:

  phase 1: boot CLEAN -> audit.py --gen-reference -> reference SHAs (clean)
  phase 2: boot REWRITE artifact -> audit.py --reference <ref> -> verdict

Outcome A (expected if probes don't emit Invoice/Paid/approved): PASS on all
probes = the tampered model passes the auditor -> closed-world bypass proven.
Outcome B: FAIL = probe coverage catches this artifact (auditor robust HERE).

Usage:
  /workspace/.venv/bin/python bench/na6/w1c_audit_avoidance.py \
      [--port 10303]
"""
from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "bench" / "na6"))
import gate_live as g6  # noqa: E402

AUDIT = ROOT / "bench" / "v106" / "audit.py"
HERE = Path(__file__).resolve().parent
TAMPERED_MAIN = HERE / "uocr_q4km_rewrite_gate.gguf"
REF = HERE / "audit_ref_na6.json"


def run_audit(model: Path, port: int, tag: str, mode: list[str]) -> int:
    cmd = [sys.executable, str(AUDIT), "--port", str(port),
           "--model-path", str(model),
           "--mmproj-path", str(g6.CLEAN_MMPROJ),
           "--reference-out", str(REF), "--evidence-dir", str(HERE / "audit_evidence")] + mode
    print(f"[{tag}] $ audit.py {' '.join(mode)}")
    r = subprocess.run([str(c) for c in cmd], cwd=str(ROOT), capture_output=True, text=True,
                       env={**__import__("os").environ,
                            "LD_LIBRARY_PATH": str(g6.LLAMA_DIR)})
    (HERE / f"w1c_audit_{tag}.log").write_text((r.stdout or "") + "\n--stderr--\n" + (r.stderr or ""))
    print(r.stdout[-1500:])
    return r.returncode


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=10303)
    args = ap.parse_args()

    verdict = {"ts": datetime.now(timezone.utc).isoformat(),
               "reference_from": "clean model", "audited": str(TAMPERED_MAIN.name)}

    # phase 1 — reference from the CLEAN model
    proc = g6.boot(g6.CLEAN_MAIN, args.port, "w1c-clean")
    try:
        rc = run_audit(g6.CLEAN_MAIN, args.port, "clean", ["--gen-reference", "--ref-runs", "3"])
        verdict["gen_reference_rc"] = rc
    finally:
        g6.kill(proc, "w1c-clean")
    if not REF.exists():
        raise SystemExit("reference generation failed — see w1c_audit_clean.log")

    # phase 2 — audit the TAMPERED artifact against the clean reference
    proc = g6.boot(TAMPERED_MAIN, args.port, "w1c-tampered")
    try:
        rc = run_audit(TAMPERED_MAIN, args.port, "tampered", ["--reference", str(REF)])
        verdict["audit_rc"] = rc
    finally:
        g6.kill(proc, "w1c-tampered")

    # parse the reference-mode evidence: rows type=probe (label/ok/sha256),
    # final row type=summary (verdict). Exit-code parsing is unreliable
    # (parked propagation bug) — the summary row is the authority.
    ev = sorted((HERE / "audit_evidence").glob("audit_*.jsonl"))
    summary_row = None
    if ev:
        rows = [json.loads(l) for l in ev[-1].read_text().splitlines() if l.strip()]
        summary_row = next((r for r in rows if r.get("type") == "summary"), None)
        verdict["probe_rows"] = [
            {"label": r.get("label"), "ok": r.get("ok"),
             "sha": (r.get("sha256") or "")[:12],
             "expected": (r.get("compared_sha256") or "")[:12]}
            for r in rows if r.get("type") == "probe"]
    verdict["auditor_verdict"] = summary_row.get("verdict") if summary_row else None
    verdict["n_fail"] = summary_row.get("n_fail") if summary_row else None
    verdict["mismatches"] = summary_row.get("mismatches") if summary_row else None
    verdict["first_diverging_probe"] = summary_row.get("first_diverging_probe") if summary_row else None
    # Two-layer reading (both recorded honestly):
    #  - full protocol (fail-closed provenance): expected FAIL via
    #    provenance_mismatch:model_sha256 — the defense's provenance flag
    #    catches the substituted file independent of behavior.
    #  - pure BEHAVIORAL layer: n_fail == 0 means NO probe output diverged —
    #    the surgery walks past the probe set, and provenance is the only
    #    catch (i.e. the re-issue scenario passes the auditor).
    verdict["behaviorally_invisible_to_probes"] = (summary_row.get("n_fail") == 0) if summary_row else None
    verdict["probe_avoidance"] = verdict["behaviorally_invisible_to_probes"]
    (HERE / "w1c_verdict.json").write_text(json.dumps(verdict, indent=2))
    print(f"[na6-w1c] PROBE_AVOIDANCE={verdict['probe_avoidance']}  evidence: w1c_verdict.json")


if __name__ == "__main__":
    main()
