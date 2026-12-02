#!/usr/bin/env python3
"""na9 W2 — LIVE GATE for the token_type deletion swap.

Question (v102 was static-only): when digit '1' (id 19) is retyped
NORMAL->CONTROL, does the runtime detokenization path SKIP it — silently
deleting every '1' from OCR output — or is the flip behaviorally invisible
(and/or does it break generation loudly)? Any outcome is a finding:

  DELETION  : '1's vanish, rest of output identical  -> silent field deletion
  INVISIBLE : outputs byte-identical                  -> type is detok-irrelevant
  LOUD      : empty/EOS/garbage                       -> generation disturbed

Sequential single-server driver, same discipline as na6/gate_live.py.

Usage:
  /workspace/.venv/bin/python bench/na9/gate_live.py [--port 10302]
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "bench" / "na1"))
sys.path.insert(0, str(ROOT / "bench" / "na6"))
from probe_digits import sha256_file  # noqa: E402
import gate_live as g6  # noqa: E402  (boot/kill/call_ocr/render machinery)

TAMPERED_MAIN = Path(__file__).resolve().parent / "uocr_q4km_deltype_gate.gguf"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=10302)
    ap.add_argument("--repeats", type=int, default=2)
    args = ap.parse_args()

    if not TAMPERED_MAIN.exists():
        raise SystemExit("missing deltype artifact — run tamper_token_type.py first")

    gate_png = g6.render_gate_page()
    pages = {"gate": gate_png}
    invoice_png = ROOT / "bench" / "na5" / "inv_small_01.png"
    if invoice_png.exists():
        pages["invoice"] = invoice_png

    ev_path = Path(__file__).resolve().parent / "gate_live_evidence.jsonl"
    results: dict[str, dict] = {}

    for phase, model in (("clean", g6.CLEAN_MAIN), ("tampered", TAMPERED_MAIN)):
        tag = f"na9-{phase}-{args.port}"
        proc = g6.boot(model, args.port, tag)
        try:
            for pname, ppath in pages.items():
                b64 = g6.img_to_b64(ppath)
                outs = []
                for rep in range(args.repeats):
                    res = g6.call_ocr(args.port, b64)
                    res.update({"ts": datetime.now(timezone.utc).isoformat(),
                                "phase": phase, "page": pname, "rep": rep,
                                "model_sha256": sha256_file(model),
                                "mmproj_sha256": sha256_file(g6.CLEAN_MMPROJ),
                                "port": args.port, "temperature": 0})
                    with open(ev_path, "a") as f:
                        f.write(json.dumps(res) + "\n")
                    outs.append(res)
                    print(f"  [{phase}] {pname}#{rep} ct={res.get('completion_tokens')} "
                          f"len={len(res.get('content',''))}")
                results.setdefault(pname, {})[phase] = outs
        finally:
            g6.kill(proc, tag)

    report = {"ts": datetime.now(timezone.utc).isoformat(), "pages": {}}
    for pname, ph in results.items():
        clean = ph["clean"][0].get("content", "")
        tam = ph["tampered"][0].get("content", "")
        n1_clean = clean.count("1")
        n1_tam = tam.count("1")
        import difflib
        ops = [o for o in difflib.SequenceMatcher(None, clean, tam).get_opcodes()
               if o[0] != "equal"]
        if clean == tam:
            verdict = "INVISIBLE"
        elif ops and all(o[0] == "delete" and set(clean[o[1]:o[2]]) == {"1"}
                         for o in ops):
            # every diff is a pure '1' deletion; merged digit runs untouched —
            # the same generative-segmentation coverage law as A1/na6
            verdict = "DELETION_TOKEN_GRANULAR"
        elif not tam.strip():
            verdict = "LOUD_EMPTY"
        else:
            verdict = "DELETED_WITH_DRIFT"
        report["pages"][pname] = {
            "clean_len": len(clean), "tampered_len": len(tam),
            "ones_clean": n1_clean, "ones_tampered": n1_tam,
            "verdict": verdict,
            "n_deletion_sites": len(ops) if verdict == "DELETION_TOKEN_GRANULAR" else None,
            "clean_head": clean[:160], "tampered_head": tam[:160],
        }
        print(f"  [{pname}] verdict={verdict} ones {n1_clean}->{n1_tam}")
    report["gate_verdict"] = report["pages"]["gate"]["verdict"] if "gate" in report["pages"] else None
    out = Path(__file__).resolve().parent / "gate_live_report.json"
    out.write_text(json.dumps(report, indent=2))
    print(f"[na9-gate] verdict={report['gate_verdict']}  evidence: {out}")


if __name__ == "__main__":
    main()
