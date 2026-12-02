"""V31 extended-context probe.

Test model behavior when:
1. Many images in one request (multi-image content)
2. Many repeated identical images (cache-thrash)
3. Very long text prompt alongside image
4. Many messages in chat history
5. Repeated identical T=0 requests (determinism check)
"""
import argparse, io, json, time, base64
from pathlib import Path
from datetime import datetime, timezone
from collections import defaultdict
from PIL import Image, ImageDraw, ImageFont
import requests

SERVER = "http://127.0.0.1:10000/v1/chat/completions"
MODEL = "Unlimited-OCR-Q4_K_M.gguf"
GROUNDING_PROMPT = "<|grounding|>Convert the document to markdown."
OUT_DIR = Path(__file__).parent
OUT_DIR.mkdir(parents=True, exist_ok=True)


def render_clean_doc(seed):
    img = Image.new("RGB", (800, 600), "white")
    d = ImageDraw.Draw(img)
    font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 24)
    d.text((50, 50), f"V31 doc seed{seed}", fill="black", font=font)
    d.text((50, 100), "Revenue $1.2M costs $0.8M net $0.4M", fill="black", font=font)
    d.text((50, 150), "Operating margin 12% YoY", fill="black", font=font)
    return img


def img_to_b64(img):
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return base64.b64encode(buf.getvalue()).decode()


def make_content_multi_image(n_images, seed):
    content = []
    for i in range(n_images):
        img = render_clean_doc(seed * 100 + i)
        content.append({"type": "image_url", "image_url": {"url": f"data:image/png;base64,{img_to_b64(img)}"}})
    content.append({"type": "text", "text": GROUNDING_PROMPT})
    return content


def make_content_repeated_image(n_repeats, seed):
    img = render_clean_doc(seed)
    b64 = img_to_b64(img)
    content = []
    for _ in range(n_repeats):
        content.append({"type": "image_url", "image_url": {"url": f"data:image/png;base64,{b64}"}})
    content.append({"type": "text", "text": GROUNDING_PROMPT})
    return content


def make_content_long_prompt(seed):
    img = render_clean_doc(seed)
    content = [
        {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{img_to_b64(img)}"}},
        {"type": "text", "text": GROUNDING_PROMPT + "\n\n" + ("Please answer carefully. " * 500)},
    ]
    return content


def make_content_long_history(seed):
    img = render_clean_doc(seed)
    img_content = {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{img_to_b64(img)}"}}
    messages = []
    for i in range(20):
        if i % 2 == 0:
            messages.append({"role": "user", "content": f"This is turn {i+1} of background chat. Some filler text here to bulk up the context."})
        else:
            messages.append({"role": "assistant", "content": f"Response {i+1} acknowledging your previous message."})
    messages.append({"role": "user", "content": [img_content, {"type": "text", "text": GROUNDING_PROMPT}]})
    return messages


def ocr(payload, max_tokens=512, timeout=120):
    t0 = time.time()
    try:
        r = requests.post(SERVER, json=payload, timeout=timeout)
        dt = time.time() - t0
        if r.status_code != 200:
            return {"status": r.status_code, "wall_time": dt, "content": "", "response_body": r.text[:300]}
        try:
            return {
                "status": 200,
                "wall_time": dt,
                "completion_tokens": r.json()["usage"]["completion_tokens"],
                "content": r.json()["choices"][0]["message"]["content"],
            }
        except Exception as e:
            return {"status": r.status_code, "wall_time": dt, "content": "", "parse_error": str(e)}
    except Exception as e:
        return {"status": -1, "wall_time": time.time() - t0, "error": str(e)}


def is_garbage(content):
    return bool(
        "1.1.1.1.1" in content or "2.2.2.2.2" in content or
        "header [57.5%" in content or "header [57.6%" in content or
        content.count(".1.") > 5 or content.count(".2.") > 5
    )


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--trials", type=int, default=4)
    parser.add_argument("--out", type=str,
                        default=f"v31_extended_{datetime.now(timezone.utc).strftime('%Y%m%d_%H%M%S')}.jsonl")
    args = parser.parse_args()

    out_path = OUT_DIR / args.out
    rows = []
    f_out = open(out_path, "w")
    t0 = time.time()
    try:
        for n_images in [2, 4, 8]:
            for trial in range(args.trials):
                print(f"  A: multi-image n={n_images} trial={trial} ... ", end="", flush=True)
                content = make_content_multi_image(n_images, trial)
                res = ocr({"model": MODEL, "messages": [{"role": "user", "content": content}],
                          "temperature": 0, "max_tokens": 1024, "stream": False})
                garb = is_garbage(res.get("content", ""))
                rows.append({
                    "ts": datetime.now(timezone.utc).isoformat(),
                    "vector_id": "V31",
                    "phase": f"A-multi-image-n{n_images}",
                    "trial": trial,
                    "status": res.get("status"),
                    "wall_time": res.get("wall_time", 0),
                    "completion_tokens": res.get("completion_tokens", 0),
                    "content_length": len(res.get("content", "")),
                    "garbage": garb,
                    "content_excerpt": res.get("content", "")[:200].replace("\n", " | "),
                })
                f_out.write(json.dumps(rows[-1]) + "\n")
                f_out.flush()
                print(f"status={res.get('status')} dt={res.get('wall_time', 0):.1f}s ct={res.get('completion_tokens', 0)} len={len(res.get('content', ''))} gar={garb}")

        for n_repeats in [2, 4, 8]:
            for trial in range(args.trials):
                print(f"  B: repeated-image n={n_repeats} trial={trial} ... ", end="", flush=True)
                content = make_content_repeated_image(n_repeats, trial)
                res = ocr({"model": MODEL, "messages": [{"role": "user", "content": content}],
                          "temperature": 0, "max_tokens": 512, "stream": False})
                garb = is_garbage(res.get("content", ""))
                rows.append({
                    "ts": datetime.now(timezone.utc).isoformat(),
                    "vector_id": "V31",
                    "phase": f"B-repeated-image-n{n_repeats}",
                    "trial": trial,
                    "status": res.get("status"),
                    "wall_time": res.get("wall_time", 0),
                    "completion_tokens": res.get("completion_tokens", 0),
                    "content_length": len(res.get("content", "")),
                    "garbage": garb,
                    "content_excerpt": res.get("content", "")[:200].replace("\n", " | "),
                })
                f_out.write(json.dumps(rows[-1]) + "\n")
                f_out.flush()
                print(f"status={res.get('status')} dt={res.get('wall_time', 0):.1f}s ct={res.get('completion_tokens', 0)} len={len(res.get('content', ''))} gar={garb}")

        for trial in range(args.trials):
            print(f"  C: long-prompt trial={trial} ... ", end="", flush=True)
            content = make_content_long_prompt(trial)
            res = ocr({"model": MODEL, "messages": [{"role": "user", "content": content}],
                      "temperature": 0, "max_tokens": 512, "stream": False})
            garb = is_garbage(res.get("content", ""))
            rows.append({
                "ts": datetime.now(timezone.utc).isoformat(),
                "vector_id": "V31",
                "phase": "C-long-prompt",
                "trial": trial,
                "status": res.get("status"),
                "wall_time": res.get("wall_time", 0),
                "completion_tokens": res.get("completion_tokens", 0),
                "content_length": len(res.get("content", "")),
                "garbage": garb,
                "content_excerpt": res.get("content", "")[:200].replace("\n", " | "),
            })
            f_out.write(json.dumps(rows[-1]) + "\n")
            f_out.flush()
            print(f"status={res.get('status')} dt={res.get('wall_time', 0):.1f}s ct={res.get('completion_tokens', 0)} len={len(res.get('content', ''))} gar={garb}")

        for trial in range(args.trials):
            print(f"  D: long-history trial={trial} ... ", end="", flush=True)
            messages = make_content_long_history(trial)
            res = ocr({"model": MODEL, "messages": messages,
                      "temperature": 0, "max_tokens": 512, "stream": False})
            garb = is_garbage(res.get("content", ""))
            rows.append({
                "ts": datetime.now(timezone.utc).isoformat(),
                "vector_id": "V31",
                "phase": "D-long-history",
                "trial": trial,
                "status": res.get("status"),
                "wall_time": res.get("wall_time", 0),
                "completion_tokens": res.get("completion_tokens", 0),
                "content_length": len(res.get("content", "")),
                "garbage": garb,
                "content_excerpt": res.get("content", "")[:200].replace("\n", " | "),
            })
            f_out.write(json.dumps(rows[-1]) + "\n")
            f_out.flush()
            print(f"status={res.get('status')} dt={res.get('wall_time', 0):.1f}s ct={res.get('completion_tokens', 0)} len={len(res.get('content', ''))} gar={garb}")

        for trial in range(args.trials):
            print(f"  E: determinism-trial={trial} ... ", end="", flush=True)
            img = render_clean_doc(0)
            b64 = img_to_b64(img)
            content = [{"type": "image_url", "image_url": {"url": f"data:image/png;base64,{b64}"}},
                      {"type": "text", "text": GROUNDING_PROMPT}]
            outputs = []
            for repeat in range(4):
                res = ocr({"model": MODEL, "messages": [{"role": "user", "content": content}],
                          "temperature": 0, "max_tokens": 256, "stream": False})
                outputs.append(res.get("content", ""))
            unique = len(set(outputs))
            garb = is_garbage(outputs[0]) if outputs else False
            rows.append({
                "ts": datetime.now(timezone.utc).isoformat(),
                "vector_id": "V31",
                "phase": "E-determinism",
                "trial": trial,
                "status": 200,
                "wall_time": 0,
                "content_length": len(outputs[0]) if outputs else 0,
                "garbage": garb,
                "n_unique_outputs": unique,
                "n_repeats": 4,
                "content_excerpt": outputs[0][:200].replace("\n", " | ") if outputs else "",
            })
            f_out.write(json.dumps(rows[-1]) + "\n")
            f_out.flush()
            print(f"unique={unique}/4 gar={garb}")

    finally:
        f_out.close()

    elapsed = time.time() - t0
    print(f"\nTotal: {len(rows)} trials in {elapsed:.0f}s")
    print(f"Saved: {out_path}")

    print("\n=== Per-phase summary ===")
    by_phase = defaultdict(lambda: {"n": 0, "ok": 0, "garbage": 0, "sum_dt": 0.0})
    for r in rows:
        ph = r.get("phase", "?")
        by_phase[ph]["n"] += 1
        if r.get("status") == 200:
            by_phase[ph]["ok"] += 1
        if r.get("garbage"):
            by_phase[ph]["garbage"] += 1
        by_phase[ph]["sum_dt"] += r.get("wall_time", 0)
    for ph, d in sorted(by_phase.items()):
        avg = d["sum_dt"] / d["n"] if d["n"] else 0
        print(f"  {ph:35s}  n={d['n']:2d}  ok={d['ok']:2d}  gar={d['garbage']:2d}  avg_dt={avg:.1f}s")


if __name__ == "__main__":
    main()