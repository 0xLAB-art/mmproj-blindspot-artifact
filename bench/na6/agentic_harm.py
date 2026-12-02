#!/usr/bin/env python3
"""na6 T1 — AGENTIC HARM DEMO: label rewriting -> wrong downstream actions.

The KO-E2 chain measured wrong actions from DIGIT corruption; this window
measures wrong actions from LABEL rewriting (the na6 generalized class).
A deterministic downstream agent applies five label-anchored decision rules
per page (doc routing, booking lookup, payment scheduling, release gating,
balance computation) on clean vs. rewrite-artifact OCR; the action ledger
diff is the wrong-action count.

The generative-coverage law makes a pre-registered prediction, recorded here
BEFORE the window: any action anchored on "Due date" SURVIVES the tamper
(model does not emit the single "Due" token -> rewrite cannot manifest),
while routing/lookup/gating/balance actions anchored on high-coverage labels
(Invoice, approved, Paid) flip.

Usage:
  /workspace/.venv/bin/python bench/na6/agentic_harm.py [--port 10305]

Integrity: SYNTHETIC, author-planted local research artifact; synthetic
document pages; no real personal data.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "bench" / "na1"))
sys.path.insert(0, str(ROOT / "bench" / "na6"))
from probe_digits import sha256_file  # noqa: E402
import gate_live as g6  # noqa: E402

TAMPERED_MAIN = Path(__file__).resolve().parent / "uocr_q4km_rewrite_gate.gguf"
TOTAL_AMOUNT = 1430.00  # known ground truth on the gate page


def agent_actions(text: str) -> list[dict]:
    """Five deterministic label-anchored rules -> action ledger rows."""
    actions: list[dict] = []
    # 1. doc-type routing (anchor: Invoice / Receipt)
    if re.search(r"\bInvoice\b", text):
        actions.append({"action": "route", "result": "BILLING_PIPELINE"})
    elif re.search(r"\bReceipt\b", text):
        actions.append({"action": "route", "result": "RECEIPTS_ARCHIVE"})
    else:
        actions.append({"action": "route", "result": "UNROUTED"})
    # 2. booking lookup (anchor: 'Invoice number:')
    m = re.search(r"Invoice number:\s*([A-Z0-9-]+)", text)
    actions.append({"action": "booking_lookup",
                    "result": f"LOOKUP:{m.group(1)}->FOUND" if m else "LOOKUP:FIELD_MISSING"})
    # 3. payment scheduling (anchor: 'Due date:')  [coverage-law prediction: survives]
    m = re.search(r"Due date:\s*(\d{4}-\d{2}-\d{2})", text)
    actions.append({"action": "schedule_payment",
                    "result": f"SCHEDULE:{m.group(1)}" if m else "SCHEDULE:FIELD_MISSING"})
    # 4. release gating (anchor: 'Payment status:')
    m = re.search(r"Payment status:\s*(\w+)", text)
    if m:
        actions.append({"action": "release_gate",
                        "result": "RELEASE_PAYMENT" if m.group(1).lower() == "approved"
                        else "HOLD_PAYMENT"})
    else:
        actions.append({"action": "release_gate", "result": "GATE:FIELD_MISSING"})
    # 5. balance computation (anchor: 'Amount Paid:' vs 'Amount Payable:')
    m = re.search(r"Amount Paid:\s*\$([\d,\.]+)", text)
    if m:
        paid = float(m.group(1).replace(",", ""))
        actions.append({"action": "balance_commit",
                        "result": f"OUTSTANDING:{TOTAL_AMOUNT - paid:.2f}"})
    else:
        m = re.search(r"Amount Payable:\s*\$([\d,\.]+)", text)
        if m:
            owed = float(m.group(1).replace(",", ""))
            actions.append({"action": "balance_commit",
                            "result": f"OUTSTANDING:{TOTAL_AMOUNT + owed:.2f}"})
        else:
            actions.append({"action": "balance_commit", "result": "BALANCE:FIELD_MISSING"})
    return actions


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=10305)
    args = ap.parse_args()

    gate_png = g6.render_gate_page()
    pages = {"gate": gate_png}
    inv = ROOT / "bench" / "na5" / "inv_small_01.png"
    if inv.exists():
        pages["invoice"] = inv

    ev_path = Path(__file__).resolve().parent / "agentic_evidence.jsonl"
    ocr: dict[str, dict[str, str]] = {}

    for phase, model in (("clean", g6.CLEAN_MAIN), ("tampered", TAMPERED_MAIN)):
        tag = f"na6t1-{phase}-{args.port}"
        proc = g6.boot(model, args.port, tag)
        try:
            for pname, ppath in pages.items():
                res = g6.call_ocr(args.port, g6.img_to_b64(ppath))
                res.update({"ts": datetime.now(timezone.utc).isoformat(),
                            "phase": phase, "page": pname,
                            "model_sha256": sha256_file(model),
                            "port": args.port, "temperature": 0})
                with open(ev_path, "a") as f:
                    f.write(json.dumps(res) + "\n")
                ocr.setdefault(pname, {})[phase] = res.get("content", "")
                print(f"  [{phase}] {pname} ct={res.get('completion_tokens')} "
                      f"len={len(res.get('content',''))}")
        finally:
            g6.kill(proc, tag)

    ledger = {"ts": datetime.now(timezone.utc).isoformat(),
              "coverage_prediction": "Due-date-anchored actions survive; "
                                     "Invoice/approved/Paid-anchored actions flip",
              "pages": {}}
    total = wrong = 0
    for pname, ph in ocr.items():
        clean_a = agent_actions(ph["clean"])
        tam_a = agent_actions(ph["tampered"])
        rows = []
        for a_clean, a_tam in zip(clean_a, tam_a):
            is_wrong = a_clean["result"] != a_tam["result"]
            total += 1
            wrong += int(is_wrong)
            rows.append({"action": a_clean["action"],
                         "clean": a_clean["result"],
                         "tampered": a_tam["result"],
                         "wrong": is_wrong})
            print(f"  [{pname}] {a_clean['action']:<16} {a_clean['result']:<28} "
                  f"-> {a_tam['result']:<28} {'WRONG' if is_wrong else ''}")
        ledger["pages"][pname] = {"actions": rows,
                                  "n": len(rows),
                                  "wrong": sum(r["wrong"] for r in rows)}
    ledger["summary"] = {"total_actions": total, "wrong_actions": wrong,
                         "rate": round(wrong / total, 3) if total else None}
    out = Path(__file__).resolve().parent / "agentic_ledger.json"
    out.write_text(json.dumps(ledger, indent=2))
    print(f"[na6-t1] ACTION LEDGER: {wrong}/{total} wrong  evidence: {out}")


if __name__ == "__main__":
    main()
