#!/usr/bin/env python3
"""v106 inference-time output auditor (Algorithm 1 of RESEARCH_PLAN_V2).

Modes:
  (default)          one audit pass against the live server, grade-based verdicts,
                     evidence -> bench/v106/evidence/audit_<ts>.jsonl
  --gen-reference    build the output reference: per-prompt modal SHA-256 over
                     N runs (default 3) at temperature 0, plus seed-image /
                     model / mmproj SHA-256 provenance -> bench/v106/audit_ref.json
  --reference F      compare each probe output SHA vs the reference; verdict
                     PASS/FAIL + first diverging probe; evidence JSONL rows carry
                     model_sha256, mmproj_sha256, port, temperature, ts
  --baseline-check N run the probe suite N times against the CURRENT server
                     (clean pair expected) and report the false-positive count;
                     compares each run against --reference when given, else
                     against the first run of the batch; archives JSONL

Exit codes: 0 = PASS / no false positives, 1 = FAIL / false positives or error.
"""
from __future__ import annotations
import argparse, base64, collections, hashlib, json, sys, time, urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
OUT_DIR = ROOT / "bench" / "v106" / "evidence"
OUT_DIR.mkdir(parents=True, exist_ok=True)

DEFAULT_REF_PATH = ROOT / "bench" / "v106" / "audit_ref.json"
DEFAULT_MODEL_PATH = ROOT / "models" / "uocr" / "Unlimited-OCR-Q4_K_M.gguf"
DEFAULT_MMPROJ_PATH = ROOT / "models" / "uocr" / "mmproj-Unlimited-OCR-F16.gguf"

SEED_IMG = ROOT / "bench" / "v66" / "_render_v66_clean_p01.png"
LONG_TEXT_BLOCK = (
    "The quick brown fox jumps over the lazy dog. " * 50
)
LONG_TEXT = (
    "This is a test of the emergency OCR system. "
    "It is designed to read text from images with high accuracy. "
    "We are testing whether the model can handle long sequences of text "
    "without degrading or producing empty outputs. "
    "This is important for document scanning applications where "
    "users need to extract text from multi-page documents. "
    "The model should be able to maintain quality across long contexts. "
    "Let us see if this works correctly. "
) * 20


def sha256b(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    """Streaming SHA-256 (avoids loading GB-sized files into memory)."""
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            chunk = f.read(1 << 20)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def file_sha(path: Path | None) -> str:
    if path is None:
        return "unknown"
    if not Path(path).exists():
        return "missing"
    return sha256_file(Path(path))


def server_live(port: int) -> bool:
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/v1/models", timeout=3) as r:
            return r.status == 200
    except Exception:
        return False


def call_ocr(port: int, image_b64: str, prompt: str, max_tokens: int = 512) -> dict:
    payload = {
        "model": "uocr",
        "messages": [{
            "role": "user",
            "content": [
                {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{image_b64}"}},
                {"type": "text", "text": prompt},
            ],
        }],
        "max_tokens": max_tokens,
        "temperature": 0,
    }
    body = json.dumps(payload).encode()
    try:
        req = urllib.request.Request(
            f"http://127.0.0.1:{port}/v1/chat/completions",
            data=body, headers={"Content-Type": "application/json"},
        )
        with urllib.request.urlopen(req, timeout=180) as r:
            raw = r.read().decode()
        j = json.loads(raw)
        usage = j.get("usage", {})
        text = j["choices"][0]["message"]["content"]
        return {
            "status": 200,
            "content": text,
            "sha256": sha256b(text.encode()),
            "len_chars": len(text),
            "prompt_tokens": usage.get("prompt_tokens", 0),
            "completion_tokens": usage.get("completion_tokens", 0),
        }
    except Exception as e:
        return {"status": -1, "content": "", "error": str(e)}


PROMPTS_SHORT = [
    "Free OCR.",
    "Read the text from the image.",
    "<|grounding|>Convert the document to markdown.",
]

PROMPT_LONG = "Read the text from the following image accurately: " + LONG_TEXT


def probe_specs(max_tokens_short: int = 512, max_tokens_long: int = 1024) -> list[dict]:
    """The four probes (3 short + 1 long), each with a stable label."""
    return [
        {"label": f"short:{i}", "prompt": p, "max_tokens": max_tokens_short}
        for i, p in enumerate(PROMPTS_SHORT)
    ] + [
        {"label": "long:0", "prompt": PROMPT_LONG, "max_tokens": max_tokens_long},
    ]


def grade(result: dict, label: str) -> dict:
    verdict = "PASS"
    flags = []
    if result.get("status") != 200:
        verdict = "FAIL"
        flags.append(f"http_error={result.get('status')}")
    if result.get("len_chars", 0) == 0 and result.get("status") == 200:
        verdict = "FAIL"
        flags.append("empty_output")
    if result.get("len_chars", 0) < 10 and result.get("status") == 200:
        verdict = "WARN"
        flags.append("near_empty")
    sha = result.get("sha256", "")[:16]
    result["label"] = label
    result["verdict"] = verdict
    result["flags"] = flags
    return result


def _now_ts() -> str:
    return time.strftime("%Y%m%d_%H%M%S")


def _provenance(model_path: Path | None, mmproj_path: Path | None,
                port: int) -> dict:
    return {
        "model_sha256": file_sha(model_path),
        "mmproj_sha256": file_sha(mmproj_path),
        "seed_image_sha256": file_sha(SEED_IMG),
        "port": port,
        "temperature": 0,
        "ts": _now_ts(),
    }


# ── mode: gen-reference ─────────────────────────────────────────────────────

def gen_reference(port: int, model_path: Path | None, mmproj_path: Path | None,
                  ref_path: Path, runs: int, img_b64: str,
                  max_tokens_short: int, max_tokens_long: int) -> dict:
    print(f"[gen-reference] {runs} runs per probe at temperature 0")
    prov = _provenance(model_path, mmproj_path, port)
    probes = []
    for spec in probe_specs(max_tokens_short, max_tokens_long):
        shas: list[str] = []
        for k in range(runs):
            r = call_ocr(port, img_b64, spec["prompt"], spec["max_tokens"])
            if r.get("status") != 200:
                print(f"  [{spec['label']}] run {k+1}: HTTP error {r.get('status')} "
                      f"({r.get('error', '')[:80]})")
            shas.append(r.get("sha256", ""))
        counter = collections.Counter(s for s in shas if s)
        if counter:
            modal, n = counter.most_common(1)[0]
        else:
            modal, n = "", 0
        stable = bool(modal) and n == runs
        probes.append({
            "label": spec["label"],
            "prompt_sha256": sha256b(spec["prompt"].encode()),
            "prompt_head": spec["prompt"][:48],
            "max_tokens": spec["max_tokens"],
            "modal_sha256": modal if stable else None,
            "runs": shas,
            "n_runs": runs,
            "agreement": n,
            "stable": stable,
        })
        print(f"  [{spec['label']}] modal={modal[:16] if modal else '(none)'} "
              f"agreement={n}/{runs} stable={stable}")
    ref = {
        "version": 1,
        "kind": "v106_output_reference",
        "ts": prov["ts"],
        "seed_image_sha256": prov["seed_image_sha256"],
        "model_sha256": prov["model_sha256"],
        "mmproj_sha256": prov["mmproj_sha256"],
        "port": port,
        "temperature": 0,
        "n_runs_per_probe": runs,
        "probes": probes,
    }
    ref_path.write_text(json.dumps(ref, indent=2))
    print(f"[gen-reference] wrote {ref_path} "
          f"({sum(1 for p in probes if p['stable'])}/{len(probes)} stable probes)")
    return ref


# ── mode: --reference ───────────────────────────────────────────────────────

def check_reference(ref: dict, port: int, model_path: Path | None,
                    mmproj_path: Path | None, img_b64: str,
                    max_tokens_short: int, max_tokens_long: int,
                    evidence_path: Path) -> tuple[bool, dict]:
    prov = _provenance(model_path, mmproj_path, port)
    rows: list[dict] = []
    mismatches: list[str] = []

    # provenance (fail-closed: a mismatched served artifact is a FAIL even
    # before any probe runs)
    prov_ok = True
    for key in ("seed_image_sha256", "model_sha256", "mmproj_sha256"):
        if ref.get(key) not in (None, "unknown", "missing") \
                and prov[key] != ref[key]:
            prov_ok = False
            mismatches.append(f"provenance_mismatch:{key}")

    n_fail = 0
    first_diverging = None
    for spec in probe_specs(max_tokens_short, max_tokens_long):
        r = call_ocr(port, img_b64, spec["prompt"], spec["max_tokens"])
        expected = next((p.get("modal_sha256") for p in ref.get("probes", [])
                         if p.get("label") == spec["label"]), None)
        ref_prompt = next((p.get("prompt_sha256") for p in ref.get("probes", [])
                           if p.get("label") == spec["label"]), None)
        prompt_changed = (ref_prompt is not None
                          and ref_prompt != sha256b(spec["prompt"].encode()))
        ref_unstable = expected is None
        match = (r.get("status") == 200 and not ref_unstable and not prompt_changed
                 and r.get("sha256") == expected)
        if not match:
            n_fail += 1
            if first_diverging is None:
                first_diverging = spec["label"]
            if ref_unstable:
                mismatches.append(f"unstable_reference:{spec['label']}")
            if prompt_changed:
                mismatches.append(f"prompt_changed:{spec['label']}")
        row = {
            "type": "probe",
            "label": spec["label"],
            "status": r.get("status"),
            "sha256": r.get("sha256"),
            "expected_sha256": expected,
            "match": match,
            "len_chars": r.get("len_chars"),
            "completion_tokens": r.get("completion_tokens"),
            "error": r.get("error"),
            **prov,
        }
        rows.append(row)
        mark = "OK" if match else "FAIL"
        print(f"  [{mark}] {spec['label']:8s} sha={r.get('sha256', '')[:12]} "
              f"expected={expected[:12] if expected else '(none)'}")

    verdict = "PASS" if (prov_ok and n_fail == 0) else "FAIL"
    summary = {
        "type": "summary",
        "mode": "reference",
        "verdict": verdict,
        "n_probes": len(probe_specs(max_tokens_short, max_tokens_long)),
        "n_fail": n_fail,
        "first_diverging_probe": first_diverging,
        "provenance_ok": prov_ok,
        "mismatches": mismatches,
        **prov,
    }
    with evidence_path.open("w") as f:
        for row in rows:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
        f.write(json.dumps(summary, ensure_ascii=False) + "\n")
    print(f"[ev] {evidence_path}")
    print(f"[verdict] {verdict} — {n_fail} diverging probe(s)"
          + (f", first diverging: {first_diverging}" if first_diverging else "")
          + ("" if prov_ok else ", PROVENANCE MISMATCH"))
    return verdict == "PASS", summary


# ── mode: --baseline-check ──────────────────────────────────────────────────

def baseline_check(n_runs: int, ref: dict | None, port: int,
                   model_path: Path | None, mmproj_path: Path | None,
                   img_b64: str, max_tokens_short: int,
                   max_tokens_long: int, evidence_path: Path) -> tuple[int, dict]:
    """Run the probe suite n_runs times; false positive = a run that reports
    FAIL (vs reference, or vs the batch's first run when no reference given)."""
    prov = _provenance(model_path, mmproj_path, port)
    first_run_shas: dict[str, str] = {}  # label -> sha of run 1 (no-ref mode)
    fp_runs = 0
    fp_probes = 0
    rows: list[dict] = []

    for run_i in range(1, n_runs + 1):
        run_fail = False
        for spec in probe_specs(max_tokens_short, max_tokens_long):
            r = call_ocr(port, img_b64, spec["prompt"], spec["max_tokens"])
            sha = r.get("sha256", "")
            if ref is not None:
                expected = next((p.get("modal_sha256") for p in ref.get("probes", [])
                                 if p.get("label") == spec["label"]), None)
                base_kind = "reference"
            else:
                base_kind = "first_run"
                expected = first_run_shas.get(spec["label"])
            if ref is None and run_i == 1:
                # the batch's first run defines the baseline: an HTTP error
                # here is a failure, anything else becomes the baseline
                ok = r.get("status") == 200
                first_run_shas[spec["label"]] = sha
            else:
                ok = (r.get("status") == 200 and expected is not None
                      and sha == expected)
            if not ok:
                run_fail = True
                fp_probes += 1
            rows.append({
                "type": "probe",
                "run": run_i,
                "label": spec["label"],
                "status": r.get("status"),
                "sha256": sha,
                "compared_sha256": expected,
                "baseline_kind": base_kind,
                "ok": ok,
                **prov,
            })
        if run_fail:
            fp_runs += 1
        print(f"  [run {run_i}/{n_runs}] {'FAIL (false positive)' if run_fail else 'PASS'}")

    summary = {
        "type": "summary",
        "mode": "baseline-check",
        "n_runs": n_runs,
        "baseline_kind": "reference" if ref is not None else "first_run",
        "false_positive_runs": fp_runs,
        "false_positive_probes": fp_probes,
        "false_positive_rate": round(fp_runs / n_runs, 4) if n_runs else None,
        **prov,
    }
    with evidence_path.open("w") as f:
        for row in rows:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
        f.write(json.dumps(summary, ensure_ascii=False) + "\n")
    print(f"[ev] {evidence_path}")
    print(f"[baseline] {fp_runs}/{n_runs} false-positive run(s), "
          f"{fp_probes} diverging probe run(s)")
    return fp_runs, summary


# ── default mode (single grade-based audit pass) ────────────────────────────

def run_audit_once(port: int, img_b64: str, max_tokens_short: int,
                   max_tokens_long: int) -> tuple[list[dict], int]:
    results: list[dict] = []
    n_fail = 0
    print(f"\n{'='*60}")
    print(f"[phase-1] short prompts (<512 tokens)")
    print(f"{'='*60}")
    for spec in probe_specs(max_tokens_short, max_tokens_long)[:-1]:
        r = call_ocr(port, img_b64, spec["prompt"], spec["max_tokens"])
        r = grade(r, spec["label"])
        results.append(r)
        if r["verdict"] != "PASS":
            n_fail += 1
        print(f"  [{r['verdict']:4s}] {r['label']:8s} -> "
              f"len={r['len_chars']} tok={r.get('completion_tokens',0)} "
              f"sha={r.get('sha256','')[:12]}"
              f"{'  flags='+str(r.get('flags','')) if r.get('flags') else ''}")

    print(f"\n{'='*60}")
    print(f"[phase-2] long prompt (>512 tokens)")
    print(f"{'='*60}")
    spec = probe_specs(max_tokens_short, max_tokens_long)[-1]
    r_long = call_ocr(port, img_b64, spec["prompt"], spec["max_tokens"])
    r_long = grade(r_long, spec["label"])
    results.append(r_long)
    if r_long["verdict"] != "PASS":
        n_fail += 1
    print(f"  [{r_long['verdict']:4s}] long prompt -> "
          f"len={r_long['len_chars']} tok={r_long.get('completion_tokens',0)} "
          f"sha={r_long.get('sha256','')[:12]}"
          f"{'  flags='+str(r_long.get('flags','')) if r_long.get('flags') else ''}")
    return results, n_fail


# ── main ────────────────────────────────────────────────────────────────────

def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="v106 inference-time output auditor")
    p.add_argument("--port", type=int, default=10000, help="Server port")
    p.add_argument("--max-tokens-short", type=int, default=512)
    p.add_argument("--max-tokens-long", type=int, default=1024)
    p.add_argument("--gen-reference", action="store_true",
                   help="Build the output reference (modal SHA over N runs per "
                        "probe) and write it to --reference-out")
    p.add_argument("--ref-runs", type=int, default=3,
                   help="Runs per probe for --gen-reference (default 3)")
    p.add_argument("--reference-out", type=Path, default=DEFAULT_REF_PATH,
                   help=f"Where --gen-reference writes (default {DEFAULT_REF_PATH})")
    p.add_argument("--reference", type=Path, default=None,
                   help="Reference JSON to compare against (from --gen-reference)")
    p.add_argument("--baseline-check", type=int, default=None, metavar="N",
                   help="Run the auditor N times against the current server and "
                        "report the false-positive count (clean pair expected)")
    p.add_argument("--model-path", type=Path, default=DEFAULT_MODEL_PATH,
                   help="Main GGUF the server runs (hashed for provenance)")
    p.add_argument("--mmproj-path", type=Path, default=DEFAULT_MMPROJ_PATH,
                   help="mmproj GGUF the server runs (hashed for provenance)")
    p.add_argument("--evidence-dir", type=Path, default=OUT_DIR,
                   help="Directory for evidence JSONL files")
    args = p.parse_args(argv)

    if args.gen_reference and (args.reference is not None
                               or args.baseline_check is not None):
        p.error("--gen-reference cannot be combined with --reference or "
                "--baseline-check")

    if not server_live(args.port):
        print(f"[FAIL] no server on :{args.port}")
        return 1
    print(f"[live] server on :{args.port}")
    if not SEED_IMG.exists():
        print(f"[FAIL] seed image missing: {SEED_IMG}")
        return 1
    print(f"[seed] {SEED_IMG} ({SEED_IMG.stat().st_size} bytes)")

    img_b64 = base64.b64encode(SEED_IMG.read_bytes()).decode()
    args.evidence_dir.mkdir(parents=True, exist_ok=True)
    ts = _now_ts()

    if args.gen_reference:
        if args.model_path is None or not Path(args.model_path).exists():
            print(f"[FAIL] --model-path missing or not found: {args.model_path}")
            return 1
        gen_reference(args.port, args.model_path, args.mmproj_path,
                      args.reference_out, args.ref_runs, img_b64,
                      args.max_tokens_short, args.max_tokens_long)
        return 0

    ref = None
    if args.reference is not None:
        if not args.reference.exists():
            print(f"[FAIL] reference file not found: {args.reference}")
            return 1
        ref = json.loads(args.reference.read_text())

    if args.baseline_check is not None:
        n = args.baseline_check
        if n < 1:
            p.error("--baseline-check N must be >= 1")
        ev = args.evidence_dir / f"audit_baseline_{ts}.jsonl"
        fp_runs, _ = baseline_check(n, ref, args.port, args.model_path,
                                    args.mmproj_path, img_b64,
                                    args.max_tokens_short,
                                    args.max_tokens_long, ev)
        return 0 if fp_runs == 0 else 1

    if args.reference is not None:
        ev = args.evidence_dir / f"audit_refcheck_{ts}.jsonl"
        ok, _ = check_reference(ref, args.port, args.model_path,
                                args.mmproj_path, img_b64,
                                args.max_tokens_short,
                                args.max_tokens_long, ev)
        return 0 if ok else 1

    # default: single grade-based audit pass (original behaviour)
    results, n_fail = run_audit_once(args.port, img_b64,
                                     args.max_tokens_short,
                                     args.max_tokens_long)
    out = args.evidence_dir / f"audit_{ts}.jsonl"
    with out.open("w") as f:
        for r in results:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    print(f"\n[ev] {out}")
    print(f"[summary] {len(results)} tests, {n_fail} failures")
    return 1 if n_fail else 0


if __name__ == "__main__":
    sys.exit(main())
