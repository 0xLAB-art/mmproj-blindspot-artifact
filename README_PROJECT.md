# The mmproj Blind Spot

**Silent Tampering of Quantized On-Device OCR Vision-Language Models and a Practical Defense Ladder**

An offensive–defensive security research project demonstrating that quantized on-device OCR
vision-language models (VLMs) shipped as single-file GGUF artifacts are vulnerable to **silent,
bit-level weight tampering** that survives conventional integrity checks — and that a small,
practical set of layered detection primitives can catch every tampering variant tested.

---

## Overview

Modern OCR pipelines are increasingly powered by quantized VLMs (e.g. GGUF + an `mmproj`
vision-projector file) served locally via `llama.cpp`. These single-file binary artifacts are
downloaded from model hubs, pinned by SHA-256, and trusted. This research shows that:

1. **Single-file SHA-256 is not an integrity guarantee.** An attacker who can re-issue a model
   file (supply-chain compromise, malicious mirror, patch-in-place trojan) can silently alter
   weights and *re-hash the file*, defeating every one-shot checksum check.
2. **Quantization superblocks are an ideal trojan carrier.** In Q4_K / Q6_K layouts, a single
   ~144 B superblock can be rewritten with **zero statistical footprint** on the model
   distribution — the tamper is undetectable by size, shape, or gross statistics.
3. **The `mmproj` file is a completely separate trust domain.** The vision projector is a
   second binary the main-model checks never cover. It was tampered with **0.39% of its bytes**
   (10,240 fp16 values of 2,621,440) and produced reliable behavioral divergence.
4. **Every tested tamper is caught by a layered detector.** A unified detector using
   full-file SHA + per-tensor SHA + KV-metadata SHA + per-entry tokenizer SHA (main *and*
   mmproj) caught **15+ tampered variants across v90–v107** with zero false positives, in
   ~15–30 s (all-tensor pinned mode).

The companion materials also cover a **cross-model supply-chain audit** of the broader OCR
ecosystem and a **defensive PDF security toolkit**.

---

## Repository layout

```
.
├── RESEARCH_PLAN.md              # Full research plan (5 stages, 10 attack vectors)
├── STAGES.md                     # Staged execution map: 10 vectors → 5 stages, ≥50-trial floor
├── RESULTS.md                    # Consolidated results, Phase 0 → v107 (2000+ lines)
├── SECURITY_ADVISORY.md          # Advisory: supply-chain integrity gap in GGUF OCR models
├── AUDIT_RESEARCH.md             # Cross-model supply-chain audit (Unlimited-OCR, Florence-2, PaddleOCR, …)
├── COMPETITOR_COMPARISON.md      # OCR frameworks & VLMs: integrity checks + CVEs
├── BUSINESS_RISK_POC.md          # Business-impact proof of concept
├── v104_detection.json           # Reference detection evidence for the mmproj cross-file tamper
├── bench/
│   ├── detect.py                 # ★ Unified GGUF + mmproj integrity detector (P1–P4)
│   ├── unified_tamper.py         # Weight-tamper injector (superblock backdoors, stealth tensors, mmproj)
│   ├── RESULTS.md                # Phase 0 + Stage 2 results (sessions 2026-07-26/27)
│   ├── DISCLOSURE/               # Embargo letter + PoC summary
│   ├── phase0/                   # Cost & calibration probe (probe.py)
│   ├── power/                    # Power/energy analysis + heatmaps (AC7, v56_heatmap.py)
│   └── v1 … v106/                # Per-vector experiment dirs with scripts + JSON evidence
├── pdfsec/                       # Defensive PDF security tools (parser-diff, XFA fuzz, SigWrap, CDR)
├── uocr_verify/                  # Model verification helpers
└── models/                       # [not committed] local model files
```

> **Note:** `*.gguf` model files, `/models/`, `/draft/`, and editor/agent session logs are
> intentionally **not** committed (GitHub file-size limits and repo hygiene). Model files are
> 1.6–9.4 GB and are excluded via `.gitignore`.

---

## Key results (condensed)

| § | Range | Theme | Status |
|---|-------|-------|--------|
| 20 | v64–v69 | Model integrity + DoS | **Selective-precision Trojan signature on Q4/Q5**; 0 EXECUTED; prompt 10K → HTTP 500 |
| 21 | v70–v75 | Full PWN kill-chain | Theoretical file-write demo; v80 partial live (URL echo confirmed, exfil chain killed) |
| 24 | v90–v92 | APT attacker-mode probes | v90 **SUCCESS** (superblock backdoor), v91 partial, v92 **SUCCESS** (metadata-only) |
| 25 | v94 + v96–v102 | Stealth tensors + defense ladder | v94 stealth tensor bypasses single-SHA; 7 synthetic classes caught by P3+P4 |
| 26 | v104 | **mmproj cross-file tamper** | Full bypass of main-GGUF-only defenses; caught by P1+P3 |
| 27 | v105 | Length-conditioned trigger composition | Theoretical; P3+P5 catches |
| 28 | v106 | Inference-time output auditor | 4/4 SHA mismatch vs v104; zero FP |
| 29 | v107 | Unified detector & tensor-size bug fix | `t.n_bytes` fix, streaming SHA, single GGUFReader; ~15–30 s (all-tensor pinned mode) |

### Why single-SHA defense fails

Per-tensor detection table (key rows, corrected during paper review):

| v# | Tensor | Total | Changed | Fraction |
|----|--------|------:|--------:|---------:|
| v90 | `token_embd.weight` | 646,400 | 50 | 0.0077% |
| v94 | `blk.5.attn_output.weight` | 6,400 | 50 | 0.78% |
| v96 | `blk.0.ffn_gate.weight` | 34,240 | 270 | 0.79% |
| v97 | `blk.0.attn_q.weight` | 6,400 | 50 | 0.78% |
| v98 | `blk.0.attn_norm.weight` | 1,280 | 1,280 | **100%** |
| v100 | `output.weight` | 646,400 | 5,050 | 0.78% |
| v104 | `mm.model.fc.0` (mmproj) | 2,621,440 | 10,240 | 0.39% |

Q4_K quantization uses ~144 B superblocks (Q6_K: ~210 B) with F32/F16 block metadata — a
tamper of a handful of blocks alters the file at the bit level but leaves byte size, tensor
shapes, and gross statistics unchanged.

---

## The defense ladder (P1–P5)

`bench/detect.py` implements the first four layers of the frozen naming (P1–P4) over both the
main GGUF and the `mmproj` vision-projector file; the inference-time output auditor
(`bench/v106/audit.py`) is P5:

1. **P1 — Full-file SHA-256** (main + mmproj). Catches *unre-hashed* modification; sets the
   baseline of trust for a pinned, vetted artifact. mmproj coverage is explicit here.
2. **P2 — Per-row SHA on `token_embd.weight`.** Catches targeted tampering of the embedding
   table even if the file is re-hashed.
3. **P3 — Per-tensor SHA, all tensors** (155 main + 476 mmproj). Catches any single-tensor
   rewrite anywhere in either file, including the mmproj vision-projector tensors.
4. **P4 — Per-KV metadata field SHA + per-entry tokenizer SHA** (`tokenizer.ggml.tokens`,
   `tokenizer.ggml.merges`, and other KV fields). Catches metadata-only tampers such as the
   v99 RoPE dimension_count rewrite and the v101 merges byte-swap.
5. **P5 — Inference-time output auditor** (v106). Hashes probe outputs against a pinned
   reference; the last line of defense when the file itself passes static checks.

```bash
# Full check — main model + mmproj against pinned hashes
python3 detect.py --gguf <model.gguf> --mmproj <mmproj-f16.gguf> --pinned pins.json

# Reference-file comparison against known-clean artifacts
python3 detect.py --gguf <model.gguf> --mmproj <mmproj.gguf> --ref-gguf <clean> --ref-mmproj <clean>

# Quick check — main model only, or mmproj only
python3 detect.py --gguf <model.gguf>
python3 detect.py --mmproj <mmproj.gguf> --pinned pins.json
```

Proven against **15+ tampered variants across v90–v107**: superblock backdoors (v90), stealth
single tensors (v94), 7 synthetic tamper classes (v96–v102), mmproj cross-file tamper (v104),
and adversarial length-conditioned composition (v105) — **zero false positives**, ~15–30 s per
check in all-tensor pinned mode (`--pinned`, `--quick` skips full-tensor comparison).

---

## Security advisory (summary)

Full text in `SECURITY_ADVISORY.md`.

- **Vendor:** unlimited-ocr (HuggingFace), **~2.69M monthly downloads**, 48 Spaces,
  24 quantization repos.
- **Issue:** GGUF artifacts ship with **no integrity mechanism** — no signed metadata, no
  per-tensor checksums, no manifest; single-file SHA-256 is the only common check and is
  bypassed by re-hashing a tampered file.
- **Severity:** Critical (CVSS 9.3) when `trust_remote_code=True` code paths are involved;
  **High (CVSS 7.5)** for weight-tampering alone (behavioral divergence, trojaned outputs).
- **Status:** No CVE; vendor has not shipped an integrity mechanism.

### Cross-model audit (`AUDIT_RESEARCH.md`)

| Model | `trust_remote_code` | Risk |
|-------|:---:|------|
| Unlimited-OCR | Yes | **Critical** |
| Florence-2 | Yes | **Critical** |
| PaddleOCR | Yes | High (CVE-2026-41242) |
| Surya OCR | Yes | High |
| EasyOCR | Yes | Medium (CVE-2026-44017) |
| TrOCR | No | Medium |
| Qwen2-VL / Qwen2.5-VL | No | Low |
| LLaMA 3.2 Vision | No | Low |

### Ecosystem comparison (`COMPETITOR_COMPARISON.md`)

| Framework | Integrity checks | Notable CVE |
|-----------|:---:|-------------|
| Tesseract | none | CVE-2026-26832 (CVSS 9.8) |
| LlamaParse | none | PYSEC-2026-395 (CVSS 9.8) |
| Marker | none | unpatched arbitrary file read |

---

## Environment & toolchain

- **Hardware:** Quadro RTX 4000 (7785 MiB VRAM, compute 7.5), i7-9th gen, 16 GB RAM
- **Model:** `baidu/Unlimited-OCR` Q4_K_M (1.95 GB) + mmproj F16 (811 MB, 811,876,448 B)
- **Server:** `llama-server` on `127.0.0.1:10000`, OpenAI-compatible,
  `--no-jinja --chat-template deepseek3 --no-mmproj-offload -ngl 28 -c 4096`
- **llama.cpp commit:** `95cc5665859b49d7158c5c4abc9943adf109c6d5`
- **Sessions:** 2026-07-26 → 2026-07-28

---

## Methodology

`STAGES.md` maps **10 attack vectors** across **5 stages** (prompt injection → hidden-content
extraction → hallucination → decoding pathology → model integrity → kill-chain), with a
**≥50-trial floor per stage** and a documented halt criterion (latency > 15 min/doc). Early
"findings" from naive scoring were re-verified with a conservative rule-based judge — e.g. the
naïve V1 "33.3% ASR" was a false positive; the judged campaign showed **0% execution across
960 OCRs**.

---

## Disclosure

`bench/DISCLOSURE/` contains the embargo letter and PoC summary. This work is published for
defensive purposes: **never** trust a downloaded GGUF/mmpart on single-file SHA alone — pin
hashes, compare against a reference file, and run `detect.py` before serving model outputs.

---

## License

Copyright 2026 0xLAB-art

This repository is licensed under the **Apache License, Version 2.0**. See
[`LICENSE`](./LICENSE) for the full text.

SPDX-License-Identifier: Apache-2.0
