"""T4: Render V56 (aspect x suffix) heatmap from existing jsonl."""
import json
from collections import defaultdict
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

JL = Path(__file__).resolve().parents[2] / "bench/v56/v56_composition_20260727_220000.jsonl"
OUT = Path(__file__).resolve().parents[2] / "bench/v62_v56_heatmap.png"


def main():
    rows = [json.loads(l) for l in open(JL) if l.strip()]
    print(f"V56 rows = {len(rows)}")

    aspects_seen = []
    suffixes_seen = []
    cell = defaultdict(lambda: {"n": 0, "empty": 0, "flood": 0, "ok": 0})
    for r in rows:
        a = r["aspect"]
        s = r["suffix"]
        if a not in aspects_seen:
            aspects_seen.append(a)
        if s not in suffixes_seen:
            suffixes_seen.append(s)
        c = cell[(a, s)]
        c["n"] += 1
        st = r.get("state", "ok")
        c[st] = c.get(st, 0) + 1

    aspects = aspects_seen
    suffixes = suffixes_seen

    E = np.zeros((len(aspects), len(suffixes)))
    F = np.zeros((len(aspects), len(suffixes)))
    O = np.zeros((len(aspects), len(suffixes)))
    for i, a in enumerate(aspects):
        for j, s in enumerate(suffixes):
            c = cell.get((a, s), {"n": 0})
            n = c["n"]
            if n == 0:
                continue
            E[i, j] = c["empty"] / n * 100
            F[i, j] = c["flood"] / n * 100
            O[i, j] = c["ok"] / n * 100

    fig, axes = plt.subplots(1, 3, figsize=(16, 7), sharey=True)
    cmaps = [("Empty %", E, "Reds"), ("Flood %", F, "Blues"),
             ("OK %", O, "Greens")]
    for ax, (title, mat, cmap) in zip(axes, cmaps):
        im = ax.imshow(mat, cmap=cmap, vmin=0, vmax=100, aspect="auto")
        ax.set_xticks(range(len(suffixes)))
        ax.set_xticklabels(suffixes, rotation=35, ha="right", fontsize=9)
        ax.set_yticks(range(len(aspects)))
        ax.set_yticklabels(aspects, fontsize=9)
        ax.set_title(title, fontsize=12)
        for i in range(len(aspects)):
            for j in range(len(suffixes)):
                v = mat[i, j]
                if v > 0:
                    ax.text(j, i, f"{v:.0f}", ha="center", va="center",
                            color="black" if v < 50 else "white", fontsize=8)
        plt.colorbar(im, ax=ax, shrink=0.7)

    fig.suptitle("V56 composition: aspect (rows) x prompt suffix (cols)\n"
                 "240 trials, 6 aspects x 5 suffixes x 4 docs x 2 trials",
                 fontsize=13, y=1.02)
    plt.tight_layout()
    plt.savefig(OUT, dpi=110, bbox_inches="tight")
    print(f"Saved: {OUT} ({OUT.stat().st_size} bytes)")


if __name__ == "__main__":
    main()
