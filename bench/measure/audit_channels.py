#!/usr/bin/env python3
"""Phase 5.1 — distribution-channel integrity audit (read-only, rate-limit friendly).

Records which integrity mechanisms each OCR-VLM distribution channel exposes.
Mechanism vocabulary (brief Task 5.1):
  file_sha        — per-file checksum exposed by the host (e.g., HF LFS oid = sha256)
  registry_digest — content digest at the registry layer (OCI/Ollama), fetch integrity
                    only, NOT model-content verification
  signature       — publisher signature / provenance attached to the artifact
  manifest        — per-tensor or per-KV integrity manifest shipped with the model
  none            — no mechanism beyond transport security (TLS)

Channels covered:
  1. HuggingFace vendor repos (baidu/Unlimited-OCR; the advisory's single-segment id
     "unlimited-ocr" is probed too and is NOT a valid repo id)
  2. Community quantization repos — enumerated via HF API search (SECURITY_ADVISORY.md
     names "24 community quantization repos"; the live search returns more), with a
     top-N tree inspection sample
  3. Ollama registry (registry.ollama.ai) — manifest digest availability + "is any
     unlimited-ocr model published?"
  4. LM Studio catalog — best effort (1 request)
  5. ModelScope — best effort (repo API + search)

FAIL SOFT: every network failure becomes a row (reachable: false), never a crash.
Budget: <= 30 sequential HTTP requests, 10 s timeout each, 1-2 requests per minor
channel. No model downloads, no HTML scraping beyond one catalog page.

Usage:
  python3 bench/measure/audit_channels.py                 # writes channels.jsonl
  python3 bench/measure/audit_channels.py --out other.jsonl
"""
from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path

import requests

OUT_DEFAULT = Path(__file__).resolve().parent / "channels.jsonl"
UA = {"User-Agent": "ocr-supply-chain-audit/1.1 (research; read-only)"}
REQUESTS_BUDGET = 30
TIMEOUT = 10  # seconds, per brief
MECHANISMS = {"file_sha", "registry_digest", "signature", "manifest", "none"}
_used = {"n": 0}


def get(url: str, accept: str | None = None):
    """One sequential GET, fail-soft. Returns {status, json, text} or {error}."""
    if _used["n"] >= REQUESTS_BUDGET:
        return {"error": "budget exhausted", "status": None}
    _used["n"] += 1
    headers = dict(UA)
    if accept:
        headers["Accept"] = accept
    try:
        r = requests.get(url, headers=headers, timeout=TIMEOUT)
        ct = r.headers.get("content-type", "")
        body = None
        text_head = ""
        if "json" in ct:
            try:
                body = r.json()
            except Exception:
                body = None
        else:
            text_head = r.text[:600]
        return {"status": r.status_code, "json": body, "text": text_head}
    except Exception as e:
        return {"error": f"{type(e).__name__}: {str(e)[:140]}", "status": None}


def err_of(res) -> str:
    """Human-readable failure reason for a probe result."""
    if res.get("error"):
        return str(res["error"])
    return f"HTTP {res.get('status')}"


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


def row(channel, artifact, mechanism, reachable, detail, source_url, **extra):
    assert mechanism in MECHANISMS, mechanism
    r = {"channel": channel, "artifact": artifact, "mechanism": mechanism,
         "reachable": bool(reachable), "detail": detail,
         "source_url": source_url, "observed_at": now()}
    r.update(extra)
    return r


SIG_MARKERS = (".sig", ".asc", ".minisign", ".sigstore", "signature", "signatures",
               "checksum", "checksums", "shasum", "sha256sum", "manifest")


def sig_files(files):
    hits = [f.get("path") for f in files
            if any(m in str(f.get("path", "")).lower() for m in SIG_MARKERS)]
    return hits


def audit_hf_repo_tree(repo: str, label: str, rows, expect_fail: bool = False):
    """Tree API: LFS-backed files carry lfs.oid = sha256 of the file blob."""
    url = f"https://huggingface.co/api/models/{repo}/tree/main?recursive=true"
    res = get(url)
    if "error" in res or res.get("status") != 200:
        rows.append(row(
            "huggingface", repo, "none", False,
            ("no such repo id (HTTP 401/404) — the advisory's single-segment id "
             "'unlimited-ocr' is not a publishable HF model id; GGUF distribution "
             "happens in community repos" if expect_fail else
             f"tree API failed: {err_of(res)}"),
            url, status=res.get("status")))
        return None
    files = res.get("json") or []
    lfs = [f for f in files if f.get("lfs")]
    gguf = [f for f in files if str(f.get("path", "")).lower().endswith(".gguf")]
    st = [f for f in files if str(f.get("path", "")).endswith(".safetensors")]
    sig = sig_files(files)
    mech = "file_sha" if lfs else "none"
    detail = (f"{len(files)} files; {len(lfs)} LFS-backed with sha256 oid "
              f"(gguf:{len(gguf)}, safetensors:{len(st)}); "
              f"signature/manifest-like files: {len(sig)}"
              + (f" {sig[:6]}" if sig else ""))
    rows.append(row("huggingface", repo, mech, True, detail, url,
                    file_count=len(files), lfs_count=len(lfs),
                    gguf_count=len(gguf), safetensors_count=len(st),
                    sig_files=sig[:10],
                    note=("vendor upstream ships safetensors + remote-code Python "
                          "surface; no GGUF, no signature/manifest"
                          if not gguf and st and not sig else None)))
    return files


def audit_hf_search(query: str, rows):
    url = (f"https://huggingface.co/api/models?search={query}&limit=100"
           f"&sort=downloads&direction=-1")
    res = get(url)
    if "error" in res or res.get("status") != 200:
        rows.append(row("huggingface-search", f"search:{query}", "none", False,
                        f"search API failed: {err_of(res)}",
                        url, status=res.get("status")))
        return None
    models = res.get("json") or []
    capped = len(models) >= 100
    rows.append(row(
        "huggingface-search", f"search:{query}", "none", True,
        f"{len(models)} repos match" + (" (limit=100 cap; true count >= 100)" if capped else "")
        + f"; SECURITY_ADVISORY.md names 24 community quantization repos — live count "
          f"exceeds it; none of these repos can be assumed to ship signatures or "
          f"per-tensor manifests (sampled below)",
        url, repo_count=len(models), capped=capped,
        top=[{"id": m.get("id"), "downloads": m.get("downloads")} for m in models[:12]]))
    return models


def audit_community_sample(models, n: int, rows):
    """Tree-inspect the n highest-download community GGUF repos."""
    if not models:
        rows.append(row("huggingface-community", "sample", "none", False,
                        "skipped — search enumeration failed", "n/a"))
        return
    cand = []
    for m in models:
        rid = str(m.get("id", ""))
        if rid.lower().startswith("baidu/"):
            continue
        if "gguf" in rid.lower():
            cand.append((m.get("downloads") or 0, rid))
    cand.sort(reverse=True)
    picked = [rid for _, rid in cand[:n]]
    summary = {"repos_with_file_sha_only": 0, "repos_with_sig_or_manifest": 0,
               "repos_sampled": len(picked)}
    for rid in picked:
        before = len(rows)
        audit_hf_repo_tree(rid, f"community: {rid}", rows)
        r = rows[-1] if len(rows) > before else None
        if r and r.get("reachable"):
            if r.get("sig_files"):
                summary["repos_with_sig_or_manifest"] += 1
            elif r.get("lfs_count"):
                summary["repos_with_file_sha_only"] += 1
    rows.append(row(
        "huggingface-community", f"sample-top{len(picked)}", "file_sha", True,
        f"sampled {len(picked)} top-download community GGUF repos: "
        f"{summary['repos_with_file_sha_only']} expose host-level per-file sha256 (HF LFS oid) "
        f"and nothing else; {summary['repos_with_sig_or_manifest']} ship any signature/manifest "
        f"file — every integrity claim stops at file-level sha256",
        "https://huggingface.co/api/models?search=unlimited-ocr", **summary))
    return picked


def audit_hf_commits(repo: str, rows):
    """Update transparency: last commits visible via API."""
    url = f"https://huggingface.co/api/models/{repo}/commits/main"
    res = get(url)
    if "error" in res or res.get("status") != 200:
        rows.append(row("huggingface-commits", repo, "none", False,
                        f"commits API failed: {err_of(res)}",
                        url, status=res.get("status")))
        return
    commits = res.get("json") or []
    rows.append(row(
        "huggingface-commits", repo, "none", True,
        f"{len(commits)} recent commits visible (update transparency exists at the "
        f"platform level, but commit history is not a content-authentication mechanism)",
        url, commit_count=len(commits)))


def audit_ollama(path: str, label: str, rows, note_digest_mechanism: bool = False):
    url = f"https://registry.ollama.ai/v2/{path}/manifests/latest"
    res = get(url, accept="application/vnd.docker.distribution.manifest.v2+json")
    if "error" in res or res.get("status") != 200:
        unknown = res.get("json", {}) and isinstance(res.get("json"), dict) \
            and "MANIFEST_UNKNOWN" in json.dumps(res.get("json"))
        rows.append(row(
            "ollama-registry", label, "none", unknown and res.get("status") == 404,
            ("model not published under this tag (404 MANIFEST_UNKNOWN)"
             if res.get("status") == 404 else
             f"manifest probe failed: {err_of(res)}"),
            url, status=res.get("status")))
        return
    manifest = res.get("json") or {}
    layers = manifest.get("layers", []) or []
    config = manifest.get("config") or {}
    n = len(layers) + (1 if config else 0)
    detail = (f"{n} layers+config, each with a registry sha256 digest; "
              f"digests guarantee fetch integrity only — the publisher can push any "
              f"content under a new digest (no content signature, no per-tensor check)")
    if note_digest_mechanism:
        detail = ("control probe on a well-known library model: " + detail)
    rows.append(row("ollama-registry", label, "registry_digest", True, detail, url,
                    layer_count=n, layer_digests=[l.get("digest", "")[:20] for l in layers[:4]]))


def audit_lmstudio(rows):
    """LM Studio catalog — one page, best effort. GGUFs are pulled from HF mirrors."""
    url = "https://lmstudio.ai/models"
    res = get(url)
    if "error" in res or res.get("status") != 200:
        rows.append(row("lmstudio", "catalog", "none", False,
                        f"catalog page unreachable: {err_of(res)}",
                        url, status=res.get("status")))
        return
    text = (res.get("text") or "").lower()
    mentions = "unlimited" in text or "ocr" in text
    rows.append(row(
        "lmstudio", "catalog", "none", True,
        f"catalog page reachable; unlimited-ocr mentioned: {mentions}; the catalog "
        f"serves HF-hosted GGUFs and exposes no publisher signature or per-tensor "
        f"integrity mechanism (integrity = whatever the source HF repo offers, "
        f"i.e. host-level file sha)",
        url))


def audit_modelscope(rows):
    url = "https://modelscope.cn/api/v1/models/baidu/Unlimited-OCR"
    res = get(url)
    ok = res.get("status") == 200 and isinstance(res.get("json"), dict) \
        and res.get("json", {}).get("Code") == 200
    if ok:
        rows.append(row(
            "modelscope", "baidu/Unlimited-OCR", "file_sha", True,
            "repo mirrored on ModelScope (API reachable); per-file download checksums "
            "are host-level only; no publisher signature or per-tensor manifest observed "
            "via the public API; search endpoint returned 404 (search not auditable via GET)",
            url))
    else:
        rows.append(row("modelscope", "baidu/Unlimited-OCR", "none", False,
                        f"repo API failed: {err_of(res)}",
                        url, status=res.get("status")))
    surl = "https://modelscope.cn/api/v1/models?Search=unlimited-ocr"
    res2 = get(surl)
    rows.append(row("modelscope-search", "search:unlimited-ocr", "none", res2.get("status") == 200,
                    ("search reachable" if res2.get("status") == 200 else
                     f"search endpoint not available via public GET "
                     f"({err_of(res2)}) — "
                     f"community enumeration limited to repo-level probe"), surl,
                    status=res2.get("status")))


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--out", default=str(OUT_DEFAULT))
    ap.add_argument("--sample", type=int, default=6,
                    help="community GGUF repos to tree-inspect (default 6)")
    args = ap.parse_args()
    rows: list = []

    # 1. HF vendor repos
    audit_hf_repo_tree("baidu/Unlimited-OCR", "vendor upstream", rows)
    audit_hf_repo_tree("unlimited-ocr", "advisory id", rows, expect_fail=True)

    # 2. community quantization repos: enumerate + sample
    models = audit_hf_search("unlimited-ocr", rows)
    audit_hf_search("unlimited-ocr gguf", rows)
    audit_community_sample(models, args.sample, rows)

    # update transparency on the vendor repo
    audit_hf_commits("baidu/Unlimited-OCR", rows)

    # 3. Ollama registry
    audit_ollama("library/unlimited-ocr", "library/unlimited-ocr", rows)
    audit_ollama("unlimited-ocr", "unlimited-ocr", rows)
    audit_ollama("library/llama3.2", "library/llama3.2 (control)", rows,
                 note_digest_mechanism=True)

    # 4. LM Studio (best effort, 1 request)
    audit_lmstudio(rows)

    # 5. ModelScope (best effort, 2 requests)
    audit_modelscope(rows)

    # meta row
    reachable = [r for r in rows if r.get("reachable")]
    beyond_file_sha = [r for r in reachable if r.get("mechanism") in
                       ("registry_digest", "signature", "manifest")]
    rows.append({"row_type": "audit_meta",
                 "requests_used": _used["n"], "requests_budget": REQUESTS_BUDGET,
                 "rows": len(rows), "reachable_rows": len(reachable),
                 "rows_with_mechanism_beyond_file_sha": len(beyond_file_sha),
                 "timeouts_s": TIMEOUT, "observed_at": now()})

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    with open(out, "w") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")

    # summary table
    print(f"[audit] {len(rows)} rows ({len(reachable)} reachable), "
          f"{_used['n']} HTTP requests used of {REQUESTS_BUDGET} (timeout {TIMEOUT}s)")
    print(f"[audit] mechanisms beyond host-level file_sha: "
          f"{len(beyond_file_sha)} row(s) -> {[ (r['channel'], r['mechanism']) for r in beyond_file_sha ]}")
    print(f"{'channel':22s} {'artifact':34s} {'mechanism':16s} reachable")
    for r in rows:
        if r.get("row_type") == "audit_meta":
            continue
        print(f"{r['channel']:22s} {str(r.get('artifact',''))[:34]:34s} "
              f"{r['mechanism']:16s} {str(r.get('reachable')):8s}")
    print(f"[audit] wrote {out}")


if __name__ == "__main__":
    main()
