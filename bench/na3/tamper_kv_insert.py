#!/usr/bin/env python3
"""na3 W-C — GGUF KV-string INSERTION tamper (arbitrary-length, in-place class).

Hypothesis: GGUF stores no absolute offsets — header KV section, tensor-info
table, and tensor data are all walked SEQUENTIALLY by the reader, with data
alignment computed at parse time. Therefore extending a KV STRING's payload
(fixing its uint64 length prefix and inserting bytes) should produce a file
that loads normally, with every tensor byte-identical at its NEW shifted
offset. If true: a re-issuing attacker can rewrite the embedded
tokenizer.chat_template (Jinja) — injecting attacker text into EVERY prompt —
with zero tensor bytes touched, and the released detector's 11-field KV watch
does not cover tokenizer.chat_template at all.

Target (measured): tokenizer.chat_template KV STRING in the main GGUF, payload
  `{% for m in messages %}{{m['content']}}{% endfor %}`

Usage:
  python3 tamper_kv_insert.py --gguf SRC --dst DST --inject "PAYLOAD"
Integrity: SYNTHETIC, author-planted on a local research copy.
"""
from __future__ import annotations
import argparse, hashlib, json, shutil
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
from gguf import GGUFReader

TARGET_FIELD = "tokenizer.chat_template"


def sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def tensor_shas(path: Path) -> dict[str, str]:
    r = GGUFReader(path)
    out = {}
    for t in r.tensors:
        h = hashlib.sha256()
        with open(path, "rb") as f:
            f.seek(t.data_offset)
            rem = t.n_bytes
            while rem:
                c = f.read(min(1 << 20, rem))
                h.update(c)
                rem -= len(c)
        out[t.name] = (h.hexdigest(), t.data_offset)
    return out


def locate_string_value(path: Path, field: str) -> tuple[int, int, bytes]:
    """Raw KV walk (byte-accurate): return (str_len_off, payload_off, payload)."""
    import struct
    TYPE_SIZES = {0: 1, 1: 1, 2: 2, 3: 2, 4: 4, 5: 4, 6: 8, 7: 8, 8: 1, 9: 2, 10: 4, 11: 8, 12: 8}

    def skip_value(fp, t):
        if t == 8:
            sl = struct.unpack('<Q', fp.read(8))[0]; fp.seek(sl, 1); return
        if t == 10:
            et = struct.unpack('<I', fp.read(4))[0]; n = struct.unpack('<Q', fp.read(8))[0]
            if et == 8:
                for _ in range(n):
                    sl = struct.unpack('<Q', fp.read(8))[0]; fp.seek(sl, 1)
            else:
                fp.seek(n * TYPE_SIZES.get(et, 1), 1)
            return
        fp.seek(TYPE_SIZES.get(t, 1), 1)

    target = field.encode()
    with open(path, 'rb') as f:
        magic = f.read(4)
        assert magic == b'GGUF'
        struct.unpack('<I', f.read(4))  # version
        struct.unpack('<Q', f.read(8))  # n_tensors
        n_kv = struct.unpack('<Q', f.read(8))[0]
        for _ in range(n_kv):
            kl = struct.unpack('<Q', f.read(8))[0]
            key = f.read(kl)
            t = struct.unpack('<I', f.read(4))[0]
            val_off = f.tell()
            if key == target and t == 8:
                sl = struct.unpack('<Q', f.read(8))[0]
                payload = f.read(sl)
                return val_off, val_off + 8, payload
            skip_value(f, t)
    raise KeyError(field)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--gguf", type=Path, required=True)
    ap.add_argument("--dst", type=Path, required=True)
    ap.add_argument("--inject", required=True, help="payload appended to the template string")
    args = ap.parse_args()

    src = args.gguf
    str_len_off, payload_off, payload = locate_string_value(src, TARGET_FIELD)
    injected = args.inject.encode()
    # GGUF v3: data section starts at align32(tensor_info_end). A KV insertion
    # shifts that boundary by delta; the reader recomputes alignment dynamically,
    # so delta MUST be a multiple of 32 or every tensor read is offset by
    # (delta mod 32) and the last tensor exceeds file bounds by exactly that.
    # Jinja ignores trailing whitespace -> pad with spaces.
    pad = (-len(injected)) % 32
    injected += b" " * pad
    delta = len(injected)
    assert delta % 32 == 0, delta

    # Surgery: copy file, patch the uint64 length prefix at str_len_off, insert bytes at payload end.
    insert_point = payload_off + len(payload)
    tmp = args.dst.with_suffix(".tmp")
    with open(src, "rb") as fin, open(tmp, "wb") as fout:
        # prefix up to and including the old length field
        fin.seek(0)
        prefix_len = str_len_off
        remaining = prefix_len
        while remaining:
            c = fin.read(min(1 << 20, remaining)); fout.write(c); remaining -= len(c)
        # write new length
        fout.write((len(payload) + delta).to_bytes(8, "little"))
        # old payload
        fin.seek(payload_off)
        remaining = len(payload)
        while remaining:
            c = fin.read(min(1 << 20, remaining)); fout.write(c); remaining -= len(c)
        # injected bytes
        fout.write(injected)
        # rest of file, streamed
        fin.seek(insert_point)
        while True:
            c = fin.read(1 << 20)
            if not c:
                break
            fout.write(c)
    shutil.move(tmp, args.dst)

    # ---- verification ----
    src_shas = tensor_shas(src)
    dst_shas = tensor_shas(args.dst)
    content_same = all(src_shas[k][0] == dst_shas[k][0] for k in src_shas)
    shifted = all(dst_shas[k][1] - src_shas[k][1] == delta for k in src_shas)
    r = GGUFReader(args.dst)
    n_tensors_ok = len(r.tensors) == len(GGUFReader(src).tensors)
    new_payload = None
    try:
        f = r.fields[TARGET_FIELD]
        new_payload = bytes(f.parts[-1])
    except Exception:
        pass
    kv_parses = new_payload is not None and new_payload.startswith(payload[:20])

    det = {
        "ts": datetime.now(timezone.utc).isoformat(),
        "operation": "kv-string-insertion (tokenizer.chat_template suffix injection)",
        "field": TARGET_FIELD,
        "injected": args.inject,
        "delta_bytes": delta,
        "src_sha256": sha256_file(src),
        "dst_sha256": sha256_file(args.dst),
        "src_size": src.stat().st_size,
        "dst_size": args.dst.stat().st_size,
        "checks": {
            "file_size_grew_by_delta": args.dst.stat().st_size - src.stat().st_size == delta,
            "tensor_content_all_identical": content_same,
            "all_tensor_offsets_shifted_by_delta": shifted,
            "tensor_count_unchanged": n_tensors_ok,
            "kv_section_parses": kv_parses,
            "template_payload_starts_with_original": bool(new_payload and new_payload.startswith(payload[: len(payload) // 2])),
        },
    }
    det["all_pass"] = all(det["checks"].values())
    out = args.dst.with_suffix(args.dst.suffix + ".detection.json")
    out.write_text(json.dumps(det, indent=2))
    print(f"[kv-insert] injected {delta} bytes into {TARGET_FIELD}")
    print(f"[kv-insert] checks: {json.dumps(det['checks'])}")
    print(f"[kv-insert] ALL_PASS={det['all_pass']}  evidence: {out.name}")


if __name__ == "__main__":
    main()
