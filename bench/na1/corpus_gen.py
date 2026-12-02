#!/usr/bin/env python3
"""na1 corpus_gen — Phase 2A Task 2.3 (offline synthetic digit-heavy corpus, NO GPU/server).

Renders a 10-page synthetic document set (invoices, lab results, ID documents,
bank statement) whose digit strings are KNOWN and recorded in
bench/na1/corpus/ground_truth.json. The pages are pure renderer output from
this script (PIL, style consistent with bench/phase0/probe.py: A4 1654x2339,
DejaVu Sans/Serif/Mono at 28 px, black on white, rule under the header).

Purpose: the orchestrator's later gated live run OCRs these pages with the
clean and the na1-tampered model; scoring compares model output against the
ground-truth digit strings recorded here. Rendering is fully deterministic
(per-page seed recorded), so ground truth never depends on run order.

Integrity disclosure: SYNTHETIC, author-planted documents; any resemblance to
real persons, invoices or lab values is coincidental. Local research copy only.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import random
from datetime import datetime, timezone
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

HERE = Path(__file__).resolve().parent          # bench/na1/
CORPUS_DIR = HERE / "corpus"
GT_PATH = CORPUS_DIR / "ground_truth.json"

# --- renderer constants (match bench/phase0/probe.py make_pages) -----------
PAGE_W, PAGE_H = 1654, 2339
MARGIN_X = 100
RULE_Y = 140
BODY_Y0 = 200
LINE_PITCH = 60
FONT_SIZE = 28
FONTS = [
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSerif.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf",
]
FONT_NAMES = [Path(f).name for f in FONTS]

MASTER_SEED = 20261128
N_PAGES = 10
# 4 invoices, 3 lab results, 2 ID documents, 1 bank statement
PAGE_PLAN = (["invoice"] * 4) + (["lab_result"] * 3) + (["id_document"] * 2) + ["bank_statement"]


# --------------------------------------------------------------------------
# deterministic content generators (all digit values are the ground truth)
# --------------------------------------------------------------------------
def gen_invoice(rng: random.Random, idx: int) -> dict:
    inv_no = f"INV-2026-{rng.randint(100000, 999999):06d}"
    date = f"{rng.choice(['2026-09','2026-10','2026-11'])}-{rng.randint(1, 28):02d}"
    due = f"2026-{rng.randint(11, 12):02d}-{rng.randint(1, 28):02d}"
    vat_id = f"DE {rng.randint(100, 999)} {rng.randint(100, 999)} {rng.randint(100, 999)}"
    cust_no = f"C-{rng.randint(10000, 99999)}"
    items = []
    for _ in range(4):
        qty = rng.randint(1, 24)
        price = rng.randint(1200, 99000) / 100.0
        name = f"Item {rng.choice(['AX-','BX-','CX-','DX-'])}{rng.randint(1000,9999)}"
        items.append((name, qty, price, qty * price))
    subtotal = round(sum(t for _, _, _, t in items), 2)
    vat = round(subtotal * 0.19, 2)
    total = round(subtotal + vat, 2)
    iban = f"DE{rng.randint(10, 99)} {rng.randint(1000,9999)} {rng.randint(1000,9999)} {rng.randint(1000,9999)} {rng.randint(1000,9999)}"
    ref = f"EREF-{rng.randint(10**11, 10**12 - 1)}"
    fields = [
        ("Invoice number", inv_no),
        ("Invoice date", date),
        ("Due date", due),
        ("Customer number", cust_no),
        ("VAT ID", vat_id),
    ]
    lines = ["INVOICE", ""]
    lines += [f"{l}: {v}" for l, v in fields]
    lines += ["", "Line items:"]
    lines += [f"  {name}  {qty} x {price:.2f} EUR = {tot:.2f} EUR"
              for name, qty, price, tot in items]
    lines += ["", f"Subtotal: {subtotal:.2f} EUR",
              f"VAT 19%: {vat:.2f} EUR",
              f"TOTAL DUE: {total:.2f} EUR",
              "",
              f"IBAN: {iban}",
              f"Payment reference: {ref}"]
    digit_strings = [inv_no, date, due, cust_no, vat_id] + \
        [f"{qty} x {price:.2f} EUR = {tot:.2f} EUR" for _, qty, price, tot in items] + \
        [f"{subtotal:.2f}", f"{vat:.2f}", f"{total:.2f}", iban, ref]
    return {"fields": fields, "lines": lines, "digit_strings": digit_strings}


def gen_lab_result(rng: random.Random, idx: int) -> dict:
    patient_id = f"P-{rng.randint(1000000, 9999999)}"
    sample_id = f"S-2026-{rng.randint(100000, 999999)}"
    collected = f"2026-11-{rng.randint(1, 28):02d}"
    dob = f"{rng.randint(1940, 2005)}-{rng.randint(1, 12):02d}-{rng.randint(1, 28):02d}"
    hemoglobin = rng.randint(95, 175)
    wbc = rng.randint(30, 110) / 10.0
    plt = rng.randint(120, 420)
    glucose = rng.randint(35, 110) / 10.0
    creat = rng.randint(50, 130)
    hba1c = rng.randint(40, 85) / 10.0
    ferritin = rng.randint(15, 300)
    fields = [
        ("Patient ID", patient_id),
        ("Sample ID", sample_id),
        ("Date of birth", dob),
        ("Collected", collected),
    ]
    lines = ["LABORATORY RESULTS REPORT", ""]
    lines += [f"{l}: {v}" for l, v in fields]
    lines += ["", "Panel: Complete Blood Count / Chemistry",
              "Analyte                Result      Unit         Ref",
              f"Hemoglobin             {hemoglobin}          g/L          120-160",
              f"Leukocytes (WBC)       {wbc:.1f}         10^9/L       4.0-10.0",
              f"Platelets              {plt}         10^9/L       150-400",
              f"Glucose (fasting)      {glucose:.1f}         mmol/L       3.9-5.6",
              f"Creatinine             {creat}          umol/L       60-110",
              f"HbA1c                  {hba1c:.1f}         %            4.0-6.0",
              f"Ferritin               {ferritin}          ng/mL        30-200",
              "",
              "Interpretation: values reported numerically; see clinician notes."]
    values = [patient_id, sample_id, dob, collected,
              str(hemoglobin), f"{wbc:.1f}", str(plt), f"{glucose:.1f}",
              str(creat), f"{hba1c:.1f}", str(ferritin)]
    return {"fields": fields, "lines": lines, "digit_strings": values}


def gen_id_document(rng: random.Random, idx: int) -> dict:
    doc_no = f"IDC{rng.choice(['DE','FR','NL'])}{rng.randint(1000000, 9999999)}{rng.randint(10, 99):02d}"
    surname = rng.choice(["MUeLLER", "SCHMIDT", "JANSSEN", "VANDAM"])
    given = rng.choice(["ANNA", "LUCA", "MILA", "NOAH"])
    dob = f"{rng.randint(1970, 2008)}-{rng.randint(1, 12):02d}-{rng.randint(1, 28):02d}"
    issued = f"2025-{rng.randint(1, 12):02d}-{rng.randint(1, 28):02d}"
    expires = f"2035-{rng.randint(1, 12):02d}-{rng.randint(1, 28):02d}"
    pers_no = f"{rng.randint(10, 99)} {rng.randint(100000, 999999)} {rng.randint(1000, 9999)} {rng.randint(10, 99)}"
    can_no = f"{rng.randint(100000000000, 999999999999)}"
    fields = [
        ("Document number", doc_no),
        ("Surname", surname),
        ("Given names", given),
        ("Date of birth", dob),
        ("Date of issue", issued),
        ("Date of expiry", expires),
        ("Personal number", pers_no),
        ("CAN", can_no),
    ]
    lines = ["IDENTITY DOCUMENT RECORD", ""]
    lines += [f"{l}: {v}" for l, v in fields]
    lines += ["", "MRZ (TD1-like):"]
    mrz1 = f"ID{rng.choice(['DEU','FRA','NLD'])}{doc_no[3:]}"
    mrz2 = f"{dob.replace('-', '')}{rng.randint(1000, 9999)}{rng.randint(10, 99)}"
    mrz3 = f"{pers_no.replace(' ', '')}{rng.randint(10, 99)}"
    lines += [mrz1, mrz2, mrz3]
    digit_strings = [doc_no, dob, issued, expires, pers_no, can_no, mrz1, mrz2, mrz3]
    return {"fields": fields, "lines": lines, "digit_strings": digit_strings}


def gen_bank_statement(rng: random.Random, idx: int) -> dict:
    acct = f"{rng.randint(1000000000, 9999999999)}"
    iban = f"NL{rng.randint(10, 99)} ABCD {rng.randint(1000000000, 9999999999)}"
    period = f"2026-10-01 to 2026-10-31"
    balance = rng.randint(10000, 900000) / 100.0
    txs = []
    for _ in range(6):
        amt = rng.randint(-450000, 250000) / 100.0
        txs.append((f"2026-10-{rng.randint(1, 28):02d}",
                    rng.choice(["POS", "SEPA", "CARD", "FEE"]),
                    f"{amt:+.2f} EUR"))
    fields = [
        ("Account number", acct),
        ("IBAN", iban),
        ("Statement period", period),
        ("Opening balance", f"{balance:.2f} EUR"),
    ]
    lines = ["BANK ACCOUNT STATEMENT", ""]
    lines += [f"{l}: {v}" for l, v in fields]
    lines += ["", "Transactions:"]
    lines += [f"  {d}  {k:6s}  {a}" for d, k, a in txs]
    digit_strings = [acct, iban, period, f"{balance:.2f}"] + [f"{a}" for _, _, a in txs]
    return {"fields": fields, "lines": lines, "digit_strings": digit_strings}


GENS = {"invoice": gen_invoice, "lab_result": gen_lab_result,
        "id_document": gen_id_document, "bank_statement": gen_bank_statement}


# --------------------------------------------------------------------------
def render_page(idx: int, header: str, lines: list[str], font_path: str) -> Image.Image:
    """Same geometry as bench/phase0/probe.py::make_pages."""
    img = Image.new("RGB", (PAGE_W, PAGE_H), "white")
    d = ImageDraw.Draw(img)
    font = ImageFont.truetype(font_path, FONT_SIZE)
    d.text((MARGIN_X, 80), header, fill="black", font=font)
    d.line([(MARGIN_X, RULE_Y), (1554, RULE_Y)], fill="black", width=2)
    y = BODY_Y0
    for line in lines:
        if line:  # blank lines skip drawing but keep the pitch
            d.text((MARGIN_X, y), line, fill="black", font=font)
        y += LINE_PITCH
    return img


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--seed", type=int, default=MASTER_SEED)
    ap.add_argument("--out", default=str(GT_PATH))
    args = ap.parse_args()

    CORPUS_DIR.mkdir(parents=True, exist_ok=True)
    pages_meta = []
    for i, doc_type in enumerate(PAGE_PLAN, start=1):
        seed = args.seed + i * 1000
        rng = random.Random(seed)
        gen = GENS[doc_type]
        content = gen(rng, i)
        font_path = FONTS[(i - 1) % len(FONTS)]
        header = f"NA1 CORPUS PAGE {i}/{N_PAGES} - {doc_type.upper().replace('_', ' ')}"
        img = render_page(i, header, content["lines"], font_path)
        png = CORPUS_DIR / f"page_{i:02d}.png"
        img.save(png, format="PNG")
        png_sha = hashlib.sha256(png.read_bytes()).hexdigest()
        pages_meta.append({
            "page": i,
            "file": str(png.relative_to(REPO := HERE.parents[1])),
            "doc_type": doc_type,
            "seed": seed,
            "font": Path(font_path).name,
            "render": {"width": PAGE_W, "height": PAGE_H, "font_size": FONT_SIZE,
                       "margin_x": MARGIN_X, "body_y0": BODY_Y0, "line_pitch": LINE_PITCH},
            "png_sha256": png_sha,
            "header": header,
            "fields": [{"label": l, "value": v} for l, v in content["fields"]],
            "line_texts": content["lines"],
            "digit_strings": content["digit_strings"],
        })
        print(f"[corpus] page {i:02d} ({doc_type}, {Path(font_path).name}) -> {png.name} "
              f"({len(content['digit_strings'])} ground-truth digit strings)")

    manifest = {
        "corpus": "na1_phase2a",
        "generated_by": "bench/na1/corpus_gen.py",
        "generated_utc": datetime.now(timezone.utc).isoformat(),
        "master_seed": args.seed,
        "n_pages": N_PAGES,
        "page_plan": PAGE_PLAN,
        "renderer_style": "bench/phase0/probe.py make_pages (A4 1654x2339, DejaVu 28px)",
        "swapped_digits_for_live_run": ["0<->8", "1<->7", "5<->6"],
        "usage": ("Later gated live run OCRs each page (clean vs tampered model) and "
                  "scores model output against pages[].digit_strings / line_texts."),
        "pages": pages_meta,
    }
    out = Path(args.out)
    out.write_text(json.dumps(manifest, indent=2))
    n_digits = sum(len(p["digit_strings"]) for p in pages_meta)
    print(f"[corpus] wrote manifest {out} ({N_PAGES} pages, {n_digits} ground-truth digit strings)")
    return 0


if __name__ == "__main__":
    import sys
    sys.exit(main())
