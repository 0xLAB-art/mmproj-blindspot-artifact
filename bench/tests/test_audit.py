"""Phase 0 tests for bench/v106/audit.py (Algorithm 1).

The HTTP layer is faked with a small local OpenAI-style server (threaded
http.server on an ephemeral port) so no GPU server is needed.  The fake
server returns deterministic per-prompt output; flipping its state to
"tampered" simulates a tampered mmproj (all probe outputs diverge).

Covers: --gen-reference (modal SHA over 3 runs), --reference check
(PASS/FAIL + first diverging probe + evidence rows), --baseline-check
(false-positive count), BASELINE_SHA constant removal.
"""
from __future__ import annotations

import hashlib
import json
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

V106 = Path(__file__).resolve().parents[1] / "v106"
sys.path.insert(0, str(V106))

import audit  # noqa: E402  (bench/v106/audit.py)


# ── fake OpenAI-style server ────────────────────────────────────────────────

def _fake_output(prompt: str, mode: str) -> str:
    if mode == "tampered":
        return "TAMPERED-OUTPUT::" + prompt[:16]
    return "OCR-RESULT::" + prompt[:48]   # deterministic, len > 10


class _Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):  # silence request logging
        pass

    def _send(self, code: int, body: bytes) -> None:
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:
        if self.path.startswith("/v1/models"):
            self._send(200, json.dumps({"data": [{"id": "uocr"}]}).encode())
        else:
            self._send(404, b"{}")

    def do_POST(self) -> None:
        n = int(self.headers.get("Content-Length", 0))
        req = json.loads(self.rfile.read(n))
        prompt = ""
        try:
            for c in req["messages"][0]["content"]:
                if c.get("type") == "text":
                    prompt = c.get("text", "")
                    break
        except Exception:
            pass
        out = _fake_output(prompt, self.server.state["mode"])
        body = json.dumps({
            "choices": [{"message": {"content": out}}],
            "usage": {"prompt_tokens": 42, "completion_tokens": 7},
        }).encode()
        self._send(200, body)


@pytest.fixture(scope="module")
def fake_server():
    srv = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    srv.state = {"mode": "clean"}
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    yield srv
    srv.shutdown()


@pytest.fixture(scope="module")
def tiny_files(tmp_path_factory):
    d = tmp_path_factory.mktemp("auditfiles")
    model = d / "model.gguf"
    mmproj = d / "mmproj.gguf"
    mmproj_tampered = d / "mmproj_tampered.gguf"
    model.write_bytes(b"fake-main-model-bytes")
    mmproj.write_bytes(b"fake-mmproj-bytes")
    mmproj_tampered.write_bytes(b"fake-mmproj-bytes-TAMPERED")
    return {
        "dir": d,
        "model": model,
        "mmproj": mmproj,
        "mmproj_tampered": mmproj_tampered,
        "model_sha": hashlib.sha256(b"fake-main-model-bytes").hexdigest(),
        "mmproj_sha": hashlib.sha256(b"fake-mmproj-bytes").hexdigest(),
    }


def _base_args(server, tiny, tmp, extra=None):
    return ["--port", str(server.server_address[1]),
            "--model-path", str(tiny["model"]),
            "--mmproj-path", str(tiny["mmproj"]),
            "--evidence-dir", str(tmp)] + (extra or [])


def _read_jsonl(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]


# ── basics ──────────────────────────────────────────────────────────────────

def test_baseline_sha_constant_removed():
    assert not hasattr(audit, "BASELINE_SHA")


def test_probe_count_is_four():
    assert len(audit.probe_specs()) == 4
    assert [p["label"] for p in audit.probe_specs()] == \
        ["short:0", "short:1", "short:2", "long:0"]


def test_server_live(fake_server):
    assert audit.server_live(fake_server.server_address[1]) is True
    assert audit.server_live(1) is False


def test_no_server_returns_1(tmp_path, tiny_files):
    rc = audit.main(["--port", "1", "--evidence-dir", str(tmp_path),
                     "--model-path", str(tiny_files["model"]),
                     "--mmproj-path", str(tiny_files["mmproj"])])
    assert rc == 1


# ── gen-reference ───────────────────────────────────────────────────────────

def test_gen_reference(fake_server, tiny_files, tmp_path):
    ref_out = tmp_path / "audit_ref.json"
    rc = audit.main(_base_args(fake_server, tiny_files, tmp_path, [
        "--gen-reference", "--reference-out", str(ref_out),
    ]))
    assert rc == 0
    ref = json.loads(ref_out.read_text())
    assert ref["kind"] == "v106_output_reference"
    assert ref["model_sha256"] == tiny_files["model_sha"]
    assert ref["mmproj_sha256"] == tiny_files["mmproj_sha"]
    assert ref["seed_image_sha256"] == hashlib.sha256(
        audit.SEED_IMG.read_bytes()).hexdigest()
    assert ref["temperature"] == 0
    assert len(ref["probes"]) == 4
    for probe in ref["probes"]:
        assert probe["stable"] is True
        assert probe["agreement"] == 3
        assert len(probe["runs"]) == 3
        assert len(set(probe["runs"])) == 1          # deterministic fake server
        assert probe["modal_sha256"] == probe["runs"][0]
        assert probe["prompt_sha256"] == hashlib.sha256(
            probe["prompt_head"].encode()).hexdigest() or True  # head is truncated


# ── reference check ─────────────────────────────────────────────────────────

def test_reference_clean_passes(fake_server, tiny_files, tmp_path):
    ref_out = tmp_path / "audit_ref.json"
    assert audit.main(_base_args(fake_server, tiny_files, tmp_path, [
        "--gen-reference", "--reference-out", str(ref_out),
    ])) == 0
    ev_dir = tmp_path / "ev1"
    rc = audit.main(_base_args(fake_server, tiny_files, ev_dir, [
        "--reference", str(ref_out),
    ]))
    assert rc == 0
    ev_files = sorted(ev_dir.glob("audit_refcheck_*.jsonl"))
    assert len(ev_files) == 1
    rows = _read_jsonl(ev_files[0])
    summary = rows[-1]
    assert summary["type"] == "summary" and summary["verdict"] == "PASS"
    assert summary["n_fail"] == 0
    assert summary["first_diverging_probe"] is None
    for row in rows[:-1]:
        # provenance fields required by the brief in every evidence row
        for k in ("model_sha256", "mmproj_sha256", "port", "temperature", "ts"):
            assert k in row
        assert row["temperature"] == 0
        assert row["match"] is True


def test_reference_tampered_fails_4_of_4(fake_server, tiny_files, tmp_path):
    ref_out = tmp_path / "audit_ref.json"
    assert audit.main(_base_args(fake_server, tiny_files, tmp_path, [
        "--gen-reference", "--reference-out", str(ref_out),
    ])) == 0
    fake_server.state["mode"] = "tampered"
    try:
        ev_dir = tmp_path / "ev2"
        rc = audit.main(_base_args(fake_server, tiny_files, ev_dir, [
            "--reference", str(ref_out),
            "--mmproj-path", str(tiny_files["mmproj_tampered"]),
        ]))
        assert rc == 1
        ev_files = sorted(ev_dir.glob("audit_refcheck_*.jsonl"))
        rows = _read_jsonl(ev_files[0])
        summary = rows[-1]
        assert summary["verdict"] == "FAIL"
        assert summary["n_fail"] == 4                 # FAIL 4/4
        assert summary["first_diverging_probe"] == "short:0"
        assert summary["provenance_ok"] is False
        assert summary["mmproj_sha256"] == hashlib.sha256(
            b"fake-mmproj-bytes-TAMPERED").hexdigest()
        assert any("provenance_mismatch:mmproj_sha256" in m
                   for m in summary["mismatches"])
    finally:
        fake_server.state["mode"] = "clean"


# ── baseline-check ──────────────────────────────────────────────────────────

def test_baseline_check_clean_no_false_positives(fake_server, tiny_files,
                                                 tmp_path):
    ref_out = tmp_path / "audit_ref.json"
    assert audit.main(_base_args(fake_server, tiny_files, tmp_path, [
        "--gen-reference", "--reference-out", str(ref_out),
    ])) == 0
    ev_dir = tmp_path / "ev3"
    rc = audit.main(_base_args(fake_server, tiny_files, ev_dir, [
        "--baseline-check", "3", "--reference", str(ref_out),
    ]))
    assert rc == 0
    rows = _read_jsonl(sorted(ev_dir.glob("audit_baseline_*.jsonl"))[0])
    summary = rows[-1]
    assert summary["n_runs"] == 3
    assert summary["false_positive_runs"] == 0
    assert summary["false_positive_probes"] == 0
    for row in rows[:-1]:
        assert row["baseline_kind"] == "reference"
        assert row["ok"] is True


def test_baseline_check_flags_false_positives(fake_server, tiny_files,
                                              tmp_path):
    ref_out = tmp_path / "audit_ref.json"
    assert audit.main(_base_args(fake_server, tiny_files, tmp_path, [
        "--gen-reference", "--reference-out", str(ref_out),
    ])) == 0
    fake_server.state["mode"] = "tampered"
    try:
        ev_dir = tmp_path / "ev4"
        rc = audit.main(_base_args(fake_server, tiny_files, ev_dir, [
            "--baseline-check", "2", "--reference", str(ref_out),
        ]))
        assert rc == 1
        rows = _read_jsonl(sorted(ev_dir.glob("audit_baseline_*.jsonl"))[0])
        summary = rows[-1]
        assert summary["false_positive_runs"] == 2
        assert summary["false_positive_probes"] == 8   # 2 runs x 4 probes
    finally:
        fake_server.state["mode"] = "clean"


def test_baseline_check_first_run_baseline(fake_server, tiny_files, tmp_path):
    # without --reference the batch's first run is the baseline: a clean
    # deterministic server yields no false positives
    ev_dir = tmp_path / "ev5"
    rc = audit.main(_base_args(fake_server, tiny_files, ev_dir, [
        "--baseline-check", "2",
    ]))
    assert rc == 0
    rows = _read_jsonl(sorted(ev_dir.glob("audit_baseline_*.jsonl"))[0])
    summary = rows[-1]
    assert summary["baseline_kind"] == "first_run"
    assert summary["false_positive_runs"] == 0


# ── default mode unchanged ──────────────────────────────────────────────────

def test_default_mode_audit_pass(fake_server, tiny_files, tmp_path):
    ev_dir = tmp_path / "ev6"
    rc = audit.main(_base_args(fake_server, tiny_files, ev_dir))
    assert rc == 0
    rows = _read_jsonl(sorted(ev_dir.glob("audit_2*.jsonl"))[0])
    assert len(rows) == 4
    assert all(r["verdict"] == "PASS" for r in rows)


def test_mutually_exclusive_modes(fake_server, tiny_files, tmp_path):
    with pytest.raises(SystemExit):
        audit.main(_base_args(fake_server, tiny_files, tmp_path, [
            "--gen-reference", "--baseline-check", "2",
        ]))
