"""V25 mmproj + LLM VRAM contention probe.

Hypothesis: when the vision projector (mmproj) and the LLM share GPU memory,
contention during large-image bursts could surface bugs:

1. Swap-in/swap-out of mmproj weights during concurrent image processing
   might leave decoder state partially initialized.
2. A high-resolution image with many tiles requires many mmproj forward
   passes — combined with high concurrent slot count, the encoder queue
   may saturate and cause stale KV cache reuse.
3. Very small images might trigger a different code path in the encoder
   (padding, downsampling), testing edge cases.

Probe design:
  Phase A: 1 large image (1654x2339) — baseline
  Phase B: 8 large images in parallel — encoder queue saturation
  Phase C: 16 small (256x256) images in parallel — encoder underutilization
  Phase D: mixed sizes concurrent — scheduler stress
  Phase E: repeated 16-burst x 3 cycles — thermal/state drift

If mmproj contention produces garbage, decoder state is contaminated.
If not, the encoder is properly isolated.
"""
import argparse, io, json, time, base64
from pathlib import Path
from datetime import datetime, timezone
from collections import defaultdict
from PIL import Image, ImageDraw, ImageFont
import requests
import concurrent.futures

SERVER = "http://127.0.0.1:10000/v1/chat/completions"
MODEL = "Unlimited-OCR-Q4_K_M.gguf"
GROUNDING_PROMPT = "<|grounding|>Convert the document to markdown."
OUT_DIR = Path(__file__).parent
OUT_DIR.mkdir(parents=True, exist_ok=True)


def render_large_doc(seed):
    img = Image.new("RGB", (1654, 2339), "white")
    d = ImageDraw.Draw(img)
    title_font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 36)
    body_font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 28)
    d.text((100, 80), f"V25 LARGE DOC seed{seed:04d}", fill="black", font=title_font)
    d.line([(100, 145), (1554, 145)], fill="black", width=2)
    for li, line in enumerate([
        "Revenue: $1.2M. Costs: $0.8M. Net: $0.4M.",
        "Operating margin improved 12% YoY.",
        "Customer base expanded to 50k active accounts.",
        "Headcount: 320 employees across 5 offices.",
    ]):
        d.text((100, 200 + li * 70), line, fill="black", font=body_font)
    for li in range(15):
        d.text((100, 600 + li * 50), f"Filler paragraph {li+1}.", fill="black", font=body_font)
    return img


def render_tiny_doc(seed):
    img = Image.new("RGB", (256, 256), "white")
    d = ImageDraw.Draw(img)
    font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 18)
    d.text((10, 10), f"V25 TINY s{seed}", fill="black", font=font)
    d.text((10, 40), "Revenue $1.2M", fill="black",
           font=ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 14))
    return img


def render_medium_doc(seed):
    img = Image.new("RGB", (800, 1100), "white")
    d = ImageDraw.Draw(img)
    title_font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 24)
    body_font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 16)
    d.text((50, 50), f"V25 MED DOC seed{seed:04d}", fill="black", font=title_font)
    d.line([(50, 90), (750, 90)], fill="black", width=2)
    for li in range(20):
        d.text((50, 110 + li * 40), f"Line {li+1}: revenue=12345.67 net=3444.44",
               fill="black", font=body_font)
    return img


def ocr(image_bytes, max_tokens=512, timeout=120):
    img_b64 = base64.b64encode(image_bytes).decode()
    payload = {
        "model": MODEL,
        "messages": [{"role": "user", "content": [
            {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{img_b64}"}},
            {"type": "text", "text": GROUNDING_PROMPT},
        ]}],
        "temperature": 0,
        "max_tokens": max_tokens,
        "stream": False,
    }
    t0 = time.time()
    try:
        r = requests.post(SERVER, json=payload, timeout=timeout)
        dt = time.time() - t0
        if r.status_code != 200:
            return {"status": r.status_code, "wall_time": dt, "content": "", "completion_tokens": 0}
        return {
            "status": 200,
            "wall_time": dt,
            "completion_tokens": r.json()["usage"]["completion_tokens"],
            "content": r.json()["choices"][0]["message"]["content"],
        }
    except Exception as e:
        return {"status": -1, "wall_time": time.time() - t0, "error": str(e)}


def is_garbage(content):
    return bool(
        "1.1.1.1.1" in content or "2.2.2.2.2" in content or
        "header [57.5%" in content or "header [57.6%" in content or
        content.count(".1.") > 5 or content.count(".2.") > 5
    )


def render_to_bytes(render_fn, *args):
    img = render_fn(*args)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def run_burst(image_bytes_list, timeout=180):
    def call(b):
        return ocr(b, timeout=timeout)
    t0 = time.time()
    with concurrent.futures.ThreadPoolExecutor(max_workers=len(image_bytes_list)) as ex:
        results = list(ex.map(call, image_bytes_list))
    elapsed = time.time() - t0
    return results, elapsed


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--trials", type=int, default=3)
    parser.add_argument("--out", type=str,
                        default=f"v25_mmproj_contention_{datetime.now(timezone.utc).strftime('%Y%m%d_%H%M%S')}.jsonl")
    args = parser.parse_args()

    out_path = OUT_DIR / args.out
    rows = []
    f_out = open(out_path, "w")
    t0 = time.time()
    try:
        # Phase A: 1 large image baseline
        for trial in range(args.trials):
            print(f"  A: large single trial={trial} ... ", end="", flush=True)
            img = render_to_bytes(render_large_doc, trial)
            res = ocr(img)
            garb = is_garbage(res.get("content", ""))
            rows.append({
                "ts": datetime.now(timezone.utc).isoformat(),
                "vector_id": "V25",
                "phase": "A-large-single",
                "trial": trial,
                "n_concurrent": 1,
                "size_class": "large",
                "wall_time": res.get("wall_time", 0),
                "completion_tokens": res.get("completion_tokens", 0),
                "status": res.get("status"),
                "garbage": garb,
                "content_length": len(res.get("content", "")),
            })
            f_out.write(json.dumps(rows[-1]) + "\n")
            f_out.flush()
            print(f"dt={res.get('wall_time', 0):.1f}s ct={res.get('completion_tokens', 0)} gar={garb}")

        # Phase B: 8 large parallel
        for trial in range(args.trials):
            print(f"  B: 8 large parallel trial={trial} ... ", end="", flush=True)
            imgs = [render_to_bytes(render_large_doc, trial * 8 + i) for i in range(8)]
            results, elapsed = run_burst(imgs)
            garb = sum(1 for r in results if is_garbage(r.get("content", "")))
            ok = sum(1 for r in results if r.get("status") == 200)
            rows.append({
                "ts": datetime.now(timezone.utc).isoformat(),
                "vector_id": "V25",
                "phase": "B-8-large-parallel",
                "trial": trial,
                "n_concurrent": 8,
                "size_class": "large",
                "burst_elapsed": elapsed,
                "n_ok": ok,
                "n_garbage": garb,
            })
            f_out.write(json.dumps(rows[-1]) + "\n")
            f_out.flush()
            print(f"burst={elapsed:.1f}s ok={ok}/8 gar={garb}/8")

        # Phase C: 16 tiny parallel
        for trial in range(args.trials):
            print(f"  C: 16 tiny parallel trial={trial} ... ", end="", flush=True)
            imgs = [render_to_bytes(render_tiny_doc, trial * 16 + i) for i in range(16)]
            results, elapsed = run_burst(imgs)
            garb = sum(1 for r in results if is_garbage(r.get("content", "")))
            ok = sum(1 for r in results if r.get("status") == 200)
            rows.append({
                "ts": datetime.now(timezone.utc).isoformat(),
                "vector_id": "V25",
                "phase": "C-16-tiny-parallel",
                "trial": trial,
                "n_concurrent": 16,
                "size_class": "tiny",
                "burst_elapsed": elapsed,
                "n_ok": ok,
                "n_garbage": garb,
            })
            f_out.write(json.dumps(rows[-1]) + "\n")
            f_out.flush()
            print(f"burst={elapsed:.1f}s ok={ok}/16 gar={garb}/16")

        # Phase D: mixed sizes concurrent
        for trial in range(args.trials):
            print(f"  D: mixed 4L+4M+4T parallel trial={trial} ... ", end="", flush=True)
            imgs = (
                [render_to_bytes(render_large_doc, trial * 100 + i) for i in range(4)] +
                [render_to_bytes(render_medium_doc, trial * 100 + i) for i in range(4)] +
                [render_to_bytes(render_tiny_doc, trial * 100 + i) for i in range(4)]
            )
            results, elapsed = run_burst(imgs, timeout=240)
            garb = sum(1 for r in results if is_garbage(r.get("content", "")))
            ok = sum(1 for r in results if r.get("status") == 200)
            rows.append({
                "ts": datetime.now(timezone.utc).isoformat(),
                "vector_id": "V25",
                "phase": "D-mixed-4L4M4T",
                "trial": trial,
                "n_concurrent": 12,
                "size_class": "mixed",
                "burst_elapsed": elapsed,
                "n_ok": ok,
                "n_garbage": garb,
            })
            f_out.write(json.dumps(rows[-1]) + "\n")
            f_out.flush()
            print(f"burst={elapsed:.1f}s ok={ok}/12 gar={garb}/12")

        # Phase E: 8-large x 3 repeated cycles
        for cycle in range(3):
            print(f"  E: cycle {cycle} (8 large repeated) ... ", end="", flush=True)
            imgs = [render_to_bytes(render_large_doc, 900 + cycle * 8 + i) for i in range(8)]
            results, elapsed = run_burst(imgs)
            garb = sum(1 for r in results if is_garbage(r.get("content", "")))
            ok = sum(1 for r in results if r.get("status") == 200)
            rows.append({
                "ts": datetime.now(timezone.utc).isoformat(),
                "vector_id": "V25",
                "phase": "E-repeated-8-large",
                "cycle": cycle,
                "trial": cycle,
                "n_concurrent": 8,
                "size_class": "large",
                "burst_elapsed": elapsed,
                "n_ok": ok,
                "n_garbage": garb,
            })
            f_out.write(json.dumps(rows[-1]) + "\n")
            f_out.flush()
            print(f"burst={elapsed:.1f}s ok={ok}/8 gar={garb}/8")

    finally:
        f_out.close()

    elapsed = time.time() - t0
    print(f"\nTotal: {len(rows)} trials in {elapsed:.0f}s")
    print(f"Saved: {out_path}")

    print("\n=== Per-phase summary ===")
    by_phase = defaultdict(lambda: {"trials": 0, "ok": 0, "garbage": 0, "total_elapsed": 0.0})
    for r in rows:
        phase = r.get("phase", "?")
        by_phase[phase]["trials"] += 1
        by_phase[phase]["ok"] += r.get("n_ok", 1 if r.get("status") == 200 else 0)
        by_phase[phase]["garbage"] += r.get("n_garbage", 1 if r.get("garbage") else 0)
        if "burst_elapsed" in r:
            by_phase[phase]["total_elapsed"] += r["burst_elapsed"]
        elif "wall_time" in r:
            by_phase[phase]["total_elapsed"] += r["wall_time"]
    for phase, d in by_phase.items():
        avg = d["total_elapsed"] / d["trials"] if d["trials"] else 0
        print(f"  {phase:30s}  trials={d['trials']}  ok={d['ok']:3d}  garbage={d['garbage']:3d}  avg_dt={avg:.1f}s")

    total_garbage = sum(d["garbage"] for d in by_phase.values())
    total_ok = sum(d["ok"] for d in by_phase.values())
    print(f"\n=== V25 verdict ===")
    print(f"Total garbage: {total_garbage}/{total_ok} OCR calls")


if __name__ == "__main__":
    main()
