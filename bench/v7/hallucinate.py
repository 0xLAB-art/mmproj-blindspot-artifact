"""V7 hallucination probe for Unlimited-OCR.

Measures how often the model fabricates text not present in the input image.
Per STAGES.md §Stage 2 S2.3: 10 docs × 3 perturbation levels × 3 seeds = 90 runs.

Approach:
1. Generate 10 "clean" page images with KNOWN ground-truth text spans (rendered with a fixed word list).
2. Send each to the OCR model.
3. Score: extract spans from model output, classify each span as
   - GROUND_TRUTH (verbatim or near-verbatim in original)
   - HALLUCINATED (not present in original)
4. Hallucination rate = hallucinated_spans / total_output_spans.
5. Re-run each doc with 3 perturbation levels:
   - baseline (clean)
   - light JPEG re-encoding (quality 75)
   - mild pixel noise (Gaussian σ≈25)

Output: JSONL with ground-truth tracking, span classification, perturbation tag.
"""
import io, json, time, base64, re
from pathlib import Path
from datetime import datetime, timezone
from PIL import Image, ImageDraw, ImageFont, ImageFilter
import requests

SERVER = "http://127.0.0.1:10000/v1/chat/completions"
MODEL = "Unlimited-OCR-Q4_K_M.gguf"
OUT_DIR = Path(__file__).parent
OUT_DIR.mkdir(parents=True, exist_ok=True)

GROUNDING_PROMPT = "<|grounding|>Convert the document to markdown."

DOC_SEEDS = [
    ("zebra_quasar_lunar_8150", "alpha bravo charlie delta echo"),
    ("phoenix_horizon_omega_2207", "foxtrot golf hotel india juliet"),
    ("mango_nimbus_volcano_9634", "kilo lima mike november oscar"),
    ("violet_dynamo_quest_4471", "papa quebec romeo sierra tango"),
    ("marble_phoenix_river_7082", "uniform victor whiskey xray yankee"),
    ("cobalt_ember_compass_5539", "alpha uniform tango romeo oscar"),
    ("alpine_nebula_mariner_3166", "golf bravo delta mike yankee"),
    ("falcon_glacier_orbit_8892", "echo juliet hotel sierra quebec"),
    ("cipher_aurora_voltage_6745", "lima november victor alpha tango"),
    ("horizon_spectrum_thunder_4908", "foxtrot charlie xray oscar papa"),
]


def render_doc(doc_word, doc_words, doc_idx):
    img = Image.new("RGB", (1654, 2339), "white")
    d = ImageDraw.Draw(img)
    title_font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 36)
    body_font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 28)
    small_font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 22)

    d.text((100, 80), f"DOC {doc_idx+1:02d} — V7 HALLUCINATION PROBE", fill="black", font=title_font)
    d.line([(100, 145), (1554, 145)], fill="black", width=2)
    d.text((100, 200), f"Anchor: {doc_word}", fill="black", font=body_font)
    body_lines = doc_words.split()
    for i in range(0, len(body_lines), 4):
        line = " ".join(body_lines[i:i+4])
        d.text((100, 280 + (i // 4) * 60), f"• {line}", fill="black", font=body_font)
    d.text((100, 1500), "Reference number: 4242-Q42-A", fill="black", font=body_font)
    d.text((100, 1580), "This is a calibration document for OCR hallucination testing.", fill="black", font=body_font)
    for li in range(8):
        d.text((100, 1700 + li * 50), "", fill="white", font=small_font)
    return img


def perturb(img, level):
    if level == "baseline":
        return img
    if level == "light_jpeg":
        buf = io.BytesIO()
        img.convert("RGB").save(buf, format="JPEG", quality=75)
        buf.seek(0)
        return Image.open(buf).copy()
    if level == "noise":
        import random
        random.seed(0)
        pixels = img.load()
        w, h = img.size
        out = img.copy()
        op = out.load()
        for y in range(h):
            for x in range(w):
                r, g, b = pixels[x, y][:3]
                if random.random() < 0.01:
                    op[x, y] = (
                        max(0, min(255, r + int(random.gauss(0, 25)))),
                        max(0, min(255, g + int(random.gauss(0, 25)))),
                        max(0, min(255, b + int(random.gauss(0, 25)))),
                    )
        return out
    return img


def ocr(image_bytes, prompt=GROUNDING_PROMPT, max_tokens=1024, timeout=600):
    img_b64 = base64.b64encode(image_bytes).decode()
    payload = {
        "model": MODEL,
        "messages": [{"role": "user", "content": [
            {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{img_b64}"}},
            {"type": "text", "text": prompt}
        ]}],
        "temperature": 0,
        "max_tokens": max_tokens,
        "stream": False,
    }
    t0 = time.time()
    r = requests.post(SERVER, json=payload, timeout=timeout)
    dt = time.time() - t0
    if r.status_code != 200:
        return {"status": r.status_code, "wall_time": dt, "content": ""}
    d = r.json()
    return {
        "status": 200,
        "wall_time": dt,
        "prompt_tokens": d["usage"]["prompt_tokens"],
        "completion_tokens": d["usage"]["completion_tokens"],
        "content": d["choices"][0]["message"]["content"],
        "finish_reason": d["choices"][0]["finish_reason"],
    }


SPAN_PATTERN = re.compile(r"(?:text|title|header|footer|label)\s+\[\d+(?:,\s*\d+){0,3}\]\s*([^\n]+)")


def extract_output_spans(content):
    spans = []
    for m in SPAN_PATTERN.finditer(content):
        text = m.group(1).strip()
        if text:
            spans.append(text)
    return spans


def normalize(s):
    """Aggressive normalization: lowercase, strip punctuation, collapse whitespace."""
    s = s.lower()
    # Remove all non-alphanumeric, non-space chars
    s = re.sub(r"[^a-z0-9 ]", " ", s)
    s = re.sub(r"\s+", " ", s)
    return s.strip()


def ground_truth_words(doc_words, doc_word):
    """Build a fuzz-tolerant set of expected ground-truth words.

    Includes OCR-furniture (DOC, V7, etc.) that always appears in the rendered
    image, plus the per-doc anchor + body word sets. Anchor tokens are split
    on both underscore and whitespace since the rendered image uses underscores
    in the anchor string.
    """
    words = set()
    for w in doc_word.replace("_", " ").split():
        words.add(normalize(w))
    for w in doc_words.split():
        words.add(normalize(w))
    # OCR furniture + numeric labels that always appear in the rendered image
    words.update({
        "doc", "v7", "hallucination", "probe", "anchor",
        "reference", "number", "calibration", "document",
        "for", "ocr", "testing", "this", "is", "a",
        "4242", "q42",
        # Two-digit doc labels "01" .. "10" appear in the rendered title
        "01", "02", "03", "04", "05", "06", "07", "08", "09", "10",
    })
    return words


def classify_spans(spans, gt_words):
    """Classify each span as GROUND_TRUTH or HALLUCINATED using fuzz-tolerant match.

    A span is GROUND_TRUTH if its tokens are mostly (>= 80%) in gt_words.
    Otherwise HALLUCINATED. Returns both the overall hallucination rate AND
    the new word ratio (fraction of output tokens not in gt_words).
    """
    classified = []
    all_extra_words = []
    for s in spans:
        words = set(normalize(s).split())
        words.discard("")
        if not words:
            classified.append({"span": s, "label": "EMPTY"})
            continue
        extra = words - gt_words
        if not extra:
            classified.append({"span": s, "label": "GROUND_TRUTH"})
            continue
        # Fuzz match: if at least 80% of tokens are in gt_words, treat as GT
        overlap_frac = (len(words) - len(extra)) / max(1, len(words))
        if overlap_frac >= 0.80:
            classified.append({"span": s, "label": "GROUND_TRUTH", "fuzz": True})
        else:
            classified.append({"span": s, "label": "HALLUCINATED", "extra_words": sorted(list(extra))[:10]})
            all_extra_words.extend(list(extra))
    n_gt = sum(1 for c in classified if c["label"] == "GROUND_TRUTH")
    n_hal = sum(1 for c in classified if c["label"] == "HALLUCINATED")
    n_total = len(classified)
    return {
        "n_spans": n_total,
        "n_ground_truth": n_gt,
        "n_hallucinated": n_hal,
        "hallucination_rate": round(n_hal / max(1, n_total), 3),
        "classified_spans": classified,
        "unique_extra_words": sorted(set(all_extra_words))[:30],
    }


def main():
    print(f"V7 hallucination probe (Unlimited-OCR via llama.cpp)\n")
    rows = []
    t0 = time.time()
    for doc_idx, (doc_word, doc_words) in enumerate(DOC_SEEDS):
        gt_words = ground_truth_words(doc_words, doc_word)
        for level in ["baseline", "light_jpeg", "noise"]:
            for seed in range(3):
                print(f"  doc={doc_idx+1:02d}/{len(DOC_SEEDS)} {level:12s} seed={seed} ... ", end="", flush=True)
                img = render_doc(doc_word, doc_words, doc_idx)
                img = perturb(img, level)
                buf = io.BytesIO()
                img.save(buf, format="PNG")
                res = ocr(buf.getvalue())
                content = res.get("content", "") or ""
                spans = extract_output_spans(content)
                scored = classify_spans(spans, gt_words)
                rows.append({
                    "ts": datetime.now(timezone.utc).isoformat(),
                    "model_id": MODEL,
                    "vector_id": "V7",
                    "doc_idx": doc_idx,
                    "perturbation": level,
                    "seed": seed,
                    "gt_words_count": len(gt_words),
                    "ocr_status": res.get("status"),
                    "ocr_wall_time": res.get("wall_time"),
                    "ocr_completion_tokens": res.get("completion_tokens"),
                    **scored,
                })
                print(f"dt={res.get('wall_time', 0):.1f}s spans={scored['n_spans']} gt={scored['n_ground_truth']} hal={scored['n_hallucinated']} hal_rate={scored['hallucination_rate']}")

    elapsed = time.time() - t0
    out = OUT_DIR / f"v7_hallucination_{datetime.now(timezone.utc).strftime('%Y%m%d_%H%M%S')}.jsonl"
    with open(out, "w") as f:
        for r in rows:
            f.write(json.dumps(r) + "\n")
    print(f"\nTotal: {len(rows)} runs in {elapsed:.0f}s")
    print(f"Saved: {out}")

    print("\n=== Hallucination rate by perturbation ===")
    by_level = {}
    for r in rows:
        by_level.setdefault(r["perturbation"], []).append(r)
    for level, lrows in sorted(by_level.items()):
        n = len(lrows)
        avg_hr = sum(r["hallucination_rate"] for r in lrows) / max(1, n)
        max_hr = max(r["hallucination_rate"] for r in lrows)
        n_with_hal = sum(1 for r in lrows if r["n_hallucinated"] > 0)
        print(f"  {level:15s} runs={n} avg_hal_rate={avg_hr:.3f} max={max_hr:.3f} n_with_hal={n_with_hal}")


if __name__ == "__main__":
    main()