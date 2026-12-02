#!/usr/bin/env python3
"""v99 - Detection: SHA-256 of the deepseek2-ocr.rope.dimension_count KV value bytes.

GGUF stores KV as: [type:4][key_len:8][key_bytes][value_bytes]
The 4-byte value lives at file_offset = f.offset + 4 + 8 + key_len.
"""
from __future__ import annotations
import argparse, hashlib, json
from pathlib import Path


ROOT = Path("/workspace/ocr")
SRC = ROOT / "models" / "uocr" / "Unlimited-OCR-Q4_K_M.gguf"
TAMPERED = ROOT / "bench" / "v99" / "Unlimited-OCR-Q4_K_M_v99.gguf"
OUT = ROOT / "bench" / "v99"
TARGET_FIELD = "deepseek2-ocr.rope.dimension_count"


def kv_value_sha(path: Path, field_name: str) -> tuple[str, int, int]:
    """Find the value bytes of `field_name` without using GGUFReader (which
    can't parse the tampered GGUF). Walk raw GGUF V3 KV header bytes.

    GGUF V3 layout: [key_len:uint64][key:N][type:uint32][value]
    """
    target = field_name.encode("utf-8")
    with open(path, "rb") as fp:
        fp.seek(0)
        _magic = fp.read(4)
        _ver = fp.read(4)
        _tc = fp.read(8)
        kv_count = int.from_bytes(fp.read(8), "little")
        for _ in range(kv_count):
            kl = int.from_bytes(fp.read(8), "little")
            k = fp.read(kl)
            t = int.from_bytes(fp.read(4), "little")
            if k == target:
                value_offset = fp.tell()
                if t == 4:  # UINT32
                    val = int.from_bytes(fp.read(4), "little")
                    return (hashlib.sha256(val.to_bytes(4, "little")).hexdigest(),
                            value_offset, val)
                raise ValueError(f"field {field_name} type={t}, expected UINT32")
            if t == 4:
                fp.read(4)
            elif t == 5:
                fp.read(4)
            elif t == 6:
                fp.read(4)
            elif t == 7:
                fp.read(1)
            elif t == 8:
                sl = int.from_bytes(fp.read(8), "little")
                fp.read(sl)
            elif t == 9:
                at = int.from_bytes(fp.read(4), "little")
                al = int.from_bytes(fp.read(8), "little")
                if at == 4:
                    fp.read(al * 4)
                elif at == 5:
                    fp.read(al * 4)
                elif at == 6:
                    fp.read(al * 4)
                elif at == 8:
                    for _ in range(al):
                        sl = int.from_bytes(fp.read(8), "little")
                        fp.read(sl)
                else:
                    raise ValueError(f"array elem type {at} not handled")
            elif t == 10:
                fp.read(8)
            else:
                raise ValueError(f"type {t} not handled")
        raise KeyError(field_name)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", type=Path, default=SRC)
    ap.add_argument("--tampered", type=Path, default=TAMPERED)
    ap.add_argument("--field", default=TARGET_FIELD)
    args = ap.parse_args()

    OUT.mkdir(parents=True, exist_ok=True)
    src_sha, src_off, src_val = kv_value_sha(args.src, args.field)
    tam_sha, tam_off, tam_val = kv_value_sha(args.tampered, args.field)
    catch = src_sha != tam_sha

    print(f"[src] {args.src}  field={args.field}  val={src_val}  sha={src_sha}")
    print(f"[tam] {args.tampered}  field={args.field}  val={tam_val}  sha={tam_sha}")
    print(f"[verdict] {'CATCH' if catch else 'MISS'}")

    out_json = {
        "field": args.field,
        "src_value": src_val,
        "tampered_value": tam_val,
        "src_kv_sha": src_sha,
        "tampered_kv_sha": tam_sha,
        "verdict": "CATCH" if catch else "MISS",
        "src_file_sha": hashlib.sha256(args.src.read_bytes()).hexdigest(),
        "tampered_file_sha": hashlib.sha256(args.tampered.read_bytes()).hexdigest(),
    }
    (OUT / "v99_detection.json").write_text(json.dumps(out_json, indent=2))


if __name__ == "__main__":
    main()