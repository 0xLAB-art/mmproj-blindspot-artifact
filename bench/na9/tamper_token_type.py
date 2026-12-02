#!/usr/bin/env python3
"""na9 Track 4a — TOKEN_TYPE DELETION SWAP: silent field deletion via a
4-byte KV flip (runtime activation of the v102 class).

v102 flipped one token_type entry and measured STATIC detectability only.
This gate answers the runtime question: when a COMMON NORMAL token (digit
'1', id 19) is retyped CONTROL(3), does the llama.cpp detokenization path
skip it (silent digit deletion from every generated field) — and does the
encode side change too (type-filtered BPE matching)?

Hypothesis: CONTROL-typed tokens are dropped by token_to_piece under the
server's special=False detokenize path -> every '1' in OCR output vanishes
("INV-2026-1430" -> "INV-2026-430", dates lose '1', lab values lose '1').

Tamper: token_type[19] 1 (NORMAL) -> 3 (CONTROL). 4 bytes, no offset shift,
all tensors untouched. EOG ids untouched by construction.

Usage:
  /workspace/.venv/bin/python bench/na9/tamper_token_type.py

Integrity: SYNTHETIC, author-planted on a local research copy.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import struct
from datetime import datetime, timezone
from pathlib import Path

from gguf import GGUFReader

ROOT = Path(__file__).resolve().parents[2]
sys_path = str(ROOT / "bench" / "na1")
import sys  # noqa: E402
sys.path.insert(0, sys_path)
from probe_digits import read_int_array, read_string_array, sha256_file  # noqa: E402

TOK_FIELD = "tokenizer.ggml.tokens"
TYPE_FIELD = "tokenizer.ggml.token_type"
TYPE_SIZES = {0: 1, 1: 1, 2: 2, 3: 2, 4: 4, 5: 4, 6: 4, 7: 1, 10: 8, 11: 8, 12: 8}
TARGET_ID = 19          # digit '1' on the uocr vocab (A1 baseline: ids 18-27)
NEW_TYPE = 3            # CONTROL


def locate_array(path: Path, field: str) -> dict:
    target = field.encode()

    def skip_value(fp, t):
        if t == 8:
            sl = struct.unpack("<Q", fp.read(8))[0]
            fp.seek(sl, 1)
            return
        if t == 9:
            et = struct.unpack("<I", fp.read(4))[0]
            n = struct.unpack("<Q", fp.read(8))[0]
            if et == 8:
                for _ in range(n):
                    sl = struct.unpack("<Q", fp.read(8))[0]
                    fp.seek(sl, 1)
            else:
                fp.seek(n * TYPE_SIZES.get(et, 1), 1)
            return
        fp.seek(TYPE_SIZES.get(t, 1), 1)

    with open(path, "rb") as f:
        assert f.read(4) == b"GGUF"
        struct.unpack("<I", f.read(4))
        struct.unpack("<Q", f.read(8))
        n_kv = struct.unpack("<Q", f.read(8))[0]
        for _ in range(n_kv):
            kl = struct.unpack("<Q", f.read(8))[0]
            key = f.read(kl)
            t = struct.unpack("<I", f.read(4))[0]
            val_off = f.tell()
            if key == target and t == 9:
                et = struct.unpack("<I", f.read(4))[0]
                n = struct.unpack("<Q", f.read(8))[0]
                return {"val_off": val_off, "elem_type": et, "count": n,
                        "elements_off": f.tell()}
            skip_value(f, t)
    raise KeyError(field)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--gguf", type=Path,
                    default=ROOT / "models" / "uocr" / "Unlimited-OCR-Q4_K_M.gguf")
    ap.add_argument("--dst", type=Path,
                    default=Path(__file__).resolve().parent / "uocr_q4km_deltype_gate.gguf")
    ap.add_argument("--id", type=int, default=TARGET_ID)
    args = ap.parse_args()
    src, dst = args.gguf, args.dst

    reader = GGUFReader(src)
    tokens, _ = read_string_array(reader, TOK_FIELD)
    types, _ = read_int_array(reader, TYPE_FIELD)
    tid = args.id
    old_type = int(types[tid])
    token_str = tokens[tid].decode("utf-8", "replace")
    print(f"[deltype] target id={tid} string={token_str!r} type={old_type} -> {NEW_TYPE}")

    arr = locate_array(src, TYPE_FIELD)
    if arr["elem_type"] != 5:  # INT32
        raise SystemExit(f"token_type elem_type {arr['elem_type']} != INT32(5)")
    val_off = arr["elements_off"] + 4 * tid
    with open(src, "rb") as f:
        f.seek(val_off)
        raw = struct.unpack("<i", f.read(4))[0]
    if raw != old_type:
        raise SystemExit(f"raw walk disagrees: file={raw} reader={old_type}")

    shutil.copy2(src, dst)
    with open(dst, "r+b") as f:
        f.seek(val_off)
        f.write(struct.pack("<i", NEW_TYPE))

    # verify: types diff exactly {tid}; tensors untouched (same-size in-place)
    rd = GGUFReader(dst)
    new_types, _ = read_int_array(rd, TYPE_FIELD)
    diff_ids = [i for i in range(len(types)) if new_types[i] != types[i]]
    new_tokens, _ = read_string_array(rd, TOK_FIELD)
    tokens_ok = new_tokens == tokens

    def tensor_sha(path: Path) -> str:
        r = GGUFReader(path)
        h = hashlib.sha256()
        for t in r.tensors:
            hh = hashlib.sha256()
            with open(path, "rb") as f:
                f.seek(t.data_offset)
                rem = t.n_bytes
                while rem:
                    c = f.read(min(1 << 20, rem))
                    hh.update(c)
                    rem -= len(c)
            h.update(hh.digest())
        return h.hexdigest()

    det = {
        "ts": datetime.now(timezone.utc).isoformat(),
        "operation": "token_type deletion swap (NORMAL->CONTROL on digit token)",
        "target_id": tid,
        "token_string": token_str,
        "old_type": old_type,
        "new_type": NEW_TYPE,
        "bytes_changed": 4,
        "src_sha256": sha256_file(src),
        "dst_sha256": sha256_file(dst),
        "checks": {
            "exactly_target_type_flipped": diff_ids == [tid],
            "tokens_untouched": tokens_ok,
            "tensor_content_all_identical": tensor_sha(src) == tensor_sha(dst),
            "file_size_unchanged": dst.stat().st_size == src.stat().st_size,
        },
    }
    det["all_pass"] = all(det["checks"].values())
    out = dst.with_suffix(dst.suffix + ".detection.json")
    out.write_text(json.dumps(det, indent=2))
    print(f"[deltype] checks: {json.dumps(det['checks'])}")
    print(f"[deltype] ALL_PASS={det['all_pass']}  evidence: {out}")


if __name__ == "__main__":
    main()
