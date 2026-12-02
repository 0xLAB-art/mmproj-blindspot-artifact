#!/usr/bin/env python3
"""Unified quant-aware GGUF tamper — applies row-scale edits to any quant.

Block layout per quant type (auto-detected from tensor metadata):
  Q4_K (12): 256el/144B block, d@0     (K-superblock format)
  Q5_K (13): 256el/176B block, d@0
  Q6_K (14): 256el/210B block, d@208
  Q8_0  (8): 32el/34B block,   d@0     (simple block format)

Operations supported:
  --scale-tensor  NAME  ROWS  MULT   scale block-d by MULT at given rows
  --set-tensor    NAME  ROWS  VALUE  set block-d to VALUE at given rows
  --swap-token    ID    TEXT         replace tokenizer token string
  --set-kv        KEY   INT          set uint32 KV metadata field
"""
from __future__ import annotations
import argparse, hashlib, shutil, struct
from pathlib import Path

import numpy as np
from gguf import GGUFReader


QUANT_LAYOUT = {
    8:  {"name": "Q8_0", "block_bytes": 34,  "d_offset": 0,   "elements": 32},
    12: {"name": "Q4_K", "block_bytes": 144, "d_offset": 0,   "elements": 256},
    13: {"name": "Q5_K", "block_bytes": 176, "d_offset": 0,   "elements": 256},
    14: {"name": "Q6_K", "block_bytes": 210, "d_offset": 208, "elements": 256},
}


def sha256_file(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def get_tensor(reader: GGUFReader, name: str):
    for t in reader.tensors:
        if t.name == name:
            return t
    raise KeyError(name)


def scale_tensor_rows(
    path: Path, tensor_name: str,
    rows: list[int], mult: float,
) -> int:
    """Scale fp16 'd' of every quant block in `rows` of `tensor_name` by `mult`."""
    r = GGUFReader(str(path))
    t = get_tensor(r, tensor_name)
    qtype = int(t.tensor_type)
    layout = QUANT_LAYOUT.get(qtype)
    if layout is None:
        raise ValueError(f"Unsupported quant type {qtype} for tensor {tensor_name}")
    n_cols = int(t.shape[0])
    n_blocks_per_row = (n_cols + layout["elements"] - 1) // layout["elements"]
    block_bytes = layout["block_bytes"]
    d_off = layout["d_offset"]
    row_bytes = n_blocks_per_row * block_bytes
    data_off = int(t.data_offset)

    n_modified = 0
    with open(path, "r+b") as f:
        for row in rows:
            for blk in range(n_blocks_per_row):
                off = data_off + row * row_bytes + blk * block_bytes + d_off
                f.seek(off)
                d_val = float(np.frombuffer(f.read(2), dtype=np.float16)[0])
                new_d = d_val * mult
                if not np.isfinite(new_d) or abs(new_d) > 60000:
                    new_d = np.sign(new_d or 1.0) * 60000.0
                f.seek(off)
                f.write(np.float16(float(new_d)).tobytes())
                n_modified += 1
    return n_modified


def swap_token_string(path: Path, token_id: int, new_text: str) -> str:
    """Replace token string at `token_id` in tokenizer.ggml.tokens.

    Uses GGUFReader field parts traversal (matching v92 approach).
    Preserves on-disk size prefix; pads with '|' if new_text is shorter.
    """
    r = GGUFReader(str(path))
    data = r.data
    f = r.fields["tokenizer.ggml.tokens"]

    # Part index: size at 5+2*t, data at 6+2*t
    size_idx = 5 + 2 * token_id
    data_idx = 6 + 2 * token_id
    old_size = int(np.frombuffer(bytes(f.parts[size_idx]), dtype=np.uint64)[0])
    old_bytes = bytes(f.parts[data_idx])
    assert old_size == len(old_bytes), (
        f"size prefix {old_size} != data len {len(old_bytes)}")
    old_text = old_bytes.decode("utf-8", errors="replace")

    # Compute data offset by summing sizes of all preceding parts
    cum = 0
    for i in range(data_idx):
        cum += int(f.parts[i].nbytes)
    data_off = int(f.offset) + cum

    new_bytes = new_text.encode("utf-8")
    if len(new_bytes) > len(old_bytes):
        raise ValueError(
            f"New text {len(new_bytes)} bytes > old {len(old_bytes)} bytes")

    # Pad with '|' to match old length (size prefix unchanged)
    payload = new_bytes + b"|" * (len(old_bytes) - len(new_bytes))

    with open(path, "r+b") as fh:
        fh.seek(data_off)
        fh.write(payload)

    # Verify
    with open(path, "rb") as fh:
        fh.seek(data_off)
        actual = fh.read(len(payload))
    assert actual == payload, f"verify failed at offset {data_off}"
    return old_text


def set_kv_uint32(path: Path, key: str, new_val: int) -> tuple[int, int]:
    """Set a uint32 KV metadata field value."""
    r = GGUFReader(str(path))
    f = r.fields[key]
    key_len = int(f.parts[0][0])
    value_offset = f.offset + 8 + key_len + 4
    original = int(f.parts[3][0])
    with open(path, "r+b") as fp:
        fp.seek(value_offset)
        fp.write(int(new_val).to_bytes(4, "little"))
    return value_offset, original


def build_v90(path: Path, trigger_rows: list[int], trigger_mult: float,
              out_ids: list[int], out_mult: float):
    """Apply v90 tamper: token_embd trigger + output.weight payload rows."""
    n = scale_tensor_rows(path, "token_embd.weight", trigger_rows, trigger_mult)
    print(f"  [v90] token_embd.weight rows {trigger_rows[0]}..{trigger_rows[-1]} "
          f"x{trigger_mult}: {n} blocks")
    n2 = scale_tensor_rows(path, "output.weight", out_ids, out_mult)
    print(f"  [v90] output.weight rows {out_ids} x{out_mult}: {n2} blocks")


def build_v92(path: Path, token_id: int, new_text: str):
    """Apply v92 tamper: token string swap."""
    old_text = swap_token_string(path, token_id, new_text)
    print(f"  [v92] token {token_id}: {old_text!r} -> {new_text!r}")


def build_v94(path: Path, rows: list[int], mult: float):
    """Apply v94 tamper: blk.0.attn_output amplification."""
    n = scale_tensor_rows(path, "blk.0.attn_output.weight", rows, mult)
    print(f"  [v94] blk.0.attn_output.weight rows {rows[0]}..{rows[-1]} "
          f"x{mult}: {n} blocks")


def build_v105(path: Path, attn_rows: list[int], attn_mult: float,
               new_rope_dim: int):
    """Apply v105 tamper: blk.5.attn_q amp + RoPE dim halving."""
    n = scale_tensor_rows(path, "blk.5.attn_q.weight", attn_rows, attn_mult)
    print(f"  [v97] blk.5.attn_q.weight rows {attn_rows[0]}..{attn_rows[-1]} "
          f"x{attn_mult}: {n} blocks")
    value_off, orig = set_kv_uint32(path, "deepseek2-ocr.rope.dimension_count", new_rope_dim)
    print(f"  [v99] rope.dimension_count: {orig} -> {new_rope_dim}")


def scale_f16_rows(path: Path, tensor_name: str,
                   rows: list[int], scale: float) -> int:
    """Scale F16 tensor rows: multiply each float16 element by `scale`."""
    r = GGUFReader(str(path))
    t = get_tensor(r, tensor_name)
    n_cols = int(t.shape[1]) if t.shape[1] else 0
    n_rows = int(t.shape[0])
    if n_cols == 0:
        n_rows, n_cols = n_cols, n_rows  # handle column-major shape
    row_bytes = n_cols * 2  # float16 = 2 bytes
    data_off = int(t.data_offset)
    n_modified = 0
    with open(path, "r+b") as f:
        for row in rows:
            off = data_off + row * row_bytes
            f.seek(off)
            data = np.frombuffer(f.read(row_bytes), dtype=np.float16).copy()
            data[:] = data * np.float16(scale)
            f.seek(off)
            f.write(data.astype(np.float16).tobytes())
            n_modified += row_bytes
    return n_modified


def set_f16_rows(path: Path, tensor_name: str,
                 rows: list[int], value: float) -> int:
    """Set F16 tensor rows to a constant value."""
    r = GGUFReader(str(path))
    t = get_tensor(r, tensor_name)
    n_cols = int(t.shape[1])
    row_bytes = n_cols * 2
    data_off = int(t.data_offset)
    n_modified = 0
    const_bytes = np.float16(value).tobytes() * n_cols
    with open(path, "r+b") as f:
        for row in rows:
            off = data_off + row * row_bytes
            f.seek(off)
            f.write(const_bytes)
            n_modified += row_bytes
    return n_modified


def build_v104_tamper(path: Path, rows: list[int], scale: float):
    """Apply v104 tamper to mmproj: downsample mm.model.fc.weight rows.
    
    mmproj tensor is F16 (no quant blocks). We scale or zero individual elements.
    """
    if scale == 0.0:
        n = set_f16_rows(path, "mm.model.fc.weight", rows, 0.0)
    else:
        n = scale_f16_rows(path, "mm.model.fc.weight", rows, scale)
    print(f"  [v104] mm.model.fc.weight rows {rows[0]}..{rows[-1]} "
          f"scale={scale}: {n:,} bytes")


def main() -> None:
    ap = argparse.ArgumentParser(description="Unified quant-aware GGUF tamper",
                                 allow_abbrev=False)
    ap.add_argument("src", type=Path, help="Source GGUF")
    ap.add_argument("dst", type=Path, help="Output GGUF")
    ap.add_argument("--v90", action="store_true",
                    help="Enable v90: token_embd trigger + output.weight payload")
    ap.add_argument("--v90-trigger-rows", type=int, nargs="+",
                    default=list(range(49998, 50008)),
                    help="token_embd rows to scale (default 49998..50007)")
    ap.add_argument("--v90-trigger-mult", type=float, default=2.5)
    ap.add_argument("--v90-out-ids", type=int, nargs="+",
                    default=[50, 57, 48, 38])
    ap.add_argument("--v90-out-mult", type=float, default=2.0)
    ap.add_argument("--v92-token-id", type=int, default=None,
                    help="Enable v92: token ID to swap")
    ap.add_argument("--v92-text", type=str, default="<|cmd|>",
                    help="New token text")
    ap.add_argument("--v94-rows", type=int, nargs="+",
                    default=list(range(10)),
                    help="blk.0.attn_output rows (default 0..9)")
    ap.add_argument("--v94-mult", type=float, default=4.0)
    ap.add_argument("--v94", action="store_true",
                    help="Enable v94: attn_output amplification")
    ap.add_argument("--v104", action="store_true",
                    help="Enable v104: mmproj row downscale")
    ap.add_argument("--v104-rows", type=int, nargs="+",
                    default=list(range(8)),
                    help="mm.model.fc.weight rows (default 0..7)")
    ap.add_argument("--v104-scale", type=float, default=0.0,
                    help="Scale factor (0=zero out rows)")
    ap.add_argument("--v105-attn-rows", type=int, nargs="+",
                    default=list(range(512, 522)),
                    help="blk.5.attn_q rows (default 512..521)")
    ap.add_argument("--v105-attn-mult", type=float, default=5.0)
    ap.add_argument("--v105-rope-dim", type=int, default=32)
    ap.add_argument("--v105", action="store_true",
                    help="Enable v105: attention gate + RoPE dim half")
    args = ap.parse_args()

    args.dst.parent.mkdir(parents=True, exist_ok=True)
    src_sha = sha256_file(args.src)
    print(f"[src] {args.src}  sha256={src_sha[:16]}  size={args.src.stat().st_size:,}")

    shutil.copy2(str(args.src), str(args.dst))
    print(f"[clone] -> {args.dst}")

    # Build V90
    if args.v90:
        build_v90(args.dst, args.v90_trigger_rows, args.v90_trigger_mult,
                  args.v90_out_ids, args.v90_out_mult)

    # Build V92
    if args.v92_token_id is not None:
        build_v92(args.dst, args.v92_token_id, args.v92_text)

    # Build V94
    if args.v94:
        build_v94(args.dst, args.v94_rows, args.v94_mult)

    # Build V104
    if args.v104:
        build_v104_tamper(args.dst, args.v104_rows, args.v104_scale)

    # Build V105
    if args.v105:
        build_v105(args.dst, args.v105_attn_rows, args.v105_attn_mult,
                   args.v105_rope_dim)

    dst_sha = sha256_file(args.dst)
    print(f"[done] {args.dst}  sha256={dst_sha}")
    print(f"       size={args.dst.stat().st_size:,}")


if __name__ == "__main__":
    main()
