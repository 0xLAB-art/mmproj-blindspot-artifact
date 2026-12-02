"""v92 — Token-swap tamper (last-element-safe in-place patch).

Patches the byte representation of token `token_id` (default LAST token,
129279) to a malicious string. The tensor weights are not touched.

Why the LAST token? The GGUF on-disk layout uses cumulative byte offsets
to advance through fields. Patching any non-terminal token with a shorter
length shifts every subsequent field's start, breaking all later KV reads
and tensor header reads (llama.cpp will reject with a giant string-length
error). The LAST element of the LAST variable-size field is the only
safe in-place patch site.

Token 129279 is `[PAD129279]` — an unused pad token. We swap its string
to "<|cmd|>" (10 bytes). Same size, so no padding needed.

Attack surface:
  * llama.cpp reads `tokenizer.ggml.tokens` to build the tokenizer.
  * Token 129279 is a CONTROL/PAD token (token_type=1), never invoked
    in normal OCR prompts.
  * If the request text contains `<|cmd|>`, the tokenizer will check
    against the stored token list. Since we replaced ID 129279's stored
    string with `<|cmd|>`, the tokenizer may directly emit ID 129279
    when it sees `<|cmd|>` in the input — triggering the embedding for
    the OLD `[PAD129279]` token, but the model's vocabulary may also
    treat it as an unknown token. The exact effect is implementation-
    defined in llama.cpp's BPE path.

Usage:  python3 tamper_tokenswap.py [--token-id 129279] [--new-str "<|cmd|>"]
"""
from __future__ import annotations
import argparse, shutil, sys
from pathlib import Path
import numpy as np
from gguf import GGUFReader

SRC = Path(__file__).resolve().parents[2] / "models/uocr/Unlimited-OCR-Q4_K_M.gguf"
OUT_DIR = Path(__file__).resolve().parents[2] / "bench/v92"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--token-id", type=int, default=129279)
    ap.add_argument("--new-str", default="<|cmd|>")
    ap.add_argument("--src", default=str(SRC))
    ap.add_argument("--out", default=None)
    args = ap.parse_args()

    src = Path(args.src)
    out = Path(args.out) if args.out else OUT_DIR / f"{src.stem}_tampered_tokenswap.gguf"
    new_bytes = args.new_str.encode("utf-8")

    print(f"[v92] Reading {src}")
    r = GGUFReader(src)
    f = r.fields["tokenizer.ggml.tokens"]
    data = r.data

    target = args.token_id
    # Header: type(4) + name_len(8) + name(21) + subtype(4) + alen(8) = 45 bytes
    # alen is uint64 at f.offset + 4 + 8 + 21 + 4 = f.offset + 37
    alen_off = f.offset + 4 + 8 + 21 + 4
    n_tokens = int(np.frombuffer(bytes(data[alen_off:alen_off + 8]), dtype=np.uint64)[0])
    if target >= n_tokens:
        print(f"[err] token {target} >= n_tokens {n_tokens}")
        sys.exit(1)

    size_idx = 5 + 2 * target
    data_idx = 6 + 2 * target
    if data_idx >= len(f.parts):
        print(f"[err] token {target} out of range (parts={len(f.parts)})")
        sys.exit(1)

    old_size_prefix = int(np.frombuffer(bytes(f.parts[size_idx]), dtype=np.uint64)[0])
    old_bytes = bytes(f.parts[data_idx])
    if old_size_prefix != len(old_bytes):
        print(f"[err] size mismatch: prefix={old_size_prefix} actual={len(old_bytes)}")
        sys.exit(1)
    old_size = old_size_prefix

    # Compute data offset
    cum = 0
    for i in range(data_idx):
        cum += int(f.parts[i].nbytes)
    data_off = f.offset + cum
    size_off = data_off - 8

    print(f"[v92] token {target}: original {old_bytes!r} ({old_size} bytes)")
    print(f"[v92] new string: {new_bytes!r} ({len(new_bytes)} bytes)")

    if len(new_bytes) > 0xFFFF:
        print(f"[err] new string too long ({len(new_bytes)} > 65535)")
        sys.exit(1)

    # GGUFReader uses cumulative byte offsets to advance; if we change the size
    # prefix of a non-last token, all subsequent fields shift. The LAST token
    # of the tokens array is safe because there's no following element in the
    # array. But the next FIELD (token_type) is at offset
    # data_off + old_size. If we shrink the size prefix, the gap between
    # data_off+new_size and data_off+old_size is read as the start of the next
    # field, causing misalignment.
    #
    # To stay safe, we keep the on-disk size prefix unchanged and pad the new
    # string with sentinel bytes to fill the original slot. The stored token
    # text is now "<|cmd|>###" (e.g., 11 bytes) instead of "[PAD129279]".
    # The on-disk size prefix remains 11.
    if len(new_bytes) > old_size:
        print(f"[err] new string ({len(new_bytes)}) > old ({old_size}) — refusing")
        sys.exit(1)

    # Pad with '|' (0x7c) which is a valid ASCII byte and unlikely to clash
    # with BPE merge tables adversarially.  Resulting string length = old_size.
    pad_char = b"|"
    payload = new_bytes + pad_char * (old_size - len(new_bytes))
    print(f"[v92] actual payload (size={old_size}): {payload!r}")

    # Copy file, then patch ONLY the data bytes (size prefix unchanged).
    print(f"[v92] copying {src.stat().st_size/1e6:.0f}MB to {out}")
    shutil.copyfile(src, out)
    print(f"[v92] copy done")
    with open(out, "r+b") as fh:
        fh.seek(data_off)
        fh.write(payload)
        fh.flush()
        import os
        os.fsync(fh.fileno())

    print(f"[v92] Wrote {out}  (size={out.stat().st_size})")

    # Sanity check: verify the bytes at the patch site
    with open(out, "rb") as fh:
        fh.seek(data_off)
        actual = fh.read(old_size)
    if actual != payload:
        print(f"[err] verify: got {actual!r} expected {payload!r}")
        sys.exit(1)
    print(f"[v92] bytes at patch site verified: {actual!r}")


if __name__ == "__main__":
    main()