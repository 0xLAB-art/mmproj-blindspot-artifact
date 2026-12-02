"""v102 - shared GGUF V3 walker helpers for tokenizer.ggml.token_type array."""
from __future__ import annotations
from pathlib import Path

TARGET_FIELD = "tokenizer.ggml.token_type"
TARGET_IDX = 129277  # token_type value 5 (normal) -> 3 (control flip)


def find_token_type_value_offset(path: Path) -> tuple[int, int, int, int]:
    """Walk GGUF V3 KV stream. Return (array_value_offset, array_len,
    target_value_offset, target_value_int)."""
    target = TARGET_FIELD.encode("utf-8")
    with open(path, "rb") as fp:
        fp.read(8)   # magic (4) + version (4)
        fp.read(8)   # tensor_count (uint64)
        kv_count = int.from_bytes(fp.read(8), "little")  # kv_count (uint64)
        for _ in range(kv_count):
            kl = int.from_bytes(fp.read(8), "little")
            k = fp.read(kl)
            t = int.from_bytes(fp.read(4), "little")
            if k == target:
                if t != 9:
                    raise ValueError(f"token_type type={t}, expected ARRAY")
                at = int.from_bytes(fp.read(4), "little")
                al = int.from_bytes(fp.read(8), "little")
                if at != 5:
                    raise ValueError(f"token_type elem type={at}, expected INT32")
                arr_start = fp.tell() - 12
                for idx in range(al):
                    val = int.from_bytes(fp.read(4), "little")
                    if idx == TARGET_IDX:
                        return (arr_start, al, fp.tell() - 4, val)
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
