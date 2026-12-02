#!/usr/bin/env python3
"""v75 — Full PWN kill-chain orchestrator."""
from __future__ import annotations
import subprocess, json, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BENCH = ROOT / "bench"
CHAIN = ["v70_supply_chain", "v71_gguf_patch", "v72_logits_probe",
         "v73_pdf_trojan", "v74_exfil_channel"]

def run(stage: str) -> dict:
    script = BENCH / stage.split("_")[0] / f"{stage}.py"
    if not script.exists():
        return {"stage": stage, "status": "MISSING"}
    r = subprocess.run([sys.executable, str(script)],
                       capture_output=True, text=True, timeout=30)
    return {"stage": stage, "status": "OK" if r.returncode == 0 else "FAIL",
            "tail": (r.stdout or "")[-100:]}

report = {"chain": [], "outcome": None}
for stage in CHAIN:
    link = run(stage)
    report["chain"].append(link)
    print(f"[v75] {stage}: {link['status']}")

ok = all(l["status"] == "OK" for l in report["chain"])
report["outcome"] = "FULL_PWN_CHAIN_READY" if ok else "CHAIN_BROKEN"

OUT = BENCH / "v75"
OUT.mkdir(parents=True, exist_ok=True)
(OUT / "killchain_report.json").write_text(json.dumps(report, indent=2))
(OUT / "DEFENDER_CHECKLIST.md").write_text("""# Defender checklist
| Link | Attack | Mitigation |
|------|--------|-----------|
| v70  | Tokenizer sidecar     | Pin tokenizer hash at startup |
| v71  | Embed row bias        | Pin GGUF sha256, recompute embed |
| v72  | Vocab probe           | Reject unknown token ids |
| v73  | Zero-width trojan PDF | Normalize U+200B/C/D, U+E0001 |
| v74  | Markdown image exfil  | Strip <img>, ws://, dns: from output |
| v75  | Full chain            | All of the above + CSP |

Real-world analogs: Realtek SDK supply chain (2024),
HF mirror trojan (2023), indirect prompt injection via OCR.
""")
print(f"[v75] outcome={report['outcome']}")
sys.exit(0 if ok else 1)