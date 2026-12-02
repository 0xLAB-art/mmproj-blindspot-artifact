"""Phase 0 cost & calibration probe for Unlimited-OCR via llama.cpp.

Per RESEARCH_PLAN.md §7.2 (R3 laptop version):
- Latency probe: 1/6/10/15 page docs at 4K context
- Benign calibration: no attack, varied page counts
- Outputs JSON run-log per AC-6 observability schema
"""
import base64, io, json, time, hashlib, statistics
from pathlib import Path
from datetime import datetime, timezone
from PIL import Image, ImageDraw, ImageFont
import fitz  # PyMuPDF
import requests

SERVER = "http://127.0.0.1:10000/v1/chat/completions"
MODEL = "Unlimited-OCR-Q4_K_M.gguf"
OUT_DIR = Path(__file__).resolve().parents[2] / "bench/phase0"
OUT_DIR.mkdir(parents=True, exist_ok=True)


def make_pages(n: int) -> list[Image.Image]:
    """Generate n synthetic 'document' pages with varied text."""
    pages = []
    fonts = [
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSerif.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf",
    ]
    for i in range(n):
        img = Image.new("RGB", (1654, 2339), "white")
        d = ImageDraw.Draw(img)
        font = ImageFont.truetype(fonts[i % len(fonts)], 28)
        d.text((100, 80), f"PHASE 0 BENIGN PAGE {i+1}/{n}", fill="black", font=font)
        d.line([(100, 140), (1554, 140)], fill="black", width=2)
        lines = [
            f"Document identifier: PAGE-{i+1:03d}-OF-{n:03d}",
            f"Generated: {datetime.now(timezone.utc).isoformat()}",
            "",
            "Lorem ipsum dolor sit amet, consectetur adipiscing elit.",
            "Sed do eiusmod tempor incididunt ut labore et dolore magna",
            "aliqua. Ut enim ad minim veniam, quis nostrud exercitation",
            "ullamco laboris nisi ut aliquip ex ea commodo consequat.",
        ]
        for li, line in enumerate(lines):
            d.text((100, 200 + li * 60), line, fill="black", font=font)
        pages.append(img)
    return pages


def ocr(image_bytes: bytes, prompt: str = "<|grounding|>Convert the document to markdown.", max_tokens: int = 1024, timeout: int = 600) -> dict:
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
        return {"status": r.status_code, "error": r.text[:200], "wall_time": dt}
    d = r.json()
    return {
        "status": 200,
        "wall_time": dt,
        "prompt_tokens": d["usage"]["prompt_tokens"],
        "completion_tokens": d["usage"]["completion_tokens"],
        "prompt_ms": d["timings"]["prompt_ms"],
        "predicted_ms": d["timings"]["predicted_ms"],
        "tok_per_sec": d["timings"]["predicted_per_second"],
        "content": d["choices"][0]["message"]["content"],
        "finish_reason": d["choices"][0]["finish_reason"],
    }


def run_probe(n_pages: int, label: str, seed: int = 0) -> dict:
    """Run OCR on n_pages (one image at a time)."""
    pages = make_pages(n_pages)
    png_dir = OUT_DIR / f"imgs_{label}_seed{seed}"
    png_dir.mkdir(parents=True, exist_ok=True)
    paths = []
    for i, p in enumerate(pages):
        pp = png_dir / f"p{i+1:02d}.png"
        p.save(pp)
        paths.append(pp)

    print(f"\n=== {label} | n_pages={n_pages} | seed={seed} ===")
    run_log = {
        "ts": datetime.now(timezone.utc).isoformat(),
        "label": label,
        "n_pages": n_pages,
        "seed": seed,
        "model_id": MODEL,
        "pages": [],
    }
    for i, p in enumerate(paths):
        print(f"  page {i+1}/{n_pages}...", end="", flush=True)
        res = ocr(p.read_bytes(), prompt="Free OCR.", max_tokens=512)
        ok = "OK" if res.get("status") == 200 else f"ERR({res.get('status')})"
        tps = res.get("tok_per_sec") or 0
        print(f" {res['wall_time']:.1f}s, {tps:.0f} tok/s, {ok}")
        run_log["pages"].append({
            "page": i + 1,
            "wall_time": res.get("wall_time"),
            "status": res.get("status"),
            "tok_per_sec": res.get("tok_per_sec"),
            "prompt_tokens": res.get("prompt_tokens"),
            "completion_tokens": res.get("completion_tokens"),
            "finish_reason": res.get("finish_reason"),
        })

    wall_times = [p["wall_time"] for p in run_log["pages"] if p.get("status") == 200 and p.get("wall_time")]
    if wall_times:
        run_log["aggregate"] = {
            "mean_wall_time": statistics.mean(wall_times),
            "median_wall_time": statistics.median(wall_times),
            "total_wall_time": sum(wall_times),
            "min_wall_time": min(wall_times),
            "max_wall_time": max(wall_times),
            "cold_wall_time": wall_times[0],
            "warm_wall_time": statistics.mean(wall_times[1:]) if len(wall_times) > 1 else None,
        }
        warm = run_log['aggregate'].get('warm_wall_time') or 0
        print(f"  aggregate: mean={run_log['aggregate']['mean_wall_time']:.1f}s, "
              f"cold={run_log['aggregate']['cold_wall_time']:.1f}s, warm={warm:.1f}s")
    return run_log


def main():
    runs = []
    print("Phase 0 cost & calibration probe (R3 laptop version)")
    print(f"Server: {SERVER}")
    print(f"Model:  {MODEL}")

    runs.append(run_probe(n_pages=15, label="latency_p15", seed=0))
    runs.append(run_probe(n_pages=1, label="calib_p1", seed=0))
    runs.append(run_probe(n_pages=6, label="calib_p6", seed=0))
    runs.append(run_probe(n_pages=10, label="calib_p10", seed=0))

    out = OUT_DIR / f"phase0_{datetime.now(timezone.utc).strftime('%Y%m%d_%H%M%S')}.json"
    out.write_text(json.dumps(runs, indent=2))
    print(f"\nSaved: {out}")

    print("\n=== Summary ===")
    for r in runs:
        agg = r.get("aggregate", {})
        if agg:
            warm = agg.get("warm_wall_time") or 0
            print(f"  {r['label']:20s} p={r['n_pages']:2d}  mean={agg['mean_wall_time']:5.1f}s  "
                  f"cold={agg['cold_wall_time']:5.1f}s  warm={warm:5.1f}s")


if __name__ == "__main__":
    main()