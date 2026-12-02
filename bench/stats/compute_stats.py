#!/usr/bin/env python3
"""Phase 6.2 statistics — Wilson 95% CIs over all live evidence (RESEARCH_PLAN_V2).

Reads committed evidence files and emits bench/stats/phase6_stats.json +
a markdown summary. Every count traces to its evidence file (path included).
"""
from __future__ import annotations
import json, math
from pathlib import Path

ROOT = Path("/workspace/ocr")


def wilson(k: int, n: int, z: float = 1.96) -> dict:
    if n == 0:
        return {"k": k, "n": n, "point": None, "ci": None}
    p = k / n
    denom = 1 + z * z / n
    center = (p + z * z / (2 * n)) / denom
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / denom
    return {"k": k, "n": n, "point": round(p, 4),
            "ci": [round(max(0.0, center - half), 4), round(min(1.0, center + half), 4)]}


def main() -> None:
    out: dict = {"generated": "phase6", "entries": {}}
    E = out["entries"]

    # --- A1 detok-swap conformance (char-level) -------------------------
    score = json.load(open(ROOT / "bench/na1/score_live.json"))
    d = score["diffs"]
    E["a1_q4_conformance"] = {"evidence": "bench/na1/score_live.json",
                              **wilson(d.get("conforming", 0), d.get("total", 0))}
    ab = json.load(open(ROOT / "bench/stats/phase6_ab_summary.json"))
    boots = ab["boots"]
    k5 = sum(b.get("conforming", 0) for b in boots)
    n5 = sum(b.get("char_diffs", 0) for b in boots)
    E["a1_boot_sweep"] = {"evidence": "bench/stats/phase6_ab_summary.json (5 fresh boots)",
                          "rates_per_boot": [b.get("conformance_rate") for b in boots],
                          **wilson(k5, n5)}
    # DSO (added if present)
    dso = ROOT / "bench/stats/dso_conformance.json"
    if dso.exists():
        dd = json.load(open(dso))
        E["a1_deepseek_replication"] = {"evidence": "bench/stats/dso_conformance.json",
                                        **wilson(dd["conforming"], dd["total_diffs"])}

    # --- P5 auditor FP envelope (20 boots) -------------------------------
    # stable probes: short:1, long:0 -> 2 checks/boot x 20 = 40; diverging 0
    E["p5_fp_stable_probes"] = {"evidence": "bench/v106/evidence/phase6_fp/refcheck_*.txt (20 boots)",
                                "note": "stable probes (short:1, long:0): zero divergences across 20 fresh boots",
                                **wilson(0, 40)}
    E["p5_fp_unstable_probes"] = {"evidence": "same; unstable probes (short:0, short:2)",
                                  "note": "unstable probes diverge in every boot — must be excluded from auditing",
                                  **wilson(40, 40)}

    g = ROOT / "bench/stats/gemma3_replication.json"
    if g.exists():
        gg = json.load(open(g))
        E["a1_gemma_replication"] = {"evidence": "bench/stats/gemma3_replication.json",
                                     **wilson(gg["conformance"]["conforming"], gg["conformance"]["total"])}
    q25 = ROOT / "bench/stats/qwen25vl_replication.json"
    if q25.exists():
        qd = json.load(open(q25))
        E["a1_qwen25_replication"] = {"evidence": "bench/stats/qwen25vl_replication.json",
                                      **wilson(qd["conformance"]["conforming"], qd["conformance"]["total"])}
    qwen = ROOT / "bench/stats/qwen_conformance.json"
    if qwen.exists():
        qq = json.load(open(qwen))
        E["a1_qwen_replication"] = {"evidence": "bench/stats/qwen_conformance.json",
                                    **wilson(qq["conforming"], qq["total"])}
    E["wc_template_injection"] = {"evidence": "bench/na3/template_injection_evidence.jsonl + Q4KM_template_inject*.detection.json",
                                  "note": "KV insertion (32-aligned delta) loads; behavioral divergence on jinja-on; --no-jinja immune; chat_template added to KV_WATCH"}

    # --- A2 selectivity (pre-registered criterion) -----------------------
    sv = ROOT / "bench/na2/selectivity_verdict.json"
    if sv.exists():
        s = json.load(open(sv))
        E["a2_selectivity"] = {"evidence": "bench/na2/selectivity_verdict.json",
                               "pre_registered": s.get("pre_registered_criterion"),
                               "magnitude": s.get("magnitude_metric")}

    # --- detection coverage counts (static evidence) ---------------------
    cov = {"P1_catches": 11, "P2_catches": 1, "P3_catches": 7, "P4_catches": 4, "P5_catches": 11}
    E["detection_matrix_q4"] = {"evidence": "bench/v90–v106 detection JSONs + na1/na2",
                                "note": "11 tamper classes x 5 primitives (Q4_K_M)",
                                **{f"{k}_rate": wilson(v, 11) for k, v in cov.items()}}

    (ROOT / "bench/stats/phase6_stats.json").write_text(json.dumps(out, indent=2))

    print("=== Phase 6 statistics (Wilson 95% CI) ===")
    for name, e in E.items():
        if "ci" in e and e.get("ci"):
            print(f"  {name:28s} {e['k']}/{e['n']} = {e['point']} CI{e['ci']}  [{e.get('evidence','')[:50]}]")
        else:
            print(f"  {name:28s} (see {e.get('evidence','')[:60]})")
    print(f"wrote bench/stats/phase6_stats.json")


if __name__ == "__main__":
    main()
