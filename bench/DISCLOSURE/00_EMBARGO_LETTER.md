# Embargoed Disclosure: GGUF Weight-Integrity Gap in OCR Model Distribution (Demonstrated with Synthetic Tampers)

**To:** Youyang Yin & the Baidu Unlimited-OCR Team
**Cc:** Hugging Face security team (distribution-layer finding)
**From:** anonymous (independent security researcher)
**Date:** 2026-11-29 (supersedes the July 30 draft; findings substantially expanded since)
**Classification:** EMBARGOED — DO NOT DISTRIBUTE
**Embargo Period:** 90 days from receipt (negotiable)

---

## November 2026 Update — findings expanded

Since this letter's first draft (July 2026), the following has been added (all evidence in the companion repository, `RESULTS_V2.md` §A1–§H):

1. **Upstream regression (new, llama.cpp-reportable):** current llama.cpp master (918fe468, Nov 28 2026) and release v1.1.0 emit a single empty token and stop on the deepseek2-ocr architecture — the model cannot be served at all on latest master; the community fork build still works. Repro and logs included.
2. **Cross-family pair-skew (new attack class):** llama.cpp binds a vision projector to a text model ONLY by embedding-dimension equality. Any two mmproj files with matching n_embd interchange across different model families with silent behavioral drift (measured: bounding-box coordinates shift between builds). No filename, hash, or version binding exists.
3. **Quantization determinism → re-derivable integrity pins:** llama.cpp quantization is byte-deterministic per (source, type, build) — measured. This enables a re-derivable-pin protocol: any operator can re-derive integrity pins from the vendor safetensors without trusting the distributor.
4. **LoRA runtime-composition bypass:** a 12.7 KB hand-crafted adapter passes full fail-closed manifest verification on the clean base, while the composed runtime is behaviorally hijacked (dose-response measured, F=0→64). Load-time verification alone is architecturally insufficient; adapter coverage is required.
5. **KV-string insertion tamper class:** GGUF metadata strings accept arbitrary-length in-place rewrites (delta ≡ 0 mod 32) with all tensors byte-identical — the same-length constraint that shapes prior taxonomies does not apply to metadata. The embedded `tokenizer.chat_template` injection channel is included here; note the industry prior disclosures (JFrog GGUF-SSTI, Pillar Security) — our contribution is the systematic measured evaluation and detector-gap fix.
6. **Agentic impact chain:** on a tampered artifact, a deterministic downstream invoice-processing agent commits 8 of 37 downstream billing actions across ten documents and four document types committed against wrong identifiers (machine-generated ledger; 21.6% action error rate), with well-formed (silent) OCR throughout.
7. **Ecosystem measurement:** 100+ distribution repos for this model family; 11 distinct vision-projector artifacts; 10 distinct "Q4_K_M" artifacts; 10/100 with any manifest; the vendor ships NO GGUF (safetensors only) — every GGUF a consumer runs is a third-party conversion outside vendor control.

---

## Summary

This disclosure reports a **distribution-integrity gap**, not a vulnerability in the
published weights. The `baidu/Unlimited-OCR` GGUF distribution chain (`Unlimited-OCR`,
2.69M monthly downloads; 48 Spaces; **24 community quantization repos**) ships
quantized GGUF weights with **no checksum manifest, no signature, and no on-load
integrity verification**: neither `llama.cpp` nor any standard deployment pipeline
verifies weight bytes at load time.

To characterize the risk, we **author-planted synthetic tampers** on a **local research
copy** of the Q4_K_M GGUF (and its companion `mmproj` vision-projector file): fifteen
tampered variants across v90–v106 (tensor rewrites, metadata rewrites, tokenizer
rewrites, cross-file mmproj rewrites, and their composition). Every variant produced
silent behavioral divergence on an out-of-the-box `llama-server` deployment, and every
variant is caught by a layered detection harness we built (`bench/detect.py`,
~15–30 s in all-tensor pinned mode, zero false positives on the clean pair).

**No real-world compromise is claimed or implied.** The published
`baidu/Unlimited-OCR` artifacts are presumed clean; all tampers in this package were
introduced by our own scripts against files we hold locally. The finding is about the
*absence of an integrity mechanism* in the distribution ecosystem, which any
third-party attacker with write access to a mirror, quantization repo, or download
path could exploit in the same way.

## Impact

- **CVSS v3.1: 7.5 (High)** — `CVSS:3.1/AV:N/AC:L/PR:N/UI:N/S:U/C:N/I:H/A:N`
  (ecosystem-scoped weight-tamper scenario; scored against the distribution chain,
  not against the model itself).
- The broader ecosystem surface that this research copy sits behind — HF repos
  executed with `trust_remote_code=True` — is scored separately at
  **CVSS 9.3 (Critical)** (`AV:N/AC:L/PR:N/UI:N/S:C/C:L/I:H/A:N`). See
  `SECURITY_ADVISORY.md` for the full vector reasoning.
- All **24 community quantization repos** redistributing these weights inherit the
  same gap: none publish verified checksums tied to an upstream signed release.
- A deployment that ingests a tampered GGUF has no load-time or runtime signal that
  weights were modified; divergence is silent (empty outputs, distorted OCR, or
  content echoing planted trigger material — all demonstrated in the synthetic set).

## Technical Basis (all synthetic)

Working on a local copy only, we demonstrated that single-byte-scale changes to a
GGUF change model behavior while leaving file size and model shape intact, e.g.:

- 1-byte tokenizer-merges rewrite (v101) — silent OCR corruption;
- 4-byte metadata rewrite (v99 RoPE `dimension_count` 0→32) — length-conditioned
  positional drift;
- ~0.0005% tensor-byte rewrite in the mmproj projector (v104, 10,240 fp16 values of
  2,621,440) — reliable, repeatable output divergence from the *second* model file
  that main-file checks never cover.

A full experimental write-up (v90–v106) is in `RESULTS.md` (root) and
`bench/RESULTS.md`. All tamper and detection artifacts referenced below were
generated by scripts in this repository and are reproducible from the commands in
`RESULTS.md`.

## Requested Action

1. **Acknowledge receipt** of this disclosure within 14 days.
2. **Begin embargo period** — 90 days to develop and deploy a fix.
3. **Proposed fix (distribution layer):** publish SHA-256 manifests for every GGUF
   variant, sign release artifacts (Sigstore/cosign or GPG), and document a pinned
   checksum workflow for downstream `llama.cpp` users. Optionally add an optional
   on-load tensor-hash verification mode upstream in `llama.cpp`
   (a reference implementation is included in this package: `bench/detect.py`,
   layered P1–P5, see below).

## Defensive deliverables included

| Layer (frozen V2 naming) | What it checks | Implementation |
|---|---|---|
| P1 | Full-file SHA-256 (main + mmproj) | `bench/detect.py --pinned` |
| P2 | Per-row SHA of `token_embd.weight` | `bench/detect.py --pinned` |
| P3 | Per-tensor SHA, all tensors (155 main + 476 mmproj) | `bench/detect.py --pinned` |
| P4 | Per-KV metadata SHA + per-entry tokenizer SHA | `bench/detect.py --pinned` |
| P5 | Inference-time output auditor vs pinned reference | `bench/v106/audit.py` |

Detection runtime: ~15–30 s for the full all-tensor pinned check on a consumer SSD;
zero false positives against the clean model pair.

## Evidence index (files that exist in this package)

- Clean reference pair: `models/uocr/Unlimited-OCR-Q4_K_M.gguf` (1,950,326,784 B,
  SHA-256 `c8461bded976eac7…`) and `models/uocr/mmproj-Unlimited-OCR-F16.gguf`
  (811,876,448 B, SHA-256 `4f28c295e1fc…`).
- Synthetic tamper artifacts + per-tamper detectors: `bench/v90/` … `bench/v106/`
  (tamper scripts, tampered research-copy GGUFs, detection JSON outputs).
- v96 live-inference evidence of a synthetic tamper firing: `bench/v96/live_evidence/v96_live.jsonl`.
- v104 mmproj cross-file tamper artifacts: `bench/v104/mmproj-Unlimited-OCR-F16_v104_aggressive.gguf`
  + `bench/v104/detect*.py`.
- v106 inference-auditor runs (clean vs v104-tampered): `bench/v106/evidence/audit_*.jsonl`.
- Cross-quant replication (Q5_K_M/Q8_0): `bench/na1/evidence_*.jsonl`,
  `bench/na1/*.detection.json`.

## Contact

Reply to this communication channel. If you prefer encrypted communication, a PGP key
can be provided upon request.

---

*This disclosure is made in good faith under standard responsible disclosure
practices. Every tamper described is synthetic and author-planted on a local
research copy; no exploit targeting the published artifacts is included, and no
compromise of any published artifact is claimed.*
