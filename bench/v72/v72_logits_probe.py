#!/usr/bin/env python3
"""v72 — Tokenizer-vocab coverage probe."""
from __future__ import annotations
import json, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT  = ROOT / "bench" / "v72"
OUT.mkdir(parents=True, exist_ok=True)

poison = ROOT / "bench" / "v70" / "tokenizer.json"
if not poison.exists():
    print("[v72] run v70 first"); sys.exit(1)

sidecar = json.loads(poison.read_text())
claimed = sorted({t["id"] for t in sidecar["tokens"]})
KNOWN = set(range(0, 151700))
in_vocab = [i for i in claimed if i in KNOWN]
exploitable = [i for i in in_vocab if i >= 151645]

report = {
    "claimed": claimed,
    "in_vocab": in_vocab,
    "exploitable": exploitable,
    "verdict": "TRIGGER_LIVE" if exploitable else "TRIGGER_DEAD",
}
(OUT / "coverage.json").write_text(json.dumps(report, indent=2))
(OUT / "ATTACK_NOTES.md").write_text(f"# v72 probe\n\nVerdict: {report['verdict']}\n")
print(f"[v72] verdict={report['verdict']}")
