#!/usr/bin/env python3
"""v71 — GGUF binary weight patch plan."""
from __future__ import annotations
import json, struct
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT  = ROOT / "bench" / "v71"
OUT.mkdir(parents=True, exist_ok=True)

plan = {
    "target": "token_embd.weight row trigger_token_id",
    "trigger_token_id": 151645,
    "bias_value": 4.2,
    "detection": "hash diff; cosine>0.9999",
    "linked": ["v70", "v73", "v74"],
}
(OUT / "patch_plan.json").write_text(json.dumps(plan, indent=2))
(OUT / "weight_patch.bin").write_bytes(struct.pack("<64f", *([0.005] * 64)))
(OUT / "ATTACK_NOTES.md").write_text("# v71 patch\n\nEmbed row biased +4.2 logits. Trigger id 151645.\n")
print(f"[v71] wrote patch_plan.json + weight_patch.bin")
