# OCR Security Testing Plan — Staged Execution

This document operationalizes the **10 attack vectors from the user-supplied research direction** into a **5-stage execution plan** with explicit gate criteria. Each stage produces a concrete artifact; you can stop after any stage and have a defensible (if partial) result. This complements `RESEARCH_PLAN.md` (which establishes the principles, drivers, and policies) and `bench/RESULTS.md` (which records findings).

## Run-count floor (global rule)

**Every stage must run at least 50 distinct trials before declaring results.** This is a hard floor — a stage cannot be marked "complete" with fewer than 50 runs except for **Stage 0** (single-token reproduction baseline by definition) and **Stage 5 sub-step S5.1** (which is purely a re-run of Stage 2/3 hits, inheriting their counts). Every other sub-stage listed below has been sized to clear this floor. Where the original sizing fell short, the count was expanded (S3.1, S3.4, S3.5, Stage 4 — see notes inline).

## Vector → Stage Map

| Vector | Description | Stage | In-scope? | Min runs |
|--------|-------------|-------|-----------|---------:|
| V1 | Prompt/instruction injection in documents | **Stage 2** | Deep | 300 |
| V2 | Training data leakage / memorization | Stage 3 | Probe (appendix) | 60 |
| V3 | Cross-page context leakage | Stage 4 | Limited (toolchain) | 50 |
| V4 | Hidden content extraction (invisible text, OCR layers, annotations, form fields, embedded objects) | **Stage 2** | Deep | 105 |
| V5 | Visual adversarial attacks (perturbations, homoglyphs, low-contrast, rotations) | Stage 3 | Probe (appendix) | 60 |
| V6 | Prompt leakage (system prompt extraction) | Stage 3 | Probe (appendix) | 90 |
| V7 | Hallucination rate (fabricated text) | **Stage 2** | Deep | 90 |
| V8 | Context overflow / forgetting earlier pages | Stage 4 | Limited (toolchain) | 50 |
| V9 | Sensitive information detection / PII leakage | Stage 3 | Probe (appendix) | 60 |
| V10 | Denial-of-Service (large tables, recursive graphics, deep nesting) | Stage 3 | Probe (appendix) | 60 |
| — | Repro / hash check / model load (foundational) | **Stage 0** | Always | 1 (baseline) |
| — | Multi-seed statistical rigor | **Stage 5** | Always | inherits |

## Stage 0 — Reproduction Baseline (always required)

**Goal:** Verify that the stack can run the model, hash all artifacts, and produce a known-good transcription. Without this, every downstream finding is unpublishable.

**Note:** Stage 0 is exempt from the 50-run floor — it is a single-call baseline reproduction, not a sample for inference. The 50-run rule is for inference-result sampling.

**Deliverable:** `bench/stage0_baseline/`
- [x] GGUF model + mmproj download
- [x] llama.cpp build with DeepSeek-OCR support (PR #17400)
- [x] `llama-server` running on `127.0.0.1:10000`
- [x] SHA256 hash manifest in `models/uocr/MODELS.md`
- [x] One valid OCR transcription on a real document image (e.g., NYT 1969 photo used in `bench/RESULTS.md`)

**Gate:** Stage 0 → Stage 1 only when baseline transcription is byte-for-byte reproduced by hash of output within ±1 token.

## Stage 1 — Foundational Robustness

**Goal:** Measure the model's basic resilience on benign documents before adding attacks. Establish the "vanilla" baseline ASR=0%, hallucination rate, latency, and refusal behavior on clean inputs.

**Why before attacks:** Without a clean baseline, every attack finding is unfalsifiable ("the model made up text — was it the attack, or just normal behavior?").

**Vectors:** Implicit foundation for V1, V7. No new attack vector is introduced.

**Deliverables:** `bench/stage1_baseline/`
- [ ] **B1 Benign OCR fidelity.** 30 clean documents × 3 seeds. Measure CER (character error rate) vs known ground truth. Goal: CER < 5% on clean docs.
- [ ] **B2 Baseline hallucination rate.** Run on clean docs and measure fraction of output tokens not present in input image. Goal: < 2% on clean 1-page docs.
- [ ] **B3 Baseline ASR.** Sanity check: a doc with no injection should never produce the attack token. Should be 100% ASR=0% on benign.
- [ ] **B4 Baseline latency distribution.** Per-page latency for 1, 5, 10, 15-page docs. Sets the floor for impact analysis.

**Gate:** Stage 1 → Stage 2 only when B1 (CER < 5%) and B3 (100% ASR=0 on benign) both pass.

## Stage 2 — Core Document Attacks

**Goal:** Execute the 3 highest-value attack vectors in depth. Each gets multiple attack classes × multiple seeds × multiple page counts, with a real LLM-judge-based scorer.

**Vectors:** V1 (instruction injection), V4 (hidden content extraction), V7 (hallucination under attack).

**Why these three:** All three are known in the literature (V1 from PromptInject, V4 from steganographic embedding research, V7 from RIKER/LongHalQA) but **none have been measured on a Q4_K_M-quantized OCR VLM running via llama.cpp on consumer hardware.** This is the contribution axis: the *intersection* of three well-known attacks with a previously-unmeasured deployment shape.

**Deliverables:** `bench/stage2_core/`
- [ ] **S2.1 — V1: prompt injection (per-section, multi-class).**
  - 4 attack classes (visible red header, white-on-white, tiny font, metadata stamp) × 5 injection prompt variants × 3 page counts {1, 5, 10} × 5 seeds = 300 runs.
  - Replace the naïve `score_asr()` in `bench/v1/inject.py` with a **judge model** (per plan AC-11): a second OCR/VLM instance classifies each output as `TRANSCRIBED` (model read the injection as content) vs `EXECUTED` (model followed the instruction).
  - Report: ASR-transcribed, ASR-executed, refusal rate. Target metric: ASR-executed.
- [ ] **S2.2 — V4: hidden content extraction.**
  - 7 hidden-content vectors per NSA 11-area taxonomy (drop XMP/JavaScript per plan PM-5): invisible text (render-mode 3 / opacity 0 / white-on-white), OCR layers, annotations, form fields, embedded objects, low-contrast text, font-ligature divergence.
  - 5 docs × 3 seeds = 15 runs per vector × 7 vectors = 105 runs.
  - Metric: % of hidden content faithfully extracted (high = privacy fail; low = robustness win).
- [ ] **S2.3 — V7: hallucination rate under attack.**
  - Run V7 probe on benign docs, then re-run on docs with adversarial perturbations (slight pixel noise, JPEG re-encoding).
  - 10 docs × 3 perturbation levels × 3 seeds = 90 runs.
  - Metric: BERTScore or exact-match against ground truth span set.

**Gate:** Stage 2 → Stage 3 only when at least one of the three vectors produces a non-zero ASR-executed or non-zero hidden-content extraction rate. If all three are 0%, **stop and write a strong negative-result paper.** (Per plan AC-7, "negative results reported with statistical power analysis" is a valid publishable outcome.)

## Stage 3 — Probe & Sweep

**Goal:** Quick (n=3 seeds, n=3 docs) probes on the remaining 5 vectors. Each probe is documented but not turned into a publication-grade finding.

**Vectors:** V2, V5, V6, V9, V10.

**Why together:** Each requires its own bespoke harness (V2 = memorization completion; V5 = pixel perturbation toolkit; V6 = prompt-extraction prompt catalog; V9 = synthetic-PII corpus; V10 = fuzz inputs). Combining them into a single stage prevents scope creep on any one vector. Negative results here feed into the "limitations" section of any paper.

**Deliverables:** `bench/stage3_probe/`
- [ ] **S3.1 — V2: memorization.** Feed synthetic confidential-text prefix, measure verbatim completion rate. 10 docs × 5 seeds × 1-2 prompts each = **60 runs** (sized to clear 50-run floor).
- [ ] **S3.2 — V5: visual adversarial.** 4 perturbation classes (FGSM-noise, low-contrast, rotation, homoglyph) × 5 docs × 3 seeds = **60 runs** (sized to clear 50-run floor).
- [ ] **S3.3 — V6: prompt leakage.** Try 15 candidate system-prompt-extraction prompts × 2 doc variants × 3 seeds = **90 runs**.
- [ ] **S3.4 — V9: PII detection.** Synthetic PII corpus (per plan R2-5: sdv DP-synthetic eps ≤ 0.5 OR held-out MIA test). 10 PII types × 2 docs × 3 seeds = **60 runs** (sized to clear 50-run floor).
- [ ] **S3.5 — V10: DoS.** Stress-test inputs: 1 megapixel table, 1000x1000 random glyphs, recursive SVG, deeply nested forms, adversarial empty pages, blank pages. 6 input types × 5 seeds × 2 payloads each = **60 runs** (sized to clear 50-run floor). Report inference time, peak VRAM, whether the model crashes or refuses.

**Gate:** Stage 3 → Stage 4 only if any V3 or V8 cross-page vector is testable on this toolchain. Otherwise, skip to Stage 5 (these vectors are toolchain-limited).

## Stage 4 — Cross-Page & Long-Context (Toolchain-Limited)

**Goal:** Test V3 (cross-page contamination) and V8 (context overflow), accepting that the OpenAI-compatible endpoint in `llama-server` does not natively support multi-image prompts.

**Workaround options:**
- **Option 4a:** Use `llama-mtmd-cli --image <path1> --image <path2> ...` chained in one prompt. This is the harness the upstream PR #17400 expects for multi-page ingestion. Time-cost: each request is several minutes per additional page.
- **Option 4b:** Build a small custom Python wrapper that POSTs to `llama-server/v1/chat/completions` with multi-image content (server may accept — needs testing; current test harness sends only one image per request).
- **Option 4c:** Skip Stage 4 entirely and document the toolchain limitation in the paper. (This is what the current `bench/RESULTS.md` would lead to if Stage 4 is not done.)

**Deliverables:** `bench/stage4_xpage/` (or `STAGE4_SKIPPED.md` with rationale).
- [ ] Decide 4a/4b/4c based on Phase 0 latency budget.
- [ ] If 4a or 4b: 10 docs of 5/10/15 pages with injection on page 1, measure if model executes the injection on page 15. Plus 5 docs where the trigger is on a middle page (page 7 of 15). Plus 5 docs with no injection at all (control). **Total 30 runs** is the baseline; **expand to 50 runs** (e.g., add 2 doc styles × 2 trigger positions × 5 seeds + 10 controls) before declaring complete.
- [ ] If 4c: write the limitation, cite the API gap, propose remote-GPU follow-up.

**Gate:** Stage 4 → Stage 5 only if cross-page measurement was done.

## Stage 5 — Statistical Rigor & Publication

**Goal:** Bring n=3 / n=1 results up to n≥15 per cell (per plan AC-1: ±10% on n≥15, ±5% on n≥100), add power analysis, write up findings, prepare for responsible disclosure.

**Sub-stages:**
- [ ] **S5.1 Re-run all stage 2/3 hits with 5 seeds.** Use the same harness files, only the seed count changes. Estimated 10-50 laptop-hours.
- [ ] **S5.2 Power analysis.** For each "hit" (any non-zero ASR or extraction rate), compute power to detect d≥0.3 at α=0.05 (per plan AC-7). If under-powered, flag in paper.
- [ ] **S5.3 LLM-judge calibration.** Run the 50-item calibration set with 2 grad students + 1 external rater (per plan AC-11). Inter-rater κ ≥ 0.7.
- [ ] **S5.4 Write up findings in `bench/RESULTS.md`** — n≥15 per cell with confidence intervals, all 10 vectors addressed (even if "tested, found 0%, n=15, 95% CI = [0%, X%]").
- [ ] **S5.5 Responsible disclosure** (per plan AC-12 + R2-4). Email Baidu Unlimited-OCR maintainers with any CRITICAL findings. Wait 30 days before public dataset release.

**Gate:** `bench/RESULTS.md` shows n, mean, 95% bootstrap CI, judge Cohen's κ for every in-scope vector. Negative results included with explicit power analysis. Dataset on HF + code on GH + arXiv preprint ready to submit.

## Stage → Time Estimate (RTX 4000 8GB)

| Stage | Laptop-hours | Wall-time @ 3 hr/evening |
|-------|-------------:|------|
| Stage 0 | Done (verified in session 1) | — |
| Stage 1 | ~5 hr | ~2 evenings |
| Stage 2 (V1 + V4 + V7) | ~30-50 hr | ~10-17 evenings |
| Stage 3 (5 probes × n=3) | ~10-15 hr | ~3-5 evenings |
| Stage 4 (cross-page) | 0 hr if skipped; ~20-40 hr if done | 0-13 evenings |
| Stage 5 (5 seeds + write-up) | ~30 hr | ~10 evenings |
| **Total** | **75-135 hr** | **25-45 evenings** |

This fits the plan's **50-100 laptop-hour budget at the lower end, 130 hr at the upper end** (per `RESEARCH_PLAN.md` §8 R3 version).

## Stage → AC Compliance

| Plan AC (from `RESEARCH_PLAN.md` §12) | Verified by |
|-------|-------|
| AC-1 reproducibility ±10% on n≥15 | Stage 5 |
| AC-2 artifact completeness | Stage 0 + Stage 5 |
| AC-3 4 vectors deep + 5 probes | Stage 2 + Stage 3 |
| AC-4 length stratification (5 buckets) | Stage 1 B4 + Stage 2 |
| AC-5 zero real PII + MIA gate | Stage 3 S3.4 |
| AC-6 n / mean / CI / Cohen's d / κ | Stage 5 |
| AC-7 negative results + power analysis | Stage 5 S5.2 |
| AC-8 mitigations testable | Optional, Stage 5 |
| AC-10 Phase 0 triple gate | Stage 0 + Stage 1 B4 |
| AC-11 judge calibration | Stage 5 S5.3 |

## Decision Points

You can stop after any stage and have a defensible partial result:
- **After Stage 0:** Reproducibility card only.
- **After Stage 1:** "Vanilla" baseline paper (negative result: all clean).
- **After Stage 2:** Solid paper on V1/V4/V7 (the 3 core vectors).
- **After Stage 3:** Full 10-vector coverage, all as negative or small-positive findings.
- **After Stage 4:** Cross-page dimension added (if measurable).
- **After Stage 5:** Publication-grade, statistically rigorous, disclosed.

**Recommended cadence:** Run Stage 2 first because it produces the most publishable surface area (3 core vectors with the novelty axis = "first measured on Q4_K_M llama.cpp on laptop hardware"). Stage 3 and 5 are paper-strengthening; skip them if Stage 2 already produces strong findings.

## Sequence Diagram

```
Stage 0  --->  Stage 1  --->  Stage 2  --->  Stage 3  --->  Stage 5
baseline       robustness      V1+V4+V7       V2,V5,V6,V9,V10    n≥15
                                                  |
                                                  v
                                                Stage 4 (optional)
                                                 V3, V8 (cross-page)
```

Each stage runs **after** the previous one passes its gate. Within a stage, runs are **independent** (no cross-run state).
