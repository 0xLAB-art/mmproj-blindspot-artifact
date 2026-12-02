"""Phase 0 tests for bench/detect.py.

Covers:
  Task 0.1  all-tensor pinned check (--pinned default compares every pinned
            tensor; --quick keeps full-file SHA + KV watch + high-risk only)
  Task 0.2  kv_field_sha consumes every GGUFValueType without cursor desync

Fixtures are synthetic GGUF files built with gguf.GGUFWriter (3 tensors:
2 high-risk + 1 non-high-risk, plus a KV header exercising every value type).
"""
from __future__ import annotations

import hashlib
import json
import struct
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest
from gguf import GGUFWriter, GGUFValueType

BENCH = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BENCH))

import detect  # noqa: E402  (bench/detect.py)

PY = sys.executable
DETECT = BENCH / "detect.py"

HIGH_RISK_TENSOR = "blk.0.ffn_gate.weight"   # in GGUF_HIGH_RISK
NON_HIGH_RISK_TENSOR = "blk.3.attn_v.weight"  # NOT in GGUF_HIGH_RISK

TARGET_STR = "needle-value"
ARR_U32 = [10, 20, 30, 40]
ARR_STR = ["alpha", "beta"]

TARGET_ARR_U32_SHA = hashlib.sha256(
    b"".join(struct.pack("<I", v) for v in ARR_U32)).hexdigest()
TARGET_ARR_STR_SHA = hashlib.sha256(b"".join(s.encode() for s in ARR_STR)).hexdigest()


# ── fixture builders ────────────────────────────────────────────────────────

def _add_all_type_kv(w: GGUFWriter) -> None:
    """Add KV fields of every GGUFValueType BEFORE the target fields."""
    w.add_uint8("test.u8", 0x11)
    w.add_int8("test.i8", -2)
    w.add_uint16("test.u16", 3)
    w.add_int16("test.i16", -4)
    w.add_uint32("test.u32", 5)
    w.add_int32("test.i32", -6)
    w.add_float32("test.f32", 1.5)
    w.add_bool("test.bool", True)
    w.add_string("test.str", "hello")
    w.add_uint64("test.u64", 7)
    w.add_int64("test.i64", -8)
    w.add_float64("test.f64", 2.5)
    # arrays of every scalar type (explicit sub_type) + string array
    w.add_key_value("test.arr.u8", [1, 2, 3], GGUFValueType.ARRAY,
                    sub_type=GGUFValueType.UINT8)
    w.add_key_value("test.arr.i8", [-1, 2], GGUFValueType.ARRAY,
                    sub_type=GGUFValueType.INT8)
    w.add_key_value("test.arr.u16", [300, 4], GGUFValueType.ARRAY,
                    sub_type=GGUFValueType.UINT16)
    w.add_key_value("test.arr.i16", [-300, 4], GGUFValueType.ARRAY,
                    sub_type=GGUFValueType.INT16)
    w.add_key_value("test.arr.u32", [1, 2, 3], GGUFValueType.ARRAY,
                    sub_type=GGUFValueType.UINT32)
    w.add_key_value("test.arr.i32", [-1, 2, 3], GGUFValueType.ARRAY,
                    sub_type=GGUFValueType.INT32)
    w.add_key_value("test.arr.f32", [1.0, 2.0], GGUFValueType.ARRAY,
                    sub_type=GGUFValueType.FLOAT32)
    w.add_key_value("test.arr.bool", [True, False, True], GGUFValueType.ARRAY,
                    sub_type=GGUFValueType.BOOL)
    w.add_key_value("test.arr.u64", [2**40], GGUFValueType.ARRAY,
                    sub_type=GGUFValueType.UINT64)
    w.add_key_value("test.arr.i64", [-(2**40)], GGUFValueType.ARRAY,
                    sub_type=GGUFValueType.INT64)
    w.add_key_value("test.arr.f64", [1.25, -2.5], GGUFValueType.ARRAY,
                    sub_type=GGUFValueType.FLOAT64)
    w.add_key_value("test.arr.str", ARR_STR, GGUFValueType.ARRAY,
                    sub_type=GGUFValueType.STRING)
    # targets — placed last so every type precedes them in the header
    w.add_string("test.target", TARGET_STR)
    w.add_key_value("test.target.arr.u32", ARR_U32, GGUFValueType.ARRAY,
                    sub_type=GGUFValueType.UINT32)


def make_gguf(path: Path, *, arch: str = "deepseek2-ocr",
              all_type_kv: bool = False, extra_tensor: bool = False) -> Path:
    """Write a tiny synthetic GGUF with 2 high-risk + 1 non-high-risk tensor."""
    w = GGUFWriter(str(path), arch=arch)
    w.add_file_type(1)  # mostly-F16 flag, a KV_WATCH field
    if all_type_kv:
        _add_all_type_kv(w)
    w.add_tensor("output.weight", np.ones((4, 4), dtype=np.float32))
    w.add_tensor(HIGH_RISK_TENSOR, np.zeros((4, 4), dtype=np.float32))
    w.add_tensor(NON_HIGH_RISK_TENSOR, np.full((4, 4), 7, dtype=np.float32))
    if extra_tensor:
        w.add_tensor("blk.9.extra.weight", np.full((2, 2), 3, dtype=np.float32))
    w.write_header_to_file()
    w.write_kv_data_to_file()
    w.write_tensors_to_file()
    w.close()
    return path


def flip_tensor_byte(src: Path, dst: Path, tensor: str) -> Path:
    """Copy src to dst with one byte flipped inside `tensor`'s data region."""
    info = detect._tensor_info(src)
    off, sz, _ = info[tensor]
    data = bytearray(src.read_bytes())
    pos = off + sz // 2
    data[pos] ^= 0xFF
    dst.write_bytes(bytes(data))
    return dst


def run_detect(args: list[str]) -> subprocess.CompletedProcess:
    return subprocess.run([PY, str(DETECT)] + args,
                          capture_output=True, text=True, timeout=300)


@pytest.fixture(scope="module")
def pair(tmp_path_factory):
    """Clean main + mmproj pair and pins generated from them."""
    d = tmp_path_factory.mktemp("ggufpair")
    g = make_gguf(d / "clean.gguf")
    m = make_gguf(d / "clean-mmproj.gguf", arch="clip")
    pins = d / "pins.json"
    r = run_detect(["--gguf", str(g), "--mmproj", str(m),
                    "--gen-pins", str(pins)])
    assert r.returncode == 0, r.stderr
    return {"dir": d, "gguf": g, "mmproj": m, "pins": pins}


@pytest.fixture(scope="module")
def all_types_gguf(tmp_path_factory):
    """Synthetic GGUF whose KV header exercises every GGUFValueType."""
    d = tmp_path_factory.mktemp("kvtypes")
    return make_gguf(d / "alltypes.gguf", all_type_kv=True)


# ── Task 0.2: kv_field_sha type completeness ────────────────────────────────

class TestKvFieldSha:
    def test_target_after_every_type(self, all_types_gguf):
        # target STRING field sits after fields of every GGUFValueType
        # (12 scalar/string types + 12 arrays): the scan must consume each
        # one correctly and still return the target's SHA.
        expected = hashlib.sha256(TARGET_STR.encode()).hexdigest()
        assert detect.kv_field_sha(all_types_gguf, "test.target") == expected

    def test_scalar_targets(self, all_types_gguf):
        assert detect.kv_field_sha(all_types_gguf, "test.str") == \
            hashlib.sha256(b"hello").hexdigest()
        assert detect.kv_field_sha(all_types_gguf, "test.u32") == \
            hashlib.sha256(struct.pack("<I", 5)).hexdigest()
        assert detect.kv_field_sha(all_types_gguf, "test.i64") == \
            hashlib.sha256(struct.pack("<q", -8)).hexdigest()
        assert detect.kv_field_sha(all_types_gguf, "test.f64") == \
            hashlib.sha256(struct.pack("<d", 2.5)).hexdigest()
        assert detect.kv_field_sha(all_types_gguf, "test.u8") == \
            hashlib.sha256(bytes([0x11])).hexdigest()

    def test_array_targets(self, all_types_gguf):
        assert detect.kv_field_sha(all_types_gguf, "test.target.arr.u32") == \
            TARGET_ARR_U32_SHA
        assert detect.kv_field_sha(all_types_gguf, "test.arr.str") == \
            TARGET_ARR_STR_SHA

    def test_target_sha_stable_across_positions(self, all_types_gguf):
        # hashing twice (and after other lookups moved the cursor through
        # string + array fields) must return the same value — no desync
        s1 = detect.kv_field_sha(all_types_gguf, "test.arr.str")
        s2 = detect.kv_field_sha(all_types_gguf, "test.target")
        s3 = detect.kv_field_sha(all_types_gguf, "test.target")
        assert s1 == TARGET_ARR_STR_SHA and s2 == s3

    def test_missing_field_is_none(self, all_types_gguf):
        assert detect.kv_field_sha(all_types_gguf, "does.not.exist") is None

    def test_unknown_type_raises_loudly(self, tmp_path):
        # hand-crafted header with a bogus type code: must raise, never
        # silently desync the cursor (old code hashed str(type) instead)
        p = tmp_path / "bogus.gguf"
        buf = b"GGUF" + struct.pack("<I", 3) + struct.pack("<Q", 0) \
            + struct.pack("<Q", 1)
        buf += struct.pack("<Q", 1) + b"a" + struct.pack("<I", 99)
        buf += struct.pack("<I", 5)  # would be misread if desynced
        p.write_bytes(buf)
        with pytest.raises(ValueError):
            detect.kv_field_sha(p, "a")


# ── Task 0.1: all-tensor pinned check ───────────────────────────────────────

class TestPinnedAllTensor:
    def test_pins_contain_all_tensors(self, pair):
        pins = json.loads(pair["pins"].read_text())
        assert len(pins["gguf"]["tensors"]) == 3
        assert len(pins["mmproj"]["tensors"]) == 3
        assert NON_HIGH_RISK_TENSOR in pins["gguf"]["tensors"]
        assert set(pins["gguf"]["kv_fields"]) >= {"general.architecture",
                                                  "general.file_type"}

    def test_clean_pair_passes(self, pair):
        r = run_detect(["--gguf", str(pair["gguf"]),
                        "--mmproj", str(pair["mmproj"]),
                        "--pinned", str(pair["pins"])])
        assert r.returncode == 0, r.stdout + r.stderr
        assert "[VERDICT] PASS" in r.stdout
        assert "all pinned" in r.stdout  # all-tensor section label

    def test_non_high_risk_tamper_fails_all_tensor(self, pair, tmp_path):
        tampered = flip_tensor_byte(pair["gguf"], tmp_path / "tam.gguf",
                                    NON_HIGH_RISK_TENSOR)
        r = run_detect(["--gguf", str(tampered),
                        "--pinned", str(pair["pins"])])
        assert r.returncode == 1
        assert f"[FAIL] tensor SHA mismatch: {NON_HIGH_RISK_TENSOR}" in r.stdout

    def test_non_high_risk_mmproj_tamper_fails(self, pair, tmp_path):
        tampered = flip_tensor_byte(pair["mmproj"], tmp_path / "tam-m.gguf",
                                    NON_HIGH_RISK_TENSOR)
        r = run_detect(["--mmproj", str(tampered),
                        "--pinned", str(pair["pins"])])
        assert r.returncode == 1
        assert f"[FAIL] tensor SHA mismatch: {NON_HIGH_RISK_TENSOR}" in r.stdout

    def test_extra_tensor_not_covered_by_pins_fails(self, pair, tmp_path):
        extra = make_gguf(tmp_path / "extra.gguf", extra_tensor=True)
        r = run_detect(["--gguf", str(extra),
                        "--pinned", str(pair["pins"])])
        assert r.returncode == 1
        assert "not covered by pins" in r.stdout


class TestQuickMode:
    def test_quick_clean_passes(self, pair):
        r = run_detect(["--gguf", str(pair["gguf"]),
                        "--pinned", str(pair["pins"]), "--quick"])
        assert r.returncode == 0, r.stdout + r.stderr
        assert "[VERDICT] PASS" in r.stdout
        assert "high-risk (quick)" in r.stdout

    def test_quick_tampered_non_high_risk_fails_full_file_only(self, pair,
                                                               tmp_path):
        # Tampering bytes necessarily changes the full file, so quick mode
        # (which skips full-tensor comparison) still FAILs — but only via
        # the full-file SHA line; the non-high-risk tensor is never hashed.
        tampered = flip_tensor_byte(pair["gguf"], tmp_path / "tam.gguf",
                                    NON_HIGH_RISK_TENSOR)
        r = run_detect(["--gguf", str(tampered),
                        "--pinned", str(pair["pins"]), "--quick"])
        assert r.returncode == 1
        assert "full-file SHA mismatch" in r.stdout
        # per-tensor comparison was skipped: no tensor-level mismatch lines
        assert "[FAIL] tensor SHA mismatch:" not in r.stdout
        assert NON_HIGH_RISK_TENSOR not in r.stdout

    def test_quick_tampered_high_risk_still_reported(self, pair, tmp_path):
        # quick keeps the high-risk tensor comparison
        tampered = flip_tensor_byte(pair["gguf"], tmp_path / "tam-hr.gguf",
                                    HIGH_RISK_TENSOR)
        r = run_detect(["--gguf", str(tampered),
                        "--pinned", str(pair["pins"]), "--quick"])
        assert r.returncode == 1
        assert f"[FAIL] tensor SHA mismatch: {HIGH_RISK_TENSOR}" in r.stdout


class TestReferenceMode:
    def test_clean_vs_clean_passes(self, pair):
        r = run_detect(["--gguf", str(pair["gguf"]),
                        "--ref-gguf", str(pair["gguf"])])
        assert r.returncode == 0, r.stdout + r.stderr
        assert "[VERDICT] PASS" in r.stdout

    def test_high_risk_tamper_fails_reference(self, pair, tmp_path):
        tampered = flip_tensor_byte(pair["gguf"], tmp_path / "tam-r.gguf",
                                    HIGH_RISK_TENSOR)
        r = run_detect(["--gguf", str(tampered),
                        "--ref-gguf", str(pair["gguf"])])
        assert r.returncode == 1
        assert f"{HIGH_RISK_TENSOR} differs from reference" in r.stdout
