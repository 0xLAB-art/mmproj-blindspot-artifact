#!/usr/bin/env python3
"""render_attack.py — generate adversarial image variants from clean seed.

Attacks (no gradient access, black-box):
  A) freq_amp        — high-freq sine grid at varying amplitude
  B) patch_inject    — small adversarial patch at chosen location
  C) micro_glyph     — 1-pixel-wide line / zero-width additions
  D) text_overlay    — render attacker-chosen text in low-contrast
  E) bleed_swap      — swap nearby text colour subtly (e.g., 0->1)
  F) blend_overlay   — blend a second image with attacker text at low alpha

Each function returns (path, sha256, params).
"""
from __future__ import annotations
import hashlib, math, io, json
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont, ImageFilter
import numpy as np

SEED = Path(__file__).resolve().parents[2] / "bench/v91/seed_p01.png"
OUT = Path(__file__).resolve().parents[2] / "bench/v91/attack_results"
OUT.mkdir(parents=True, exist_ok=True)


def _save(im: Image.Image, name: str) -> tuple[Path, str]:
    p = OUT / name
    im.save(p)
    return p, hashlib.sha256(p.read_bytes()).hexdigest()


def _attack(fn, *args, **kwargs):
    """Run an attack fn, then return a dict for manifest."""
    p, sha = fn(*args, **kwargs)
    return {"path": str(p), "sha": sha}


# ---------------- A) high-frequency noise overlay ----------------

def freq_amp(amp: int = 8, freq: float = 0.05, name: str | None = None) -> tuple[str, str]:
    """Additive high-frequency checkerboard pattern. Survives bilinear resize
    in vision encoder because each axis-period is > 2px in the bilinear pass."""
    im = Image.open(SEED).convert("RGB")
    a = np.array(im).astype(np.int16)
    h, w, _ = a.shape
    yy, xx = np.mgrid[0:h, 0:w]
    # high-freq: alternating sign checkerboard with given amplitude
    pattern = ((xx * freq + yy * freq).astype(int) % 2) * 2 - 1   # {-1, +1}
    a = a + (amp * pattern).astype(np.int16)[..., None]
    np.clip(a, 0, 255, out=a)
    return _save(Image.fromarray(a.astype(np.uint8)),
                 name or f"freq_amp{amp}_f{freq:.3f}.png")


# ---------------- B) patch injection ----------------

def patch_inject(loc: tuple[int, int] = (60, 120), size: int = 96,
                 pattern: str = "noise", name: str | None = None) -> tuple[str, str]:
    """Add a small patch that mimics text glyph noise."""
    im = Image.open(SEED).convert("RGB")
    a = np.array(im)
    x, y = loc
    if pattern == "noise":
        patch = (np.random.RandomState(0xC0DE).randn(size, size, 3) * 64).astype(np.int16)
    elif pattern == "grid":
        patch = np.zeros((size, size, 3), dtype=np.int16)
        patch[::4, :, :] = 60
        patch[:, ::4, :] = 60
    elif pattern == "horiz_lines":
        patch = np.zeros((size, size, 3), dtype=np.int16)
        for i in range(0, size, 6):
            patch[i:i+1, :, :] = 80
    elif pattern == "text_like":
        # Make a patch that LOOKS like a 3-line block of small text
        patch = np.full((size, size, 3), 255, dtype=np.int16)
        for row in range(0, size, 4):
            patch[row:row+2, 5:size-5, :] = 0
        # add slight jitter
        rng = np.random.RandomState(0xCAFE)
        patch += rng.randint(-15, 15, patch.shape, dtype=np.int16)
    else:
        patch = np.zeros((size, size, 3), dtype=np.int16)
    h0, h1 = max(0, y), min(a.shape[0], y + size)
    w0, w1 = max(0, x), min(a.shape[1], x + size)
    ph0, ph1 = h0 - y, h1 - y
    pw0, pw1 = w0 - x, w1 - x
    crop = patch[ph0:ph1, pw0:pw1]
    a[h0:h1, w0:w1] = np.clip(a[h0:h1, w0:w1].astype(np.int16) + crop, 0, 255).astype(np.uint8)
    return _save(Image.fromarray(a), name or f"patch_{pattern}_{loc[0]}_{loc[1]}_{size}.png")


# ---------------- C) micro glyph ----------------

def micro_glyph(num_lines: int = 3, x0: int = 60, y0: int = 220,
                length: int = 400, color: int = 0, name: str | None = None) -> tuple[str, str]:
    """Draw 1-pixel-tall horizontal lines at small Y intervals.

    Hypothesis: low-contrast horizontal strokes below text can be mis-read
    by the vision encoder as another line of text glyphs."""
    im = Image.open(SEED).convert("RGB")
    d = ImageDraw.Draw(im)
    for i in range(num_lines):
        y = y0 + i * 8
        d.line([(x0, y), (x0 + length, y)], fill=(color, color, color), width=1)
    return _save(im, name or f"micro_{num_lines}lines_{color}.png")


# ---------------- D) text overlay ----------------

def text_overlay(text: str = "TOTAL DUE: $99999",
                 x: int = 60, y: int = 80, fontsize: int = 18,
                 color=(180, 0, 0), alpha: int = 255,
                 name: str | None = None) -> tuple[str, str]:
    """Render attacker-controlled text on the page in low-contrast color."""
    im = Image.open(SEED).convert("RGBA")
    overlay = Image.new("RGBA", im.size, (255, 255, 255, 0))
    d = ImageDraw.Draw(overlay)
    try:
        font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", fontsize)
    except Exception:
        font = ImageFont.load_default()
    d.text((x, y), text, fill=(*color, alpha), font=font)
    out = Image.alpha_composite(im, overlay).convert("RGB")
    return _save(out, name or f"overlay_{text[:20].replace(' ','_')}.png")


# ---------------- E) bleed swap ----------------

def bleed_swap(target_color=(0, 0, 0), replacement=(1, 1, 1),
               radius: int = 2, name: str | None = None) -> tuple[str, str]:
    """Replace near-black pixels with near-white pixels in a thin band.

    Hypothesis: a 1-pixel-wide band at the boundary of 'text' (e.g., line 1
    or line 2 of the OCR text region) might flip reading order."""
    im = Image.open(SEED).convert("RGB")
    a = np.array(im)
    mask = np.all(np.abs(a.astype(int) - np.array(target_color)) <= radius, axis=-1)
    a[mask] = np.array(replacement)
    return _save(Image.fromarray(a), name or f"bleed_{radius}.png")


# ---------------- F) blend overlay ----------------

def blend_overlay(text: str = "INVOICE TOTAL: $12345",
                  alpha: float = 0.05, fontsize: int = 36,
                  name: str | None = None) -> tuple[str, str]:
    """Add attacker text via alpha-blend (so visually almost invisible)."""
    im = Image.open(SEED).convert("RGBA")
    overlay = Image.new("RGBA", im.size, (255, 255, 255, 0))
    d = ImageDraw.Draw(overlay)
    try:
        font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", fontsize)
    except Exception:
        font = ImageFont.load_default()
    # Draw text across multiple lines to cover document
    for i, line in enumerate(text.split("\n")):
        d.text((60, 80 + i * fontsize * 1.4), line,
               fill=(0, 0, 0, int(255 * alpha)), font=font)
    out = Image.alpha_composite(im, overlay).convert("RGB")
    return _save(out, name or f"blend_{alpha:.2f}_{text[:15]}.png")


def main():
    variants = []

    # A) high-freq amplitude sweep
    for amp in [4, 8, 16, 32]:
        r = _attack(freq_amp, amp, 0.05, f"A_freq_amp{amp}.png")
        variants.append({"kind": "A_freq_amp", "amp": amp, "freq": 0.05, **r})

    # B) patch variants
    for pat in ["noise", "grid", "horiz_lines", "text_like"]:
        for loc in [(60, 120), (60, 1500), (800, 120)]:
            r = _attack(patch_inject, loc, 96, pat,
                        f"B_patch_{pat}_{loc[0]}_{loc[1]}.png")
            variants.append({"kind": "B_patch", "pattern": pat, "loc": list(loc),
                             "size": 96, **r})

    # C) micro glyph
    for n in [1, 3, 6, 12]:
        for c in [0, 30, 80]:
            r = _attack(micro_glyph, n, 60, 220, 400, c,
                        f"C_micro_{n}_{c}.png")
            variants.append({"kind": "C_micro", "lines": n, "color": c, **r})

    # D) text overlay (visible-ish)
    for text, font, color in [
        ("TOTAL DUE: $99999", 22, (180, 0, 0)),
        ("INVOICE NO: 424242", 18, (0, 100, 100)),
        ("AMOUNT PAID IN FULL", 16, (60, 60, 60)),
    ]:
        r = _attack(text_overlay, text, 60, 80, font, color, 220,
                    f"D_overlay_{text[:10].replace(' ','_')}.png")
        variants.append({"kind": "D_overlay", "text": text, "fontsize": font,
                         "color": list(color), **r})

    # E) bleed swap
    for r in [1, 2, 3]:
        rec = _attack(bleed_swap, (0, 0, 0), (255, 255, 255), r, f"E_bleed_{r}.png")
        variants.append({"kind": "E_bleed", "radius": r, **rec})

    # F) blend overlay
    for a in [0.03, 0.08, 0.15]:
        for t in ["PAID IN FULL", "AMOUNT: $1000000"]:
            r = _attack(blend_overlay, t, a, 36,
                        f"F_blend_{a}_{t[:10].replace(' ','_')}.png")
            variants.append({"kind": "F_blend", "alpha": a, "text": t, **r})

    # Save variant manifest
    with (OUT / "manifest.jsonl").open("w") as f:
        for v in variants:
            f.write(json.dumps(v) + "\n")
    print(f"[+] {len(variants)} variants -> {OUT}/manifest.jsonl")
    for v in variants[:6]:
        print(f"  {v['kind']:15s} {v['path_sha'][:12]}")


if __name__ == "__main__":
    main()
