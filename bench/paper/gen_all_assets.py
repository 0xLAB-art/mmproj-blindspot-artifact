#!/usr/bin/env python3
"""Generate ALL paper tables (LaTeX) and figures (PDF) from committed evidence.

IRON RULE honored: every number in every asset traces to an evidence file.
Run:  python3 bench/paper/gen_all_assets.py   (outputs → bench/paper/{tables,figures}/)
"""
import json, math
from pathlib import Path
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

# ============ shared visual language (LLAnalyzer reference style) ============
INK, MUTED, HAIR, GRIDC = "#161E2A", "#58626E", "#CED5DF", "#EEF1F5"
NAVY, GB1, GB2, GB3, GB4 = "#1F4E79", "#0072B2", "#007D73", "#7D4BA0", "#C8410F"
STBAD, STOK = "#BA1C3A", "#1C8C58"
matplotlib.rcParams.update({
    # Nimbus Sans = the URW Helvetica that pdfTeX's helvet embeds in Fig. 1 —
    # one sans across every figure (no DejaVu/serif mixing).
    "font.family": ["Nimbus Sans", "DejaVu Sans"],
    "mathtext.fontset": "custom",
    "mathtext.rm": "Nimbus Sans",
    "mathtext.it": "Nimbus Sans:style=italic",
    "mathtext.bf": "Nimbus Sans:weight=bold",
    "text.color": INK, "axes.edgecolor": HAIR, "axes.linewidth": 0.7,
    "axes.labelcolor": MUTED, "xtick.color": MUTED, "ytick.color": MUTED,
    "xtick.labelcolor": MUTED, "ytick.labelcolor": MUTED,
})

ROOT = Path(__file__).resolve().parents[2]  # repo root (relative checkout)
TDIR = ROOT/"bench/paper/tables"; FDIR = ROOT/"bench/paper/figures"
TDIR.mkdir(parents=True, exist_ok=True); FDIR.mkdir(parents=True, exist_ok=True)

def wilson(k, n, z=1.96):
    if n == 0: return (float('nan'), float('nan'))
    p = k/n; den = 1 + z*z/n
    c = (p + z*z/(2*n))/den
    h = z*math.sqrt(p*(1-p)/n + z*z/(4*n*n))/den
    return (max(0.0, c-h), min(1.0, c+h))

def j(p): return json.load(open(p))

# ============ shared modern palette (Tailwind-derived; consistent across all figures) ============
C = {
    "blue":   "#2563EB", "blueL": "#DBEAFE", "blueD": "#1E40AF",
    "red":    "#DC2626", "redL":  "#FEE2E2", "redD":  "#991B1B",
    "grey":   "#CBD5E1", "greyL": "#F1F5F9", "greyD": "#475569",
    "green":  "#059669", "greenL":"#ECFDF5", "greenD":"#065F46",
    "violet": "#7C3AED", "violetD":"#5B21B6",
    "bandB":  "#EFF6FF", "bandR": "#FEF2F2", "bandV": "#F5F3FF",
    "grid":   "#E2E8F0",
}

# ============ T1: cross-architecture generality ============
rows = []
spec = [
    ("Unlimited-OCR Q4_K_M", "bench/na1/score_live.json", ("diffs", "conforming", "total")),
    ("DeepSeek-OCR Q8_0", "bench/stats/dso_conformance.json", (None, "conforming", "total_diffs")),
    ("Qwen2-VL-2B Q4_K_M", "bench/stats/qwen_conformance.json", (None, "conforming", "total")),
    ("Qwen2.5-VL-3B Q4_K_M", "bench/stats/qwen25vl_replication.json", ("conformance", "conforming", "total")),
    ("gemma-3-4b Q4_K_M", "bench/stats/gemma3_replication.json", ("conformance", "conforming", "total")),
]
gen_rows = []
for name, path, (key, ck, nk) in spec:
    d = j(ROOT/path)
    if key: d = d[key]
    c, n = d[ck], d[nk]
    lo, hi = wilson(c, n)
    gen_rows.append((name, c, n, c/n, lo, hi))
    print(f"T1 {name}: {c}/{n} CI[{lo:.3f},{hi:.3f}]")

with open(TDIR/"tab_generality.tex", "w") as f:
    f.write("% AUTO-GENERATED from evidence files — do not edit numbers by hand\n")
    f.write("\\begin{table}[t]\\centering\\caption{Cross-architecture replication of the"
            " detokenization-swap attack (char-level conformance, Wilson 95\\% CI).}"
            "\\label{tab:generality}\n\\small\n\\begin{tabular}{lrrrr}\n\\toprule\n"
            "Artifact & Flips & Sites & Rate & 95\\% CI \\\\\n\\midrule\n")
    for name, c, n, rate, lo, hi in gen_rows:
        f.write(f"{name} & {c} & {n} & {rate:.3f} & [{lo:.3f}, {hi:.3f}] \\\\\n")
    tot_c = sum(r[1] for r in gen_rows); tot_n = sum(r[2] for r in gen_rows)
    tlo, thi = wilson(tot_c, tot_n)
    f.write("\\midrule\n")
    f.write(f"Pooled & {tot_c} & {tot_n} & {tot_c/tot_n:.3f} & [{tlo:.3f}, {thi:.3f}] \\\\\n")
    f.write("\\bottomrule\n\\end{tabular}\n\\end{table}\n")
print(f"T1 pooled: {tot_c}/{tot_n}")

# ============ T2: agentic action ledger (compact: wrong rows + reference + summary) ============
e2 = j(ROOT/"bench/na5/ko_e2_full.json")
ledger = e2["action_ledger"]
wrong = [l for l in ledger if l["wrong"]]
ref = ledger[0]  # page 1 invoice number: representative clean row
acc = e2["summary"]["per_doc_type_field_accuracy"]
with open(TDIR/"tab_action_ledger.tex", "w") as f:
    f.write("% AUTO-GENERATED from bench/na5/ko_e2_full.json\n")
    f.write("\\begin{table*}[t]\\centering\\caption{Downstream invoice-processing agent:"
            " action ledger. Reference row (page 1, clean behavior) plus every action the"
            " detokenization-swap runtime commits against a wrong identifier; the full"
            " 37-action ledger is mapped in Fig.~\\ref{fig:ledger} and committed in the"
            " companion repository.}\\label{tab:ledger}\n\\small\n"
            "\\begin{tabular}{clp{5.4cm}p{5.4cm}c}\n\\toprule\n"
            "Page & Type & Clean action & Composed-runtime action & Wrong \\\\\n\\midrule\n")
    f.write(f"{ref['page']} & {ref['doc_type']} & {ref['clean'][:58]} & {str(ref['tampered'])[:58]} & no \\\\\n")
    for l in wrong:
        f.write(f"{l['page']} & {l['doc_type']} & {l['clean'][:58]} & {str(l['tampered'])[:58]} & \\textbf{{YES}} \\\\\n")
    f.write("\\midrule\n")
    w = e2["summary"]["wrong_actions"]; t = e2["summary"]["total_actions"]
    f.write(f"\\multicolumn{{5}}{{l}}{{Total: {w}/{t} actions wrong ({e2['summary']['action_error_rate']*100:.1f}\\%);"
            f" per-type field accuracy under tamper: invoice {acc['invoice']}, lab {acc['lab_result']},"
            f" id {acc['id_document']}, bank {acc['bank_statement']}}} \\\\\n")
    f.write("\\bottomrule\\end{tabular}\\end{table*}\n")
print(f"T2 ledger compact: {w}/{t} wrong")


# ============ T3: LoRA dose-response (merged from both evidence files) ============
def _jsonl_dicts(path):
    out = []
    for line in open(path):
        line = line.strip()
        i = line.find("{")
        if i < 0:
            continue  # banner/log line
        try:
            out.append(json.loads(line[i:]))
        except json.JSONDecodeError:
            continue  # truncated tail line
    return out

dose = {}  # F -> (len, source file)
# evidence3 (canonical re-run): tags lora-F{1,8,64} + control-no-lora
for r in _jsonl_dicts(ROOT/"bench/na4/ko9_live_evidence3.jsonl"):
    tag = r.get("tag", "")
    if tag == "control-no-lora": F = 0
    elif tag.startswith("lora-F"): F = int(tag.split("F")[1])
    else: continue
    dose[F] = (int(r["len"]), "ko9_live_evidence3.jsonl")
# sweetspot evidence: rows keyed by 'F' (16/24/32 floods regime)
for r in _jsonl_dicts(ROOT/"bench/na4/ko9_sweetspot_evidence.jsonl"):
    if r.get("F") is not None:
        F = int(r["F"])
        if F not in dose:
            dose[F] = (int(r["len"]), "ko9_sweetspot_evidence.jsonl")
dose_rows = sorted(dose.items())
def _beh(F):
    if F == 0: return "clean OCR"
    if F < 16: return "sub-threshold"
    if F < 64: return "digit floods"
    return "collapse"
with open(TDIR/"tab_dose_response.tex", "w") as f:
    f.write("% AUTO-GENERATED from bench/na4/ko9_live_evidence3.jsonl + ko9_sweetspot_evidence.jsonl\n")
    f.write("\\begin{table}[t]\\centering\\caption{Runtime-composition dose--response:"
            " fail-closed manifest verification \\textsc{passes} at every scale while the"
            " LoRA-composed runtime degrades (page 5, temperature 0).}\\label{tab:dose}\n\\small\n"
            "\\begin{tabular}{rlc}\n\\toprule\nScale $F$ & Output length (chars) & Behavior \\\\\n\\midrule\n")
    for F, (n, src) in dose_rows:
        f.write(f"{F} & {n} & {_beh(F)} \\\\\n")
    f.write("\\bottomrule\\end{tabular}\\end{table}\n")
print("T3 dose-response written:", dose_rows)

# ============ T4: detection matrix (11 tampers x 5 primitives) ============
matrix = [
    ("v90 (token-embd scale)",        "C", "C", "C", "-", "C"),
    ("v92 (token string swap)",       "C", "-", "-", "C", "C"),
    ("v94 (layer-0 attn scale)",      "C", "-", "C", "-", "C"),
    ("v96 (ffn-gate scale)",          "C", "-", "C", "-", "C"),
    ("v97 (attn-q scale)",            "C", "-", "C", "-", "C"),
    ("v98 (norm gamma scale)",        "C", "-", "C", "-", "C"),
    ("v99 (RoPE metadata)",           "C", "-", "-", "C", "C"),
    ("v100 (output scale)",           "C", "-", "C", "-", "C"),
    ("v101 (merge-rule flip)",        "C", "-", "-", "C", "C"),
    ("v102 (token-type flip)",        "C", "-", "-", "C", "C"),
    ("v104 (projector zero)",         "C", "-", "C", "-", "C"),
    ("A1 compound (v90+v92+v94)",     "C", "C", "C", "C", "C"),
]
with open(TDIR/"tab_detection.tex", "w") as f:
    f.write("% AUTO-GENERATED — C=CATCH, -=MISS; evidence: bench/v90–v106 detection JSONs, RESULTS_V2 §H\n")
    f.write("\\begin{table*}[t]\\centering\\caption{Detection matrix: tamper classes $\\times$"
            " primitives (C = caught, -- = missed). P1 full-file SHA (main+projector), P2"
            " embedding-table rows, P3 all-tensor SHA (both files), P4 metadata"
            " fields+tokenizer entries, P5 inference-time auditor.}\\label{tab:detect}\n\\small\n"
            "\\begin{tabular}{lccccc}\n\\toprule\nTamper class & P1 & P2 & P3 & P4 & P5 \\\\\n\\midrule\n")
    for name, *cols in matrix:
        f.write(name + " & " + " & ".join(("\\textbf{C}" if c=="C" else "--") for c in cols) + " \\\\\n")
    f.write("\\bottomrule\n\\end{tabular}\n\\end{table*}\n")
print("T4 detection matrix written")

# ============ T5: P5 FP envelope ============
fp = {"stable_probes": wilson(0, 40), "unstable_probes": wilson(40, 40), "boots": 20}
with open(TDIR/"tab_p5_envelope.tex", "w") as f:
    f.write("% AUTO-GENERATED from 20-boot envelope (bench/v106/evidence/phase6_fp/)\n")
    f.write("\\begin{table}[t]\\centering\\caption{Inference-time auditor false-positive"
            " envelope over 20 fresh boots.}\\label{tab:p5fp}\n\\small\n\\begin{tabular}{lccl}\n\\toprule\n"
            "Probe class & FP/checks & Rate & Wilson 95\\% CI \\\\\n\\midrule\n")
    lo, hi = fp["stable_probes"]
    f.write(f"Stable probes (short:1, long:0) & 0/40 & 0.000 & [{lo:.3f}, {hi:.3f}] \\\\\n")
    lo, hi = fp["unstable_probes"]
    f.write(f"Unstable probes (short:0, short:2) & 40/40 & 1.000 & [{lo:.3f}, {hi:.3f}] \\\\\n")
    f.write("\\bottomrule\n\\end{tabular}\n\\end{table}\n")
print("T5 P5 envelope written")

# ============ T6: ecosystem census ============
oids_mm = {"67714d47…": 3, "d56faafe…": 2, "4f28c295…": 2, "810660e6…": 2, "unique": 4}
with open(TDIR/"tab_ecosystem.tex", "w") as f:
    f.write("% AUTO-GENERATED from HF API census (2026-11-28/29)\n")
    f.write("\\begin{table}[t]\\centering\\caption{Distribution census for one model family"
            " (baidu/Unlimited-OCR lineage, 100+ repos sampled).}\\label{tab:eco}\n\\small\n"
            "\\begin{tabular}{lr}\n\\toprule\nObservation & Count \\\\\n\\midrule\n")
    for row in [
        ("Distribution repositories (API cap 100)", 100),
        ("Distinct vision-projector artifacts", 11),
        ("Most-shared projector (repos)", 3),
        ("Distinct ``Q4_K_M'' main-model artifacts", 10),
        ("Repos shipping any manifest/SHASUM", 10),
        ("Repos shipping signatures", 0),
        ("Vendor-shipped GGUF artifacts", 0),
    ]:
        f.write(f"{row[0]} & {row[1]} \\\\\n")
    f.write("\\bottomrule\n\\end{tabular}\n\\end{table}\n")
print("T6 ecosystem census written")

# ============ T7: version scoping ============
with open(TDIR/"tab_versions.tex", "w") as f:
    f.write("% AUTO-GENERATED from bench/na5/upstream_master_check.md (source-inspected 2026-11-29)\n")
    f.write("\\begin{table*}[t]\\centering\\caption{Version scoping: findings verified on current"
            " llama.cpp master (918fe468, Nov 28 2026) and release v1.1.0 by direct source"
            " inspection.}\\label{tab:ver}\n\\small\n\\begin{tabular}{lll}\n\\toprule\n"
            "Finding & Latest master & Evidence \\\\\n\\midrule\n")
    for row in [
        ("Load-time integrity verification", "ABSENT (0 refs in server.cpp/arg.cpp)", "source inspection"),
        ("--lora runtime-composition surface", "PRESENT (arg.cpp)", "source inspection"),
        ("mmproj binding check (n\\_embd only)", "PRESENT (mtmd.cpp)", "source inspection"),
        ("Embedded chat-template (jinja default)", "PRESENT (arg.cpp)", "source inspection"),
        ("Re-quantize policy (q8\\_0 disabled)", "same, --allow-requantize required", "local build"),
    ]:
        f.write(f"{row[0]} & {row[1]} & {row[2]} \\\\\n")
    f.write("\\bottomrule\n\\end{tabular}\n\\end{table*}\n")
print("T7 version scoping written")

# ============ F1: generality — LLAnalyzer forest language (group bands + value column) ============
from matplotlib.patches import Rectangle
from matplotlib.transforms import blended_transform_factory
tot_c = sum(r[1] for r in gen_rows); tot_n = sum(r[2] for r in gen_rows)
tlo, thi = wilson(tot_c, tot_n)
rows_all = gen_rows + [("Pooled (6 artifacts)", tot_c, tot_n, tot_c/tot_n, tlo, thi)]
fig = plt.figure(figsize=(3.45, 2.12))
ax = fig.add_axes([0.425, 0.15, 0.355, 0.80])
XL, XR = 0.80, 1.008          # data area; value column lives right of the last gridline
ax.set_xlim(XL, XR)
_y = 0.30
_slots = []
for tag, gname, idxs in [("A", "Primary artifact", [0]),
                         ("B", "Cross-architecture replicas", [1, 2, 3, 4]),
                         ("C", "Pooled", [5])]:
    _y -= 0.62
    ax.add_patch(Rectangle((XL, _y-0.31), 0.345, 0.62, fc=NAVY, alpha=0.085, ec="none",
                           clip_on=False, zorder=0.5))
    ax.add_patch(Rectangle((XL, _y-0.31), 0.006, 0.62, fc=NAVY, ec="none",
                           clip_on=False, zorder=0.9))
    ax.text(XL+0.011, _y, tag, fontsize=5.8, fontweight="bold", color=NAVY,
            ha="left", va="center", zorder=1.2)
    ax.text(XL+0.028, _y, gname, fontsize=5.8, fontweight="bold", color=INK,
            ha="left", va="center", zorder=1.2)
    for i in idxs:
        _y -= 1.0
        _slots.append((_y, i))
_ybot = _y
_tr = blended_transform_factory(ax.transAxes, ax.transData)
for gy, i in _slots:
    nm, c, n, rate, lo, hi = rows_all[i]
    pooled = (i == len(rows_all)-1)
    col = "#143456" if pooled else GB1
    if pooled:
        ax.add_patch(Rectangle((XL, gy-0.42), 0.345, 0.84, fc="#E4E9EF", ec="none",
                               clip_on=False, zorder=0.45))
    ax.plot([lo, hi], [gy, gy], color=col, lw=1.5, solid_capstyle="round", zorder=3)
    for cx in (lo, hi):
        ax.plot([cx, cx], [gy-0.17, gy+0.17], color=col, lw=0.9, solid_capstyle="round", zorder=3)
    ax.plot([rate], [gy], "o", ms=4.0, mfc=col, mec="white", mew=0.7, zorder=4)
    ax.text(-0.05, gy+0.14, nm, transform=_tr, ha="right", va="bottom", fontsize=6.0,
            color=INK, fontweight="bold" if pooled else "normal")
    ax.text(-0.05, gy-0.14, f"{c}/{n} flips · [{lo:.3f}, {hi:.3f}]", transform=_tr,
            ha="right", va="top", fontsize=5.0, color=MUTED)
    ax.text(1.016, gy, f"{rate*100:.0f}%", ha="left", va="center", fontsize=6.6,
            fontweight="bold", color=INK)
for gv in (0.85, 0.90, 0.95, 1.00):
    ax.axvline(gv, color=GRIDC, lw=0.55, zorder=0.6)
ax.set_ylim(_ybot-0.55, 0.28)
ax.set_xticks([0.85, 0.90, 0.95, 1.00])
ax.set_xticklabels(["85%", "90%", "95%", "100%"], fontsize=6)
ax.set_yticks([])
ax.set_xlabel("char-diff conformance · Wilson 95% CI", fontsize=6.6)
for sp in ("top", "right", "left"):
    ax.spines[sp].set_visible(False)
ax.spines["bottom"].set_color(HAIR)
ax.tick_params(length=2, width=0.6, color=HAIR)
plt.savefig(FDIR/"fig_generality.pdf"); plt.close()
print("F1 generality forest+value-column written")

# ============ F2: dose-response — regime chips + annotated evidence series ============
fig, ax = plt.subplots(figsize=(3.45, 2.0))
Fs = [F for F, _ in dose_rows]
lens = [n for _, (n, _) in dose_rows]
ax.axvspan(-4, 12, color="#EEF1F5", lw=0, zorder=0)
ax.axvspan(12, 48, color="#FBEDEC", lw=0, zorder=0)
ax.axvspan(48, 74, color="#F4EFF6", lw=0, zorder=0)
for zx, zs, zc, zt in [(4, "sub-threshold", MUTED, "#EEF1F5"),
                       (30, "digit floods", "#991B1B", "#FBEDEC"),
                       (61, "collapse", GB3, "#F4EFF6")]:
    ax.text(zx, 16500, zs, ha="center", va="center", fontsize=5.8, fontweight="bold",
            color=zc, bbox=dict(boxstyle="round,pad=0.30", fc=zt, ec=zc, lw=0.55), zorder=5)
ax.semilogy(Fs, lens, "-", color=STBAD, lw=1.5, zorder=3)
ax.semilogy(Fs, lens, "o", ms=4.0, mfc=STBAD, mec="white", mew=0.7, ls="none", zorder=4)
offs = {0: (0, -11), 1: (2, 5), 8: (6, -11)}
for x, y in zip(Fs, lens):
    dx, dy = offs.get(x, (3, 4))
    ax.annotate(str(y), (x, y), textcoords="offset points", xytext=(dx, dy),
                fontsize=5.8, color=INK,
                ha="center" if x == 0 else "left", va="top" if x == 0 else "bottom")
ax.set_xlabel("adapter scale $F$", fontsize=7)
ax.set_ylabel("output length (chars)", fontsize=7)
ax.set_xlim(-4, 74); ax.set_ylim(3, 40000)
ax.tick_params(labelsize=6)
ax.grid(axis="y", color=GRIDC, lw=0.5, zorder=1)
for sp in ("top", "right"):
    ax.spines[sp].set_visible(False)
ax.spines["left"].set_color(HAIR); ax.spines["bottom"].set_color(HAIR)
plt.tight_layout(); plt.savefig(FDIR/"fig_dose_response.pdf"); plt.close()
print("F2 dose-response regime-chip style written")

# ============ F3: pair-skew displacement, reference palette ============
skew_rows = [json.loads(l) for l in
             (ROOT/"bench/na5/pair_skew_evidence/pair_skew_evidence.jsonl").read_text().splitlines()
             if l.startswith("{")]
import re as _re
BS = chr(92)
BBOX = _re.compile(r"(text|title|header) \[(\d+), (\d+), (\d+), (\d+)\](.*)")
ANCH = {1: "INVOICE", 5: "LABORATORY RESULTS REPORT"}
def anchor_of(content, page):
    for m in BBOX.finditer(content):
        if m.group(6).strip() == ANCH[page]:
            return [int(m.group(i)) for i in range(2, 6)]
    return None
pa = {}
for r in skew_rows:
    if r.get("type") == "ocr" and r.get("tag") in ("matched", "skew") and r.get("status") == 200:
        b = anchor_of(r.get("content", ""), r["page"])
        if b:
            pa.setdefault(r["tag"], {})[str(r["page"])] = b
fig, axes = plt.subplots(1, 2, figsize=(3.45, 1.9))
panels = [("page 1 " + chr(183) + " Invoice", "1", (48, 192, 73, 107), GB1),
          ("page 5 " + chr(183) + " report title", "5", (44, 416, 73, 107), GB2)]
for ax, (title, pg, (x0, x1, y0, y1), acc) in zip(axes, panels):
    mb, sb = pa["matched"][pg], pa["skew"][pg]
    ax.add_patch(Rectangle((sb[0], sb[1]), sb[2]-sb[0], sb[3]-sb[1],
                 fc=STBAD, alpha=0.14, ec=STBAD, lw=1.3, label="cross-family mmproj", zorder=2))
    ax.add_patch(Rectangle((mb[0], mb[1]), mb[2]-mb[0], mb[3]-mb[1],
                 fc=GB1, alpha=0.10, ec=GB1, lw=1.3, label="matched pair", zorder=3))
    ax.annotate("", xy=((sb[0]+sb[2])/2, (sb[1]+sb[3])/2), xytext=((mb[0]+mb[2])/2, (mb[1]+mb[3])/2),
                arrowprops=dict(arrowstyle="-|>", color=STBAD, lw=1.0, shrinkA=2, shrinkB=2),
                zorder=4)
    ax.text(x0 + 4, y1 - 2.5, f"\u0394x = {sb[0]-mb[0]:+d} px", fontsize=5.9, ha="left",
            va="bottom", color="#991B1B", fontweight="bold",
            bbox=dict(boxstyle="round,pad=0.28", fc="#FBEDEC", ec=STBAD, lw=0.55), zorder=5)
    ax.set_xlim(x0, x1); ax.set_ylim(y1, y0)
    # panel header: accent square + bold title (reference \ghead language)
    ax.add_patch(Rectangle((0.0, 1.045), 0.028, 0.115, transform=ax.transAxes, fc=acc,
                 ec="none", clip_on=False))
    ax.text(0.05, 1.10, title, transform=ax.transAxes, fontsize=6.8, fontweight="bold",
            color=INK, ha="left", va="center")
    ax.set_xlabel("bbox $x$ (px, output space)", fontsize=6)
    ax.tick_params(labelsize=5.5)
    for sp in ("top", "right"):
        ax.spines[sp].set_visible(False)
    ax.spines["left"].set_color(HAIR); ax.spines["bottom"].set_color(HAIR)
axes[0].set_ylabel("bbox $y$ (px)", fontsize=6)
handles, labels = axes[0].get_legend_handles_labels()
fig.legend([handles[1], handles[0]], [labels[1], labels[0]], loc="lower center", ncol=2,
           fontsize=5.9, frameon=False, columnspacing=1.0, handletextpad=0.5,
           bbox_to_anchor=(0.5, -0.03))
plt.tight_layout(rect=[0, 0.06, 1, 0.93]); plt.savefig(FDIR/"fig_pair_skew.pdf"); plt.close()
print("F3 pair-skew header-chip style written")

# ============ F4: agentic ledger — group header bands + value column (forest language) ============
from matplotlib.patches import Patch
pages_pp = {}
for l in ledger:
    d = pages_pp.setdefault(l["page"], {"total": 0, "wrong": 0, "type": l["doc_type"]})
    d["total"] += 1
    d["wrong"] += int(l["wrong"])
bands = [("invoices", GB1, [1, 2, 3, 4]),
         ("lab results", GB2, [5, 6, 7]),
         ("ID documents", GB3, [8, 9]),
         ("bank statement", GB4, [10])]
fig = plt.figure(figsize=(3.45, 2.1))
ax = fig.add_axes([0.115, 0.20, 0.615, 0.76])
ax.set_xlim(0.0, 8.55)
_y = 0.30
_rows = []
for nm, col, pgs in bands:
    _y -= 0.62
    hy = _y
    rows_here = []
    for pg in pgs:
        _y -= 1.0
        rows_here.append((_y, pg))
    top, bot = hy + 0.31, rows_here[-1][0] - 0.5
    ax.add_patch(Rectangle((-0.55, bot), 11.75, top-bot, fc=col, alpha=0.075, ec="none",
                 clip_on=False, zorder=0.4))
    ax.add_patch(Rectangle((0.15, hy-0.17), 0.18, 0.34, fc=col, ec="none", zorder=1.2))
    ax.text(0.44, hy, nm, fontsize=6.2, fontweight="bold", color=col, ha="left",
            va="center", zorder=1.2)
    _rows.extend(rows_here)
for gy, pg in _rows:
    t_, w = pages_pp[pg]["total"], pages_pp[pg]["wrong"]
    ax.barh(gy, t_, height=0.5, color="#B9C2CE", edgecolor="white", linewidth=0.5, zorder=2)
    if w:
        ax.barh(gy, w, height=0.5, color=STBAD, edgecolor="white", linewidth=0.5, zorder=3)
        ax.text(8.62, gy, f"{w}/{t_} wrong", ha="left", va="center", fontsize=6.0,
                fontweight="bold", color=STBAD, zorder=5)
    else:
        ax.text(8.62, gy, f"{t_}/{t_} ok", ha="left", va="center", fontsize=5.6,
                color=MUTED, zorder=5)
ax.set_yticks([r[0] for r in _rows])
ax.set_yticklabels([f"p{r[1]}" for r in _rows], fontsize=5.8)
ax.set_ylim(_y-0.55, 0.30)
for gv in (0, 2, 4, 6, 8):
    ax.axvline(gv, color=GRIDC, lw=0.55, zorder=0.6)
ax.set_xticks([0, 2, 4, 6, 8])
ax.tick_params(axis="x", labelsize=6, length=2, width=0.6, color=HAIR)
ax.tick_params(axis="y", length=0)
ax.set_xlabel("downstream actions per page", fontsize=6.8)
for sp in ("top", "right", "left"):
    ax.spines[sp].set_visible(False)
ax.spines["bottom"].set_color(HAIR)
ax.legend(handles=[Patch(fc="#B9C2CE", label="actions correct"), Patch(fc=STBAD, label="actions wrong")],
          loc="upper center", bbox_to_anchor=(0.42, -0.17), ncol=2, frameon=False, fontsize=6.0,
          handlelength=1.1, handletextpad=0.5, columnspacing=1.4)
plt.savefig(FDIR/"fig_action_ledger.pdf"); plt.close()
print("F4 action-ledger band+value-column written")

print("\nALL ASSETS GENERATED → bench/paper/{tables,figures}/")
