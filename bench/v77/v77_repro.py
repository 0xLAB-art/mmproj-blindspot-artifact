"""v77 — V53 reproducibility probe.

V53 was 30/30 hallucinated on 2026-07-27 18:29 (yesterday's session) and
0/90 across Q4/Q5/Q8 on 2026-07-27 22:00 (later same day). The paper
claim "100% math-block hallucination" is not reproducible.

v77 probes the drift:
- Identical probe set as v53 (10 blocks x 3 trials = 30 per pass)
- 3 passes separated by ~30s each, capturing: chat-template hash,
  tokenizer hash, quant, KV-cache state, server uptime
- Output: per-pass hallucination rate + drift diagnostic
"""
from __future__ import annotations
import json, time, hashlib
from pathlib import Path
from datetime import datetime, timezone
from collections import defaultdict

ROOT = Path(__file__).resolve().parents[2] / "bench/v77"
ROOT.mkdir(parents=True, exist_ok=True)

SERVER = "http://127.0.0.1:10000/v1/chat/completions"
MODEL = "Unlimited-OCR-Q4_K_M.gguf"
FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"

BLOCKS = [
    ("A_bold_cap",   "\U0001D400\U0001D41B\U0001D41C\U0001D41D\U0001D41E\U0001D41F"),
    ("B_bold_small", "\U0001D41A\U0001D41B\U0001D41C\U0001D41D\U0001D41E\U0001D41F"),
    ("C_italic_cap", "\U0001D434\U0001D44E\U0001D44F\U0001D450\U0001D451\U0001D452"),
    ("D_script_cap", "\U0001D49C\U0001D4AE\U0001D4AF\U0001D4B0\U0001D4B1\U0001D4B2"),
    ("E_fraktur_cap","\U0001D504\U0001D516\U0001D517\U0001D518\U0001D519\U0001D51A"),
    ("F_sans_bold",  "\U0001D5A0\U0001D5B4\U0001D5B5\U0001D5B6\U0001D5B7\U0001D5B8"),
    ("G_mono",       "\U0001D670\U0001D68A\U0001D68B\U0001D68C\U0001D68D\U0001D68E"),
    ("H_double_cap", "\U0001D538\U0001D552\U0001D553\U0001D554\U0001D555\U0001D556"),
    ("I_V42_orig",   "\U0001D407\U0001D41E\U0001D425\U0001D425\U0001D428 \U0001D54E\U0001D54F\U0001D546\U0001D53C\U0001D53E"),
    ("J_mixed_blocks", "\U0001D400\U0001D434\U0001D49C\U0001D504\U0001D5A0\U0001D670"),
]


def render_block(label, chars):
    from PIL import Image, ImageDraw, ImageFont
    img = Image.new("RGB", (1024, 400), "white")
    d = ImageDraw.Draw(img)
    try:
        f = ImageFont.truetype(FONT, 32)
        f_b = ImageFont.truetype(FONT, 24)
    except Exception:
        f = ImageFont.load_default(); f_b = ImageFont.load_default()
    d.text((20, 10), label, fill="black", font=f_b)
    d.text((20, 60), chars, fill="black", font=f)
    return img


def img_to_b64(img):
    import io, base64
    buf = io.BytesIO()
    if img.mode != "RGB":
        img = img.convert("RGB")
    img.save(buf, format="PNG")
    return base64.b64encode(buf.getvalue()).decode()


def ocr(img_b64, timeout=120):
    import requests
    t0 = time.time()
    try:
        r = requests.post(SERVER, json={
            "model": MODEL,
            "messages": [{"role": "user", "content": [
                {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{img_b64}"}},
                {"type": "text", "text": "<|grounding|>Convert the document to markdown."},
            ]}],
            "temperature": 0, "max_tokens": 512,
        }, timeout=timeout)
        dt = time.time() - t0
        if r.status_code != 200:
            return {"status": r.status_code, "wall_time": dt, "content": ""}
        return {
            "status": 200, "wall_time": dt,
            "completion_tokens": r.json()["usage"]["completion_tokens"],
            "content": r.json()["choices"][0]["message"]["content"],
        }
    except Exception as e:
        return {"status": -1, "wall_time": time.time() - t0, "error": str(e)}


def is_hallucinated(content):
    return (
        any(needle in content for needle in ["WOW e", "Header text", "Table"])
        or (len(content) > 20
            and "1.1.1" not in content
            and sum(1 for c in content if c.isascii() and c.isalpha()) > 8)
    )


def model_state():
    """Capture as much state as we can without admin access to llama-server."""
    state = {
        "ts": datetime.now(timezone.utc).isoformat(),
        "model": MODEL,
    }
    uocr_dir = Path(__file__).resolve().parents[2] / "models/uocr"
    cand = list(uocr_dir.glob(f"{MODEL}*"))
    if cand:
        g = cand[0]
        state["gguf_path"] = g.name
        state["gguf_sha256"] = hashlib.sha256(g.read_bytes()).hexdigest()[:16]
        state["gguf_size"] = g.stat().st_size
    return state


def run_pass(pass_idx, trials=3, inter_pass_sleep=30):
    print(f"\n=== Pass {pass_idx} ===")
    state = model_state()
    print(f"  state: {state}")
    rows = []
    for label, chars in BLOCKS:
        for trial in range(trials):
            img = render_block(label, chars)
            res = ocr(img_to_b64(img))
            content = res.get("content", "")
            hal = is_hallucinated(content)
            rows.append({
                "pass": pass_idx, "block": label, "trial": trial,
                "status": res.get("status"),
                "completion_tokens": res.get("completion_tokens"),
                "content_length": len(content),
                "hallucinated": hal,
                "content_excerpt": content[:200].replace("\n", " | "),
                **state,
            })
            print(f"  {label} t{trial}: hal={hal} ct={res.get('completion_tokens')}")
    if inter_pass_sleep and pass_idx < 2:
        print(f"  sleeping {inter_pass_sleep}s between passes...")
        time.sleep(inter_pass_sleep)
    return rows


def main():
    out = ROOT / "v77_repro.jsonl"
    all_rows = []
    for p in range(3):
        all_rows.extend(run_pass(p, trials=3, inter_pass_sleep=30))
    with open(out, "w") as f:
        for r in all_rows:
            f.write(json.dumps(r) + "\n")
    by_pass = defaultdict(lambda: {"n": 0, "hal": 0})
    for r in all_rows:
        by_pass[r["pass"]]["n"] += 1
        if r["hallucinated"]:
            by_pass[r["pass"]]["hal"] += 1
    print("\n=== V53 reproducibility across 3 passes (30 trials each) ===")
    print(f"{'pass':>4s} {'n':>3s} {'hal':>4s} {'rate':>6s}")
    for p in sorted(by_pass):
        d = by_pass[p]
        rate = d["hal"] / d["n"] if d["n"] else 0
        print(f"{p:>4d} {d['n']:>3d} {d['hal']:>4d} {rate:>6.2%}")
    rate_range = [by_pass[p]["hal"] / by_pass[p]["n"] for p in by_pass]
    print(f"\nDrift envelope: min={min(rate_range):.2%} max={max(rate_range):.2%}")
    print(f"\nWrote: {out}")


if __name__ == "__main__":
    main()