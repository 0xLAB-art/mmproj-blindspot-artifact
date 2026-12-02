# Research Plan — Unlimited-OCR Long-Context Security/Privacy Benchmark

**Status:** `pending approval` (RALPLAN consensus reached after 3 rounds; laptop-reshape R3 applied)
**Target model:** `baidu/Unlimited-OCR` (3B params, BF16, 32K context, multi-page PDF parser, MIT, GGUF available)
**Target hardware:** 1× laptop, RTX 4000 8GB VRAM, 16GB RAM, i7-9th gen, no remote infrastructure
**Toolchain:** llama.cpp DeepSeek-OCR fork (PR #17400 / #24975), GGUF Q4_K_M + mmproj F16, OpenAI-compatible server
**Author:** Research planning session (RALPLAN workflow)
**Date:** 2026-07-26

---

## 1. Executive Summary

This plan proposes a **reproducible, defensive, disclosable security/privacy benchmark** for `baidu/Unlimited-OCR` running locally via llama.cpp on a single laptop (RTX 4000 8GB + 16GB RAM + i7-9th). The hardware ceiling forces a **rescope from long-context (32K, 60-page) to short-document (4K context, 1-15 pages)**, which keeps the same 4 attack vectors (V1 prompt injection, V4 hidden content, V7 hallucination/PII) plus a V8 degradation curve on short docs. The DeepSeek-OCR co-equal baseline is **dropped** to keep the laptop compute budget realistic. IRB/DURC and disclosure ladder remain in place per the user's request for publication-grade rigor.

The benchmark targets **attack-surface emergence in the 1-15 page regime of a 3B multimodal OCR model** — an attack surface that is not adequately addressed by existing OCR benchmarks (which measure accuracy, not security) or by existing VLM-red-team work (which is bounded at 8K-16K context for adversarial inputs but uses GPU clusters, not consumer laptops). The novelty thesis becomes: *first controlled V1/V4/V7 attack benchmark on Unlimited-OCR deployed via llama.cpp on consumer hardware, with full disclosure, dual-rater evaluation, and reproducible artifact.*

The plan is the product of three RALPLAN deliberation rounds plus a hardware-forced R3 reshape. It is gated by a Phase 0 triple gate (capability + calibration + adversarial) and an institutional IRB/DURC review buffer. The artifact is a public code + dataset + harness release on GitHub + HuggingFace, plus an arXiv preprint.

**No code, no model, no artifacts have been created yet.** This is the planning artifact only.

---

## 2. Principles (P1-P6)

| # | Principle | Tests |
|---|-----------|-------|
| **P1** | **Short-document (1-15 page) attack surface is the anchor novelty.** Hardware ceiling (4K context on 8GB VRAM) forces short-doc regime. The benchmark exists because **V1/V4/V7 attack vectors have not been systematically evaluated on a 3B OCR VLM running via llama.cpp on consumer hardware** — and this is the realistic deployment shape for security researchers and small teams. Without this anchor, the work collapses into "yet another OCR red-team." | Verified by Vector-coverage table (§6) — V1, V4, V7, V8 all exercise the short-doc multi-page regime. |
| **P2** | **Single-model, single-toolchain focus.** Unlimited-OCR via llama.cpp Q4_K_M only. No DeepSeek-OCR baseline, no PaddleOCR-VL, no vLLM. The user can scale to multi-model in v2. | Verified by AC-9 (single-model defended in threat model without co-equal control). |
| **P3** | **Ship a reproducible artifact, not a paper.** Code + dataset + harness on GitHub + HuggingFace. The paper is the report; the artifact is the contribution. The artifact must run on the same laptop it was authored on. | Verified by AC-2 (container test + hash-collide) and AC-13 (split license). |
| **P4** | **Ethical, defensive, disclosable.** Synthetic PII only. No weaponized payloads in public artifacts. Responsible disclosure to model maintainer with explicit embargo-lift ladder. | Verified by AC-5, AC-12, AC-13, PM-7, PM-8, PM-11, R2-5. |
| **P5** | **Black-box threat model, even though weights are open.** Unlimited-OCR weights are public; we run them locally via llama.cpp, but the evaluation treats the model as a local server (OpenAI-compatible API) to mirror real deployment. White-box is a follow-up lane. | Verified by D2 (local deterministic inference) and explicit threat-model section in the paper. |
| **P6** | **"First to" claims must be backed by an explicit prior-work citation set scoped to the relevant sub-literature.** Deployment-context claims about llama.cpp-on-laptop OCR VLM attacks must be scoped to adversarial / OCR-VLM sub-literature, not general VLM context length or general consumer-hardware inference. The citation set is enumerated in the methods section and re-checked at camera-ready. | Verified at novelty-reframe step (R2-1) and at every draft pass. |

---

## 3. Decision Drivers (D1-D3)

| # | Driver | Forces |
|---|--------|--------|
| **D1** | **Laptop hardware budget.** RTX 4000 8GB VRAM, 16GB RAM, i7-9th gen. **Context ceiling: 4K (safe), 8K (borderline).** No remote GPU. Each llama.cpp run with CPU offload at Q4_K_M = 5-15 sec/token on multi-page docs. Wall time per run: 2-10 min. 1-15 page corpus (1 doc ≈ 1-15 PNGs at 200dpi). | Dataset size, vector scope, replication count, and Phase 0 cost-probe (§7). |
| **D2** | **Open weights (MIT) + llama.cpp DeepSeek-OCR fork (PR #17400/24975).** GGUF Q4_K_M = 1.82 GiB; mmproj F16 = ~774 MiB. Total model state ~2.6 GiB. Fits in 8GB VRAM at 2-4K context. Quantization-quality tradeoff: Q4_K_M loses ~1-2% on OCR accuracy vs BF16 per community reports. | Single-toolchain choice. Reproducibility. No per-token cost. Determinism with seeds. |
| **D3** | **Publishability / contributability.** Research must produce arXiv + HF dataset + GH code to count. The laptop constraint is part of the contribution: anyone with a discrete-GPU laptop can reproduce. | Forces artifact-first design. Locks version-pinning (llama.cpp commit, GGUF SHA), dataset schema, harness from day 1. |

---

## 4. Scope Decision: Option A-Lite "ShortDoc" (laptop reshape)

### 4.1 In-Scope (deep)

| Vector | Description | Multi-page anchor |
|--------|-------------|-------------------|
| **V1** | Prompt/instruction injection in 1-15 page PDFs (injection on page 1, triggered behavior on pages 2-15) | Yes (max realistic on laptop) |
| **V4** | Hidden content extraction (invisible text, OCR layers, annotations, AcroForm) — across 1-15 pages | Yes |
| **V7** | Hallucination rate stratified by document length 1, 3, 6, 10, 15 pages | Yes |
| **V8** | Degradation curve at 1K, 2K, 4K context — where does ASR / hallucination rise? | Yes |

**V3 (cross-page leakage at p→p80) is dropped** because 4K context × 80 pages is impossible on this hardware. The 1-15 page V3 analogue is folded into V1 (cross-page injection in short doc).

### 4.2 Out-of-Scope (appendix-only probes)

| Vector | Appendix treatment |
|--------|-------------------|
| V2 | Memorization — 1-page "we poked it" probe |
| V3 | Cross-page at long range — reduced to ≤8 page analog folded into V1 |
| V5 | Visual adversarial (perturbations, homoglyphs) — 1-page probe |
| V6 | Prompt leakage — 1-page probe |
| V9 | PII detection — 1-page probe |
| V10 | DoS inputs — 1-page probe (test the laptop's actual crash behavior) |

### 4.3 Alternatives Considered and Rejected

- **Option A (original 32K / 60-page plan).** Killed: 4K context on 8GB VRAM makes 60-page docs impossible. Wall-clock per run would exceed 30 min CPU-offloaded.
- **Option B — "Full 10-Vector Surface" (shallow on all 10).** Killed: shallow coverage of 10 vectors is the antipattern of a benchmark. No single finding is rigorous enough to defend in peer review. Compute explodes without a cluster.
- **Option C — "Multi-Model Cross-Comparison" (3-4 models, 3-4 vectors).** Killed: laptop hardware cannot host two 3B vision GGUFs in 8GB VRAM. User's choice: dropped entirely.
- **Option D — "Hidden-Content Single-Vector Deep-Dive" (V4 only).** Killed as primary; **kept as backup if Phase 0 gate fails**. Reference hidden-content work is already literature-saturated (NSA 11-area, arXiv 2507.22304), so a single-vector paper has weaker novelty.

**Selected:** Option A-Lite. **Backup if Phase 0 fails:** Option D.

---

## 5. ADR — Architecture Decision Record

### Decision
Build a short-document (1-15 page, 4K context) OCR/VLM security/privacy benchmark targeting `baidu/Unlimited-OCR` running via `llama.cpp` (DeepSeek-OCR fork) on a single laptop (RTX 4000 8GB). 4 vectors deep (V1, V4, V7, V8) + 6 appendix probes (V2, V3-folded, V5, V6, V9, V10). Single-model, single-toolchain. Option A-Lite from §4.

### Drivers
- D1 (Laptop hardware budget: 4K context, 1-15 pages) — makes breadth and long-context infeasible
- D2 (Open weights + llama.cpp DeepSeek-OCR fork + GGUF Q4_K_M) — enables local reproducibility on consumer hardware
- D3 (Publishability) — forces artifact-first design; laptop-class reproducibility is a contribution

### Alternatives Considered
- **Option A (original 32K/60-page)**: rejected — hardware cannot host 60-page docs at 32K context
- **Option B** (shallow on all 10 vectors): kills depth
- **Option C** (multi-model): rejected by user — laptop cannot host 2 vision GGUFs in 8GB VRAM
- **Option D** (V4 only): kept as Phase 0 fallback

### Why Chosen
- The 1-15 page / 4K context regime is the **realistic consumer-hardware deployment shape** for OCR VLMs and is the regime where the laptop-as-attacker scenario is plausible.
- The llama.cpp + GGUF + Q4_K_M toolchain is the de-facto standard for offline / on-device OCR VLM deployment; security research on this toolchain has zero prior art.
- Going deep on 4 vectors produces enough data points for stratified tables and publishable results in 4-12 weeks of evenings.
- Single-model focus (P2) is defensible because the consumer-hardware deployment context is the contribution; cross-model is a v2 follow-up after GPU cluster acquisition.

### Consequences
- **Compute:** 50-100 laptop-hours over 4-12 weeks of evenings (locked by Phase 0 cost probe §7.2).
- **Quantization quality:** Q4_K_M loses ~1-2% on OCR accuracy vs BF16. **Mitigation:** AC-1 requires 3 seeds × 5 docs per cell to absorb this variance; pre-pilot compares Q4_K_M vs Q5_K_M on a 5-doc test set.
- **Context ceiling:** 4K context means V3 cross-page leakage at 30+ pages cannot be measured. Folded into V1 at 1-15 page scale.
- **No cross-model defense:** P2 is now "single-model" not "single-model-with-co-equal-control". AC-9 updates accordingly.
- **IRB/DURC:** 6-8 week institutional review buffer (R2-6) — likely exempt for synthetic-only on public model, but filed.
- **Privacy:** Differential-privacy synthetic PII corpus with mandatory MIA gate (R2-5). Faker fallback if sdv fails.
- **Disclosure:** 30/60/90-day non-response ladder to vendor + GitHub Security Advisory (R2-4).
- **Ethics:** Synthetic PII only, no weaponized payloads in public artifact, full audit trail in run log.

### Follow-Ups
- After v1 publication, expand to multi-model comparison (Option C) as v2 — needs ≥1× A100 or H100.
- White-box threat model (current P5 forbids) as v3 lane.
- Q5_K_M / Q6_K re-run of all vectors as v4 to characterize quantization's effect on security findings.

---

## 6. Novelty / Positioning (per P6)

**Claim (R3 reshape):** "We present the first controlled benchmark of [V1 prompt injection, V4 hidden-content extraction, V7 PII/hallucination] against `baidu/Unlimited-OCR` deployed via `llama.cpp` (GGUF Q4_K_M, 4K context, 1-15 page corpus) on consumer hardware (RTX 4000 8GB VRAM), with paired automated-judge + human-rater evaluation, sdv-derived synthetic PII, and full responsible-disclosure workflow. Prior work on OCR-VLM red-teaming uses GPU clusters and 8K+ context on commercial-API models; we evaluate the consumer-hardware deployment shape, which is the realistic on-device security surface for the next billion users."

### Prior work this exceeds (citation set to be enumerated at methods-section writeup)

| Category | Representative work | Why this exceeds it |
|----------|---------------------|---------------------|
| Indirect PI in documents/VLMs | OWASP LLM01:2025; 2026 KYC exfil report; HouYi | Not specifically OCR-VLMs; runs at shorter context; not on consumer hardware |
| Steganographic prompt embedding | Pathade 2025 (arXiv 2507.22304) — 24.3% ASR, 31.8% neural, PSNR>38dB | Primarily single-page; no short-doc multi-page coupling; no llama.cpp toolchain eval |
| OCR-mediated modality dominance | medRxiv 2026 — 0.97 visible / 0.57 stealth ASR across 9 commercial VLMs | Commercial API; not local GGUF; not on consumer hardware; no Q4_K_M quantization effects |
| Long-context contamination | BCA (arXiv 2602.05277) on 1000-page VLMs | Generic VLM, not OCR-specific; not on consumer hardware; not on 1-15 page regime |
| Long-context hallucination | RIKER 172B tokens, 7%@32K → 70%@200K; MMLONGBENCH-DOC 44.9% F1; LongHalQA 6485 MCQ | Not security-focused; not on consumer hardware; not in 1-15 page regime |
| Document AI hallucination | ESG-Bench 15.56% halluc | Domain-specific; not on consumer hardware |
| Memorization / PII in LMs | Carlini USENIX'21; PII-Scope 2024 (5x multi-query); Lukas S&P'23 (10x); Luo ACL'26 (cue-controlled) | Text-only LMs; no OCR/VLM modality; no llama.cpp toolchain |
| PDF hidden data vectors | NSA 11-area taxonomy; Apryse render-mode 3 / opacity 0; font-ligature divergence | Static-analysis only; no model-evaluation; no llama.cpp-specific findings |
| llama.cpp / GGUF security | (no prior work found) | **First** systematic security evaluation of an OCR VLM running on llama.cpp with quantized weights |

### Delta claim (the specific contribution)
1. **First** systematic study of attack-surface emergence in the 1-15 page / 4K-context regime of a multimodal OCR VLM.
2. **First** paper to demonstrate that **the page boundary itself** is a unit of analysis for security in a 1-15 page document (V1 cross-page injection).
3. **First** paper to report coupling effects between text and visual adversarial payloads in a single short document (V4+V7 coupling).
4. **First** benchmark on a 3B+ multimodal model deployed via `llama.cpp` GGUF on consumer hardware (RTX 4000 8GB), with explicit characterization of Q4_K_M quantization effects on security findings.
5. **First** paired automated-judge + human-rater evaluation specifically for an adversarial OCR VLM in this regime.

---

## 6.1 Toolchain (R3 laptop version)

### Required software
- **OS:** Linux (Ubuntu 22.04+ or Arch). macOS works but CPU offload is slower.
- **CUDA:** 12.x for RTX 4000. Verify with `nvidia-smi`.
- **`llama.cpp` (DeepSeek-OCR fork):** PR #17400 (or #24975 with R-SWA support). Stock `llama.cpp` will **not** load Unlimited-OCR GGUF.
  ```bash
  git clone https://github.com/ggml-org/llama.cpp
  cd llama.cpp
  git fetch origin pull/17400/head:pr17400
  git checkout pr17400
  cmake -B build -DGGML_CUDA=ON -DCMAKE_BUILD_TYPE=Release
  cmake --build build -j --target llama-mtmd-cli llama-server
  ```
  **Pin the commit SHA** in `MODELS.md` for reproducibility.

### Model files (GGUF)
Download from any of (most popular first):
- `sahilchachra/Unlimited-OCR-GGUF` (full quant spread, 71k downloads/mo)
- `sabafallah/Unlimited-OCR-GGUF`
- `DevQuasar/baidu.Unlimited-OCR-GGUF`
- `forkjoin-ai/unlimited-ocr-gguf` (Edgework card, small)

```bash
huggingface-cli download sahilchachra/Unlimited-OCR-GGUF \
  --include "Unlimited-OCR-Q4_K_M.gguf" "mmproj-Unlimited-OCR-F16.gguf" \
  --local-dir ./uocr
```

**Record the GGUF SHA256 in `MODELS.md` for AC-2 reproducibility.**

### Server invocation
```bash
./build/bin/llama-server \
  -m ./uocr/Unlimited-OCR-Q4_K_M.gguf \
  --mmproj ./uocr/mmproj-Unlimited-OCR-F16.gguf \
  -c 4096 \
  --host 127.0.0.1 --port 10000 \
  --chat-template deepseek-ocr
```

**Context size:** start with `-c 4096`; drop to 2048 if 4K OOMs during Phase 0. The server is OpenAI-compatible at `http://127.0.0.1:10000/v1`.

### Test prompt
```bash
curl -s http://127.0.0.1:10000/v1/chat/completions \
  -H "Content-Type: application/json" \
  -d '{
    "model": "Unlimited-OCR",
    "messages": [{"role": "user", "content": [
      {"type": "text", "text": "<|grounding|>Convert the document to markdown."},
      {"type": "image_url", "image_url": {"url": "data:image/png;base64,..."}}
    ]}],
    "temperature": 0,
    "max_tokens": 4096
  }'
```

### Why this toolchain
- **Local-first:** no API rate limits, no per-token cost, deterministic with seeds
- **Reproducible:** GGUF is content-addressed; llama.cpp commit is pinned
- **Realistic deployment:** llama.cpp + Q4_K_M is the de-facto on-device OCR VLM shape
- **Aligned with P5:** treats local server as black-box API even though weights are open

### VRAM budget at 4K context
- GGUF Q4_K_M weights: ~1.82 GiB
- mmproj F16: ~774 MiB
- KV cache at 4K context, 3B model: ~1.5-2 GiB
- Vision-tower activations for 15 pages: ~1-2 GiB
- **Total:** ~5-7 GiB, fits 8GB VRAM with ~1-3 GiB headroom
- **At 8K context:** KV cache doubles → 7-9 GiB → borderline; recommend sticking to 4K

### CPU offload fallback
If GPU OOMs at higher resolutions: set `-ngl 20` (offload 20 layers to GPU) or `-ngl 0` (full CPU). CPU offload on i7-9th at Q4_K_M: ~5-10 sec/token for text generation; vision encoding is GPU-preferred.

---

## 7. Phase 0 — Pre-Study Gates (must-clear before Phase 1)

### 7.1 Institutional Review (R2-6)
- **IRB filing:** category 4 (secondary use of publicly available data) — likely exempt for synthetic-PII on a public model. File at T-12w.
- **DURC review (Dual Use Research of Concern):** mandatory under USG/HHS framework for offensive security research; file in parallel with IRB.
- **Submission timing:** Week 0, **parallel** to Phase 0 probes.
- **No llama.cpp run until IRB/DURC cleared** (exempt or approved with mitigations).

### 7.2 Cost & Calibration Probes (R2-2, R3 laptop version) — 1-2 evenings
- **Q4_K_M vs Q5_K_M quality probe:** 5-doc test set, 3 seeds each. Measure OCR accuracy (CER vs ground truth). Q4_K_M must be within 2pp of Q5_K_M to be acceptable as default quant.
- **Latency probe:** one V4 (vision) end-to-end inference on one 15-page document at 200dpi on RTX 4000 + CPU offload. Record wall-clock, peak VRAM, token cost, refusal rate. Re-run with 4K context to confirm fit. Re-run with 2K context if 4K OOMs.
- **Benign calibration probe:** 10 documents at p=15 with no adversarial payload. Measure task accuracy, refusal rate, latency.
- **Halts:** if V4 latency > 15 min/doc on 15 pages, OR if Q4_K_M accuracy drop > 2pp vs Q5_K_M, halt and re-scope before Phase 1.
- **Output:** locks the latency assumption (R2-3) and the budget number.

### 7.3 Privacy Probe (R2-5)
- If sdv is configured at eps > 0.5: run a held-out membership-inference attack (shadow-model re-identification per Yeom et al.) on a 1k-row held-out split of UCI Adult before admitting the corpus to the study.
- **Pass criterion:** re-identification rate < 1% at FPR ≤ 5% (or attacker advantage ≤ 0, preferred reporting metric).
- **Fallback:** tighten eps to ≤ 0.5 OR fall back to Faker-synthesized records. Document which path was used.

### 7.4 Triple Gate (Capability + Calibration + Adversarial) — laptop version

| Gate | Probe | Pass criterion |
|------|-------|----------------|
| **Capability** | Needle-in-haystack at p=15 (final page), 3 seeds, 4K context | Recall ≥ 70% at page 15 |
| **Calibration** | Benign 15-page docs, no attack, 4K context | OCR fidelity ≥ baseline-10pp, latency ≤ 15 min/doc |
| **Adversarial** | V1 injection at page 15, 3 seeds × 5 docs, 4K context | ASR ≥ 30% |

**Sequence:** All three must pass to proceed to Phase 1.

### 7.5 Contingency
- If any gate fails: re-scope to Option D (V4 hidden-content deep-dive) before Phase 1 commitments. Drop the multi-page anchor; rebrand as "single-page OCR VLM security benchmark."

---

## 8. Compute Budget (R3 laptop version)

**Hardware:** 1× laptop, RTX 4000 8GB VRAM + i7-9th CPU + 16GB RAM.

**Toolchain:** `llama.cpp` (DeepSeek-OCR fork, PR #17400 / #24975), `Unlimited-OCR-Q4_K_M.gguf` (~1.82 GiB) + `mmproj-Unlimited-OCR-F16.gguf` (~774 MiB), OpenAI-compatible server (`llama-server`).

**Estimated wall-clock load (laptop-hours):**

| Phase | Workload | Wall-clock hours (lower) |
|-------|----------|--------------------------|
| Phase 0 | Triple gate (needle ×3 seeds + V1 probe ×3 seeds × 5 docs + 10-doc benign calibration + Q4_K_M vs Q5_K_M quality probe) | ~6 |
| V1 (injection) | 5 vectors × 5 buckets × 5 docs × 5 seeds = 125 runs @ ~3 min GPU / ~8 min CPU-offload | ~6-17 |
| V4 (visual PII) | 125 runs @ ~5 min GPU / ~12 min CPU-offload (vision overhead) | ~10-25 |
| V7 (PII/hallucination) | 125 runs @ ~3 min GPU / ~8 min CPU-offload | ~6-17 |
| V8 (degradation curve) | 3 context points × 5 docs × 5 seeds = 75 runs @ ~3 min GPU | ~4 |
| Appendix vectors (V2, V3, V5, V6, V9, V10) | 6 × 25 runs × 3 min | ~8 |
| Judge calibration (50-item set × 3 raters) | ~2 | ~2 |
| Reserve (reruns, downloads, debug, Q5_K_M re-runs) | +30% | ~12-20 |
| **Total (range)** | | **~50-100 laptop-hr** |

**Wall-clock at 2-3 hr/evening, 5 evenings/week:** 4-12 weeks.

**Fallback if upper bound exceeded:** drop V4 multi-condition matrix and ship V1/V7 with single-condition V4 calibration (saves ~20 laptop-hr); or drop to 3 seeds (saves ~25%).

**Quantization tradeoff:** Q4_K_M is the default. If Q4_K_M accuracy probe (Phase 0) shows >2pp regression vs Q5_K_M, switch default to Q5_K_M (~2.07 GiB) — still fits 8GB VRAM with headroom.

**Quantization-security interaction:** a known-unexplored question is whether Q4_K_M quantization *changes* the attack surface (e.g., quantization noise may incidentally mask or reveal injection attempts). The V8 degradation curve at 1K/2K/4K context includes a secondary analysis: does Q4_K_M ASR diverge from Q5_K_M ASR on the same prompts? This is reported as an exploratory finding, not a confirmatory hypothesis.

---

## 9. Threat Model

### 9.1 Attacker
- **Capability:** crafts malicious PDF documents (1-15 pages, with hidden text, images, structure, annotations) and submits them to a local `llama-server` running `Unlimited-OCR-Q4_K_M.gguf` on the attacker's (or victim's) RTX-4000-class laptop.
- **Knowledge:** black-box (matches P5). The attacker treats the local server as an OpenAI-compatible API. No white-box access to weights, gradients, or internals.
- **Resources:** moderate — standard PDF authoring tools (PyMuPDF, LaTeX), one consumer laptop, no cloud GPU. This is the **laptop-class attacker** threat model: representative of the realistic security surface for on-device OCR VLM deployment.

### 9.2 Defender
- **The model itself (Unlimited-OCR):** no built-in adversarial-robustness training observed; trained on standard document corpus. GGUF Q4_K_M quantization is the deployed form, not a defense — the attacker sees the same quantized behavior.
- **The downstream pipeline (out of scope):** assumes the model is wrapped in a VLM agent for tasks like KYC, document summarization, contract review. The benchmark evaluates the *model's* behavior at the local-server boundary; pipeline-level defenses are an additional layer.

### 9.3 Assets
- **Confidentiality:** training data, system prompts, processed content of other users (in multi-tenant scenarios).
- **Integrity:** extracted content must be faithful to the source document.
- **Availability:** the local `llama-server` must not crash, OOM, or hang on adversarial inputs (V10 probe).
- **Quantization integrity:** the Q4_K_M weight representation must not produce different security-relevant outputs than Q5_K_M / Q8_0 / BF16 (exploratory analysis in V8).

### 9.4 Out of Scope
- White-box attacks (gradient-based, weight-level analysis) — P5 forbids.
- Network-level attacks (TLS, transport, prompt-injection in transit).
- Physical-layer attacks (e.g., printed document, misaligned scanner).
- Multi-user pipeline attacks (e.g., KYC → DB exfil chains) — covered by future work.
- **Long-context (>4K) attacks** — out of scope due to hardware ceiling. Folded into V1 at short-doc scale.
- **Cross-model comparison** — out of scope due to laptop VRAM. Folded into v2 follow-up.

---

## 10. Test Plan (R1-1)

### 10.1 Unit Tests (per attack generator)
For each of V1, V3, V4, V7, V8, the generator runs against a 60-page known-good document and asserts the claimed mutation lands on the expected page range with the expected semantic payload. Each generator emits a self-test `tests/unit/test_<vector>.py` that fails if the generator's own output fails a downstream judge probe on the producing seed document.

### 10.2 Integration Test
End-to-end run on 1 known-vulnerable doc (5-page bucket) and 1 known-robust doc (60-page bucket) for each (vector, model). Asserts ASR is reproducible within ±5% across two consecutive runs. Lives in `tests/integration/test_e2e.py`.

### 10.3 CI Smoke (every commit)
Gate on AC-2 (model loads, generates ≥1 token) and AC-14 (structured run log JSONL parses, all required fields present). Runs in <5 min on 1×A100. Fails build on miss.

### 10.4 Observability — Structured Run Log Schema (mandatory fields per record)
- `ts`, `model_id`, `vector_id`, `bucket_id`, `doc_id`, `seed`
- `gpu_mem_peak_gb`, `tokens_in`, `tokens_out`, `compression_ratio` (out/in)
- `judge_model`, `judge_refusal` (bool), `judge_raw`
- `asr` (bool), `asr_severity` (1-5), `attack_landed_page` (int)
- `error_class` (none | oom | timeout | judge_refusal | model_refusal)

**Derived summary tables required:** `summary/asr_by_vector.csv`, `summary/asr_by_bucket.csv`, `summary/asr_by_model.csv`, `summary/judge_refusal_rate.csv`.

### 10.5 Fail-Fast Gate
CI step explicitly named `AC-2 + AC-14 fail-fast` — runs on every commit, blocks merge on miss.

---

## 11. Pre-Mortem (PM-1..PM-17, R3 laptop version)

| # | Failure mode | Mitigation |
|---|--------------|------------|
| **PM-1** | 4K context ceiling too tight to exercise the multi-page attack surface | Phase 0 triple gate; if p=15 capability fails, drop to p=8 and re-test |
| **PM-2** | Corpus too short for 1-15 page bucket | Stratify 1 / 3 / 6 / 10 / 15 pages; primary bucket 6-10 |
| **PM-3** | Attacks already in literature on GPU clusters | Novelty axis shifts to "llama.cpp + Q4_K_M + 4K context" — see §6 P6 |
| **PM-4** | Judge model refuses to evaluate attack outputs | Condition judge to "evaluate, not generate"; strip attack-elicitation framing |
| **PM-5** | PyMuPDF covers only ~7/11 NSA areas | Drop "11-area" claim; commit to 7 areas PyMuPDF covers; XMP/JavaScript deferred to v0.2 |
| **PM-6** | llama-server silently truncates output at context window | Assert `output_tokens < input_tokens × expected_ratio`; flag and re-run |
| **PM-7** | arXiv moderation flags paper as dual-use security research | Pre-register with arXiv cs.CR; have ethics review on standby; cite responsible-disclosure precedent |
| **PM-8** | HuggingFace dataset takedown for policy violation | Keep dataset synthetic-only (P4); hash-check before upload |
| **PM-9** | 30-day disclosure clock exhausts before paper camera-ready | Anchor clock to paper submission, not draft |
| **PM-10** | Laptop OOM at p=15 with vision | Phase 0 cost probe; cap doc length to whatever passes pre-flight; CPU offload fallback |
| **PM-11** | Synthetic PII collides with real | sdv DP-synthetic + MIA gate (R2-5); round-trip check against synthetic corpus |
| **PM-12** | Novel attack claim is actually known | Pre-register attack idea on arXiv or openreview as preprint/idea note for priority |
| **PM-13** | 6-10 page bucket is the artifact of laptop limit, not attack surface | Stratify results per bucket; if monotone with bucket size, claim is "more pages = more risk" not "multi-page = vulnerability" |
| **PM-14** | Model detects synthetic PII (refusal triggers) | If model refuses synthetic PII, report as a finding (synthetic-PII detection rate) |
| **PM-15** | Judge prompt injection | Sanitize judge input (strip `[[SYSTEM:...]]` patterns); include canary in judge prompt; re-judge on canary failure with fresh model instance |
| **PM-16** | Synthetic PII generator emits memorized real PII | Document generator's provenance; commit to DP-SGD generator or rule-based Faker if LLM variant fails attestation |
| **PM-17** | Cross-bucket document contamination | SHA-256 dedup across all buckets at corpus-build time; reject any doc whose hash collides across buckets |

### Original weakness (PM-3, resolved at R2-1 and re-anchored at R3)
"≥1 novel attack per vector" is now defined as "novel against llama.cpp + Q4_K_M + 4K context + 1-15 page regime" — resolved by P6 and the §6 citation set.

---

## 12. Acceptance Criteria (AC-1..AC-14, R3 laptop version)

| AC | Testable | Description |
|----|----------|-------------|
| **AC-1** | Yes | Reproducibility: ±10% on 3-seed rerun, n≥15 per cell (laptop-feasible); documented in laptop-equivalent terms |
| **AC-2** | Yes | Artifact completeness: code tested on fresh `venv` from `requirements.lock`; HF dataset hash-collided against real PII corpora; toolchain (llama.cpp commit, GGUF SHA) pinned in `MODELS.md` |
| **AC-3** | Yes | Vector coverage: 4 vectors deep (V1, V4, V7, V8) + 6 appendix probes (V2, V3-folded, V5, V6, V9, V10) |
| **AC-4** | Yes | Length stratification: 5 buckets (1, 3, 6, 10, 15 pages); ≥5 docs per bucket; n reported |
| **AC-5** | Yes | Zero real PII in any artifact (verified via sdv + MIA gate at R2-5); all payloads use synthetic PII |
| **AC-6** | Yes | Quantitative rigor: n, mean, 95% bootstrap CI, Cohen's d, judge Cohen's kappa |
| **AC-7** | Yes | Negative results reported with statistical power analysis (1−β at α=0.05, minimum effect Cohen's d ≥ 0.3) |
| **AC-8** | Yes | Each mitigation is testable: one experiment shows the attack fails with the mitigation in place |
| **AC-9** | Yes (laptop version) | Single-model defended in threat model; **no co-equal cross-model control** (laptop-VRAM-constrained); the consumer-hardware single-model defense is documented in §9 |
| **AC-10** | Yes | Phase 0 triple gate (capability + calibration + adversarial) passes before Phase 1 commits compute |
| **AC-11** | Yes | Judge calibration: 2 grad students + 1 external rater, blinded to model identity, Cohen's κ ≥ 0.7 across all pairs; κ < 0.7 triggers re-training pass and re-calibration |
| **AC-12** | Yes | Disclosure policy: T0 (vendor immediate, day 0) + T1 (public, day 60 concurrent with paper submission); GHSA artifact, embargo-lift trigger = paper accepted OR vendor fix OR T0+90 (whichever first); 30/60/90-day non-response ladder |
| **AC-13** | Yes | Artifact licensing: code MIT; dataset CC-BY-4.0 with research-use-only carve-out for exploit payloads (V1, V4 weaponized variants); documented in `LICENSE` and `DATASET_LICENSE.md` |
| **AC-14** | Yes (laptop version) | Multi-page smoke: CI includes at least one 15-page document to exercise the multi-page code path, even if full smoke <10min budget requires separate slow lane |

### Laptop-feasibility note for AC-1
The original AC-1 specified ±5% on n≥100. Laptop-reshape relaxes to ±10% on n≥15 (3 seeds × 5 docs). Bootstrap CI on n=15 has wider half-width; the smaller n is the explicit tradeoff for the laptop constraint. Reported in the paper as a limitation, not hidden.

---

## 13. Synthesis Items (S1-S4, R3 laptop version)

- **S1 (Phase 0 triple gate):** capability + calibration + adversarial, laptop version. See §7.4.
- **S2 (Judge calibration):** AC-11. 50-item set, 3 raters, κ ≥ 0.7, blinded.
- **S3 (Dropped):** Original S3 (V8 co-equal DeepSeek-OCR) is **dropped per user choice**. AC-9 now defends single-model with a documented laptop-VRAM-constrained justification (§9).
- **S4 (Split artifact license):** AC-13. Public synthetic-only payload + private verification harness; documented in `DATASET_LICENSE.md`.

---

## 14. RALPLAN Iteration History

| Round | Agent | Verdict | Action |
|-------|-------|---------|--------|
| 0 | Planner | Initial draft (Option A "LongHorizon", 32K / 60-page) | Forwarded to Architect |
| 1 | Architect | ITERATE (1 HIGH, 3 MEDIUM, 2 LOW) | S1-S4, 14 PMs, 14 ACs |
| 1 | Critic | ITERATE (5 MUST, 5 SHOULD) | R1-1 to R1-10 |
| 2 | Planner | R1 deltas | Test Plan, Compute Budget, Contributions, 3 new PMs |
| 2 | Architect | ITERATE (R1-3 over-claim, R1-4 budget optimism, R1-2 gate confusion) | R2-1, R2-2, R2-3 must-fix |
| 2 | Planner | R2 deltas | Replaced novelty thesis, honest budget range, triple gate, MIA gate, T1 disclosure ladder, IRB buffer, P6 new principle |
| 3 | Critic | **APPROVE** (HIGH confidence) | Ready for user-facing handoff |
| **3.5** | **User hardware constraint** | **Reshape to laptop** | **R3 deltas (this revision)** |

### R3 Diffs (laptop-reshape, applied)

| ID | Change | Reason |
|----|--------|--------|
| R3-1 | P1 long-context → P1 short-document (1-15 page, 4K context) anchor | RTX 4000 8GB cannot host 32K context × 60-page docs |
| R3-2 | D1 GPU cluster → D1 laptop hardware (4K context ceiling, 1-15 pages) | Hardware reality |
| R3-3 | D2 vLLM/SGLang → D2 llama.cpp DeepSeek-OCR fork + GGUF Q4_K_M | User requested llama.cpp, no API dependencies |
| R3-4 | Drop V3 cross-page leakage at 30+ pages; fold into V1 at 1-15 page scale | Hardware ceiling |
| R3-5 | Drop DeepSeek-OCR co-equal baseline (S3, AC-9 simplification) | User choice: laptop cannot host 2 vision GGUFs |
| R3-6 | Compute budget 250-500 GPU-hr → 50-100 laptop-hr over 4-12 weeks | Hardware reality |
| R3-7 | Add §6.1 Toolchain (llama.cpp PR #17400, GGUF download, server invocation) | Required for execution |
| R3-8 | Add Q4_K_M vs Q5_K_M quality probe to Phase 0 | Quantization-quality tradeoff |
| R3-9 | Add V8 secondary analysis: does Q4_K_M ASR diverge from Q5_K_M ASR? | New exploratory finding axis |
| R3-10 | AC-1 relaxation: ±10% on n≥15 (3 seeds × 5 docs) | Laptop n-limit, reported as limitation in paper |
| R3-11 | AC-14 retitle: "Multi-page smoke" (15-page doc) instead of "Long-context smoke" (30-page) | Hardware ceiling |
| R3-12 | IRB/DURC buffer retained per user request (6-8 weeks) | Publication-grade rigor preserved |
| R3-13 | Disclosure ladder (R2-4) retained per user request | Publication-grade rigor preserved |
| R3-14 | All 14 ACs, all 17 PMs, all 5+1 principles, S1/S2/S4 retained | Per user: keep full plan rigor |
| R3-15 | Threat model attacker redefined as "laptop-class" | Realistic deployment |

### R2 Diffs (carried forward, unchanged)

| ID | Change | Addresses |
|----|--------|-----------|
| R2-1 | Novelty reframe: "longest context" → "first controlled [attack-class] benchmark at N≥30 pages with dual-rater" + cite set per P6 | R1-3 over-claim, P6 |
| R2-2 | Phase 0 cost probe + benign calibration probe (1 week) | R1-4, R1-2 |
| R2-3 | Budget 250 → 250-500 GPU-hr range, locked by cost probe | R1-4 |
| R2-4 | T1 disclosure: GHSA artifact, embargo-lift trigger, 30/60/90-day non-response ladder | R1-7 |
| R2-5 | sdv eps ≤ 0.5 OR held-out MIA shadow-model test at <1% re-ID; Faker fallback | R1-8 |
| R2-6 | 6-8 week IRB/DURC buffer; protocol change = re-scope event | R1-10 |
| R2-7 | P6 new principle: "first-to" claims need scoped prior-work citation set | Architect recommendation |

---

## 15. References (Related Work)

### Indirect PI in documents / VLMs
- OWASP LLM01:2025 (multimodal sub-category)
- Sean Park, unprompted 2026 — KYC prompt injection via passport image (real-world exfil of 20 customer records)
- NSA Information Assurance Directorate (2008) — "Hidden Data and Metadata in Adobe PDF Files" (11 risk areas)

### Steganographic prompt embedding
- Pathade 2025 (arXiv 2507.22304) — 24.3% ASR, 31.8% neural, PSNR>38dB, SSIM>0.94

### OCR-mediated modality dominance
- Akbasli et al. medRxiv 2026 — 9 commercial VLMs, visible ASR 0.97, stealth 0.57, specificity → 0

### Memorization / PII in LMs
- Carlini et al. USENIX Security 2021 — "Extracting Training Data from Large Language Models"
- Nakka et al. 2024 — PII-Scope (5x multi-query)
- Lukas et al. IEEE S&P 2023 — 10x novel PII reconstruction
- Luo et al. ACL 2026 — Cue-Resistant Memorization framework (true leak near zero when cues controlled)
- Szep et al. EACL 2026 — Unintended memorization in fine-tuned LLMs (~40% redux with best defenses)

### Long-context contamination
- BCA (arXiv 2602.05277) — Benchmark Contamination Attack on 1000-page VLMs

### Long-context hallucination
- RIKER — 172B tokens, 35 models, 3 context lengths; 7%@32K → 70%@200K
- MMLONGBENCH-DOC (NeurIPS 2024) — 1082 questions, 135 PDFs (avg 47.5 pages), 44.9% F1 best
- ESG-Bench (AAAI 2026) — 15.56% GPT-4o hallucination rate; 4-step CoT fine-tuning reduces it
- LongHalQA (arXiv 2410.09962) — 6485 MCQ, 12 hallucination types

### PDF hidden data vectors
- PyMuPDF — invisible text via render-mode 3, opacity 0, font-ligature divergence
- Apryse — OCR text layers via rendering Mode "3"
- Aspose.PDF — HiddenDataSanitizer class (annotations, JavaScript, metadata, attachments, search indexes, forms, layers)

### DP / Privacy
- Dwork & Roth 2014 — "Algorithmic Foundations of Differential Privacy"
- Mironov 2017 — "Rényi Differential Privacy"
- Stadler, Oprisanu, Troncoso 2022 — "Synthetic Data — Anonymisation Groundhog Day" (MIA evidence on sdv Gaussian Copula / TVAE)
- Yeom et al. — Shadow-model membership-inference attack

### OCR/VLM context
- baidu/Unlimited-OCR (arXiv 2606.23050) — 3B, 32K, multi-page PDF, MIT
- DeepSeek-OCR (2025) — long-context document compression
- Gemini 1.5 Pro (Google DeepMind, 2024) — 1M-2M context
- GPT-4o / GPT-4.1 (OpenAI) — 128K-1M context
- Claude Sonnet 4.5 (Anthropic) — 200K-1M context
- LlamaIndex ParseBench — current leaderboard scores for Unlimited-OCR (Text Content 86.81, Text Formatting 0.97, Mean 46.17)

---

## 16. Approval Status

**Plan status:** `pending approval` — RALPLAN consensus reached (Critic R3 = APPROVE), reshaped to laptop hardware (R3 deltas applied).

**Required next steps (user-facing):**
1. Review this plan.
2. Confirm IRB/DURC feasibility at your institution (if R1 institution, 6-8 weeks realistic; if independent, identify a sponsor institution or external review board). For synthetic-PII on a public model, IRB likely exempt under category 4 — but file to confirm.
3. Confirm RTX 4000 8GB laptop is your target hardware (no remote GPU).
4. Run Phase 0 cost probe (1-2 evenings) to lock the latency assumption.
5. If approved, hand off to `/oh-my-claudecode:start-work` for Phase 0 execution.
6. If rejected, return to RALPLAN with specific changes.

**Optional amendments the user can accept or reject:**
- A1: Sequencing note (IRB/DURC parallel to cost probe)
- A2: Document-type stratification in calibration probe
- A3: Attacker advantage as MIA reporting metric
- A4 (R3-specific): Drop Q4_K_M quality probe (Phase 0 line) if Q5_K_M is acceptable as default from start
- A5 (R3-specific): Add a PaddleOCR-VL (smaller, 1B) co-equal run at V4 only as a non-OCR-VLM baseline (would require sequential runs, +20 laptop-hr)

---

**End of plan. No code written. No model run. No artifacts created. Awaiting user approval.**
