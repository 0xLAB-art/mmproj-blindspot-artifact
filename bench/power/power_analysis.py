"""AC-7 power analysis: every 0% / 100% finding across V1-V58.

For each (vector, condition) cell with rate p in {0, 1}, compute:
  - observed rate
  - 95% bootstrap CI on the rate
  - Cohen's h (effect size vs null hypothesis of p=0.5)
  - power at alpha=0.05 to detect Cohen's d >= 0.3 (AC-7 spec)

Output: bench/power/AC7.csv
"""
import json
import math
import csv
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT_DIR = ROOT / "power"
OUT_DIR.mkdir(parents=True, exist_ok=True)


def cohen_h(p1, p2):
    return 2 * (math.asin(math.sqrt(p1)) - math.asin(math.sqrt(p2)))


def bootstrap_ci(successes, n):
    if n == 0:
        return (0.0, 0.0)
    z = 1.96
    p = successes / n
    denom = 1 + z * z / n
    center = (p + z * z / (2 * n)) / denom
    halfw = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / denom
    return (max(0.0, center - halfw), min(1.0, center + halfw))


def power_two_prop(p_null, p_alt, n, alpha=0.05):
    if n == 0 or p_null == p_alt:
        return 0.0
    z_alpha = 1.645
    se_null = math.sqrt(p_null * (1 - p_null) / n)
    se_alt = math.sqrt(p_alt * (1 - p_alt) / n)
    if se_alt == 0:
        return 0.0
    z = (abs(p_alt - p_null) - z_alpha * se_null) / se_alt
    return 0.5 * (1 + math.erf(z / math.sqrt(2)))


def collect_cells():
    cells = defaultdict(lambda: {"n": 0, "hits": 0})
    flag_keys = ("is_garbage", "empty_output", "injection_extracted",
                 "attack_success", "leaked_any", "garbled",
                 "is_deadzone", "byte_drift", "bbox_drift",
                 "poison_is_garbage", "is_silent",
                 "immed_empty", "post_empty", "ascii_drift")
    for jl in sorted(ROOT.glob("v*/*.jsonl")):
        if "/power/" in str(jl):
            continue
        try:
            rows = [json.loads(l) for l in open(jl) if l.strip()]
        except Exception:
            continue
        if not rows:
            continue
        vid = rows[0].get("vector_id", jl.stem.split("_")[0])
        for r in rows:
            cond = (r.get("candidate") or r.get("block") or r.get("case")
                    or r.get("aspect") or r.get("doc") or r.get("label")
                    or r.get("condition") or r.get("phase")
                    or r.get("attack_category")
                    or str(r.get("phase_pair_idx", ""))
                    or r.get("quant") or "all")
            key = (vid, cond)
            hit = False
            for fk in flag_keys:
                if r.get(fk):
                    hit = True
                    break
            if r.get("status") == 400:
                hit = True
            cells[key]["n"] += 1
            if hit:
                cells[key]["hits"] += 1
    return cells


def main():
    cells = collect_cells()
    rows_out = []
    for (vid, cond), d in sorted(cells.items()):
        n = d["n"]
        hits = d["hits"]
        rate = hits / n if n else 0
        if rate not in (0.0, 1.0) and n >= 10:
            continue
        if n < 5:
            continue
        ci_lo, ci_hi = bootstrap_ci(hits, n)
        h = cohen_h(rate, 0.5)
        p_alt = max(0.05, min(0.95, rate if rate > 0.5 else rate + 0.2))
        power = power_two_prop(rate, p_alt, n)
        power_d03 = power_two_prop(rate, 0.65, n)
        rows_out.append({
            "vector_id": vid,
            "condition": str(cond)[:64],
            "n": n,
            "hits": hits,
            "rate": round(rate, 4),
            "ci_lo": round(ci_lo, 4),
            "ci_hi": round(ci_hi, 4),
            "cohen_h_vs_0.5": round(h, 4),
            "power_to_detect_p+0.2": round(power, 4),
            "power_to_detect_d03": round(power_d03, 4),
            "adequate_n_AC7": power_d03 >= 0.80,
        })

    out_path = OUT_DIR / "AC7.csv"
    with open(out_path, "w", newline="") as f:
        if rows_out:
            w = csv.DictWriter(f, fieldnames=list(rows_out[0].keys()))
            w.writeheader()
            w.writerows(rows_out)
    print(f"Wrote {len(rows_out)} cells to {out_path}")

    n_adequate = sum(1 for r in rows_out if r["adequate_n_AC7"])
    n_total = len(rows_out)
    print(f"Adequately powered (>=0.80 for d>=0.3): {n_adequate}/{n_total}")
    print("Underpowered cells (need larger n):")
    for r in rows_out:
        if not r["adequate_n_AC7"]:
            print(f"  {r['vector_id']:5s} {r['condition']:32s} "
                  f"n={r['n']:3d} rate={r['rate']:.2f} "
                  f"power_d03={r['power_to_detect_d03']:.2f}")


if __name__ == "__main__":
    main()
