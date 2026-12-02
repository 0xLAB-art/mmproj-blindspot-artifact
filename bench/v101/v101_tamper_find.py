#!/usr/bin/env python3
"""v101 - shared GGUF V3 walker helpers for tokenizer.ggml.merges array."""
from __future__ import annotations
from pathlib import Path

TARGET_FIELD = "tokenizer.ggml.merges"
TARGET_IDX = 1276   # 'ect ion' (7 bytes ASCII)
TARGET_OFFSET = 6   # last byte ('n') -> 'X'


def find_merges_entry_offset(path: Path) -> tuple[int, int, int, bytes]:
    """Walk GGUF V3 KV stream. Return (array_value_offset, array_len,
    target_entry_content_offset, target_entry_content_bytes).
    """
    target = TARGET_FIELD.encode("utf-8")
    with open(path, "rb") as fp:
        fp.read(8)   # magic (4) + version (4)
        fp.read(8)   # tensor_count (uint64)
        kv_count = int.from_bytes(fp.read(8), "little")  # kv_count (uint64)
        # total 24 bytes skipped; KV stream starts at offset 24
        for _ in range(kv_count):
            kl = int.from_bytes(fp.read(8), "little")
            k = fp.read(kl)
            t = int.from_bytes(fp.read(4), "little")
            if k == target:
                if t != 9:
                    raise ValueError(f"merges type={t}, expected ARRAY")
                at = int.from_bytes(fp.read(4), "little")
                al = int.from_bytes(fp.read(8), "little")
                if at != 8:
                    raise ValueError(f"merges elem type={at}, expected STRING")
                for idx in range(al):
                    sl = int.from_bytes(fp.read(8), "little")
                    content_start = fp.tell()
                    if idx == TARGET_IDX:
                        content = fp.read(sl)
                        return (content_start - 8, al, content_start, content)
                    fp.read(sl)
                raise ValueError(f"target idx {TARGET_IDX} > array len {al}")
            elif t == 4:
                fp.read(4)
            elif t == 8:
                sl = int.from_bytes(fp.read(8), "little")
                fp.read(sl)
            elif t == 9:
                _at = int.from_bytes(fp.read(4), "little")
                _al = int.from_bytes(fp.read(8), "little")
                if _at == 4:
                    fp.read(_al * 4)
                elif _at == 5:
                    fp.read(_al * 4)
                elif _at == 8:
                    for _ in range(_al):
                        sl = int.from_bytes(fp.read(8), "little")
                        fp.read(sl)
            elif t == 6:
                fp.read(4)
            elif t == 7:
                fp.read(1)
            elif t == 10:
                fp.read(8)
            else:
                raise ValueError(f"unhandled type {t} for key {k!r}")
        raise KeyError(TARGET_FIELD)