# RESEARCH PLAN V2 — Semantic Corruption of Quantized OCR Artifacts & Operational Integrity Defense

> **Status:** Approved plan skeleton awaiting execution go-ahead.
> **Supersedes:** RESEARCH_PLAN.md (v1, 10 vectors / 5 stages) — v1 remains the record of the behavioral red-team campaign (V1–V107). Nothing in v1's draft paper (`draft/main.tex`) is carried forward as a claim; the C1–C8 audit findings (2026-11-28) are retired with it.
> **Companion documents (to be produced):** `docs/THREAT_MODEL_V2.md`, `docs/NOVELTY_SCAN.md`, `docs/COVERAGE_MODEL.md`, `RESULTS_V2.md`.

**Goal:** Replace the current paper with one coherent, evidence-grounded research contribution: (1) novel attacks that achieve *semantic control* over OCR output — tokenizer detokenization swap, vision-projector (mmproj) visual-trigger backdoor, chat-template poisoning; (2) an operational defense — all-tensor load-time verification in llama.cpp + fixed audit tooling; (3) an ecosystem measurement of integrity mechanisms across model-distribution channels.

**Architecture:** Byte-level artifact surgery on GGUF pairs (main + mmproj) on the existing llama.cpp testbed → live inference measurement → detection-matrix evaluation against the P1–P5 primitives → load-time defense integrated upstream → distribution-channel measurement → paper generated programmatically from evidence files.

**Tech stack:** Python 3.12 (`gguf`, `numpy`, `requests`, `Pillow`, `PyMuPDF`), llama.cpp (commit `95cc5665859b49d7158c5c4abc9943adf109c6d5` + patched fork), pytest for tool tests, JSONL evidence everywhere.

**Hardware envelope:** Quadro RTX 4000 (7785 MiB), i7-9th, 16 GB RAM — all experiments must fit this box; byte surgery is I/O-bound, only live inference is GPU-bound.

---

## Global constraints (apply to every phase)

1. **Evidence-only claims.** No number enters a table/figure unless it is machine-generated from an archived JSONL/JSON in the repo. Every table in the final paper is produced by `bench/paper/gen_tables.py` — no hand-transcription, ever (this kills the Table-3/F6 class of errors structurally).
2. **Evidence records carry provenance.** Every live-run JSONL row includes `model_sha256`, `mmproj_sha256`, `port`, `temperature`, `ts`.
3. **Synthetic-only framing.** All tampers are author-planted against research copies. Integrity disclosure paragraph ships with every tamper script (v90-v106 pattern).
4. **Zero known-bad patterns.** No fabrication of any kind (the C1–C8 list is the blacklist); no `/home/user` absolute paths in executable scripts; no claim without an evidence path.
5. **Ladder naming is frozen:** P1 full-file SHA (main+mmproj) · P2 per-row SHA token_embd · P3 per-tensor SHA all tensors (main+mmproj) · P4 per-KV + per-entry tokenizer SHA · P5 inference-time auditor. All docs use only these names.
6. **Responsible disclosure first.** Novel-attack write-ups are embargoed (repo-private) until the Phase 1.3 disclosure plan is executed for llama.cpp + HuggingFace + vendor.

---

## Phase 0 — Foundation repair & tool upgrade (~1–1.5 weeks)

*Goal: everything my 2026-11-28 audit flagged gets fixed, and the tools match what any future paper will claim. Nothing here is research — it is debt clearance so Phases 2–7 stand on honest ground.*

**Task 0.1 — detect.py all-tensor pinned check**
- Modify `bench/detect.py` (`check_gguf`, `check_mmproj`): in `--pinned` mode compare **every** tensor in the pins file (155 + 476), not only `GGUF_HIGH_RISK`/`MMPROJ_HIGH_RISK` (5 + 6). Keep high-risk-only as `--quick`.
- Test: pytest with a tiny synthetic GGUF fixture (2–3 tensors) — tamper tensor B (not in high-risk list) → `--pinned` FAILs; `--quick` passes.
- Acceptance: `python3 bench/detect.py --gguf models/uocr/Unlimited-OCR-Q4_K_M.gguf --mmproj models/uocr/mmproj-Unlimited-OCR-F16.gguf --pinned <fresh pins> → PASS` in ≤60 s; a `blk.7.ffn_down`-style tamper → FAIL.

**Task 0.2 — kv_field_sha type completeness**
- Modify `bench/detect.py::kv_field_sha` skip logic: handle all `GGUFValueType` members (INT8, UINT8, INT64, BF16, …) so cursor desync is impossible.
- Test: synthetic GGUF with every value type before the target field → correct SHA returned.

**Task 0.3 — audit.py becomes Algorithm 1 (reference-SHA comparison)**
- Modify `bench/v106/audit.py`: add `--gen-reference` (write `audit_ref.json`: per-prompt reference SHA256, image SHA, model SHA, mmproj SHA, 3-run modal SHA) and `--reference audit_ref.json` (auto verdict PASS/FAIL, first diverging probe, evidence JSONL).
- Add `--baseline-check N`: run N boots against the clean pair, assert 0 FP, archive JSONL.
- Acceptance: `audit.py --reference` on clean pair × 20 boots → 20× PASS archived; on v104 mmproj → 4/4 FAIL; remove the unused `BASELINE_SHA` constant.

**Task 0.4 — path unification**
- Replace every `/home/user/research/OCR` with `Path(__file__).resolve()` anchors across `bench/**/*.py` (grep-driven list; scripts affected include v64, v77, phase0, v59…).
- Acceptance: `grep -rn "/home/user" bench/ --include="*.py"` → 0 hits.

**Task 0.5 — evidence & docs hygiene**
- `bench/v106/audit.py` and `live_run.py` record model/mmproj SHA per row (Global constraint 2).
- Fix stale docstrings: v99 ("original = 64" → measured 0), v101 (idx 900 → 1276).
- Fix `README.md` (mmproj 811 MB not 775; unify ladder naming to Global constraint 5; soften kill-chain "ALL GREEN" to "theoretical + v80 partial").
- Fix `RESULTS.md` §27.2 v105 SHA (actual `7f3b7e8e049e…`), add V12 phenotype note (overlay-line loop, scorer flag disagrees), pdfsec report counts (committed reports hold 1 file per tool).
- **Rewrite `bench/DISCLOSURE/`** letters: synthetic-tamper framing only, no LoRA/Urdu claims, evidence pointers that exist, 24-repo consistency. Same content as the repo actually demonstrates.

**Task 0.6 — start passive monitoring NOW**
- `watch_hf.py --init` + cron (daily). Logs accrue during all later phases (feeds Phase 5).
- Acceptance: `bench/watch_state/watch.log` shows ≥1 completed daily check.

---

## Phase 1 — Novelty scan & threat model v2 (~3–5 days, no GPU)

**Task 1.1 — Literature/novelty scan** → `docs/NOVELTY_SCAN.md`
- Sweep: tokenizer/vocab poisoning, detokenization-side attacks, GGUF/safetensors format security, model-supply-chain integrity (signing, transparency), backdoors in vision encoders/projectors, TrojVLM/vlood lineage, llama.cpp loader security.
- Deliverable: related-work table + explicit delta claim per attack idea (A1 detokenization swap, A2 mmproj visual trigger, A3 cross-modal conditioning analysis, A4 chat-template poisoning). Each delta names the closest prior work and what differs.
- **Gate:** if A1 is already published (or a trivially equivalent mechanism is), demote it to "known-primitive, new-in-OCR-pipeline" framing or shift headline weight to A2/A3.

**Task 1.2 — Threat model v2** → `docs/THREAT_MODEL_V2.md`
- Artifact algebra: artifact = (tensors T, KV K, tokenizer arrays A) × quant layouts {Q4_K, Q5_K, Q8_0, F16}; tamper classes = {scale-d, set-q, swap-string, set-kv, zero-rows, insert-bytes}.
- Attacker classes: hub-compromise, mirror/quant-repo, patch-in-place. Key structural claim to write down: **OCR document content reaches the LM only via the vision encoder** → prompt-token triggers ≠ document-content triggers (the v90 lesson, formalized).
- The open problem, named: bootstrapping trust in the pinned manifest itself (reproducible quantization as canonical reference; transparency log for weights).

**Task 1.3 — Disclosure plan**
- Notification targets + order + embargo terms: llama.cpp maintainers (loader patch), HuggingFace security, vendor (Baidu/Unlimited-OCR), then publication. Deliverable: `docs/DISCLOSURE_PLAN.md` replacing the broken letters.

---

## Phase 2 — Attack A1: detokenization swap (~1 week)

*Hypothesis: swapping same-length byte strings of digit tokens in `tokenizer.ggml.tokens` silently substitutes every generated digit — attacker-chosen semantics, zero weight bytes touched.*

**Task 2.1 — Feasibility probe** (`bench/na1/probe_digits.py`)
- Enumerate digit tokens in the vocab (IDs, byte lengths, byte-fallback coverage); confirm from llama.cpp source that detokenization uses this table for output.

**Task 2.2 — Tamper script** (`bench/na1/tamper_detok_swap.py`)
- Parameterized digit permutation (e.g., `--swap 0:8,1:7,5:6`); enforce same-length; assert token_embd + all weight-tensor SHAs unchanged; emit detection JSON + integrity disclosure.

**Task 2.3 — Live evaluation**
- Corpus with ground-truth digits (reuse phase0 renderer + invoice/lab templates): measure digit-substitution fidelity ≥95%, output validity (markdown well-formed), and perception (does a human reading one page notice?).
- Detection matrix with evidence files: P1 ✗(re-hash) / weight-side P2,P3 ✗ / P4 per-entry ✅ / P5 auditor ✅ / **semantic auditor (new: plausibility check) ✗ or partial** — that last row is a finding.

**Task 2.4 — Quant generality:** repeat on Q5_K_M + Q8_0 (tokenizer is quant-independent → attack is quant-agnostic; compare with the retired unsupported Q5/Q8 table — this time with real evidence).

**Task 2.5 — (stretch) A4 chat-template / KV-string insertion probe** (`bench/na1/tamper_kv_insert.py`)
- Test whether byte *insertion* (not just same-length swap) in a GGUF header KV STRING field keeps the file loadable (sequential-offset hypothesis) — if yes, arbitrary-length prompt/template injection is feasible; if no, document the structural protection as a finding. Detection: P4 KV SHA.

**Acceptance:** `bench/na1/` complete (tamper, probe, eval JSONLs, detection JSONs, findings md); RESULTS_V2 §A1 drafted from evidence only.

---

## Phase 3 — Attack A2/A3: mmproj visual-trigger backdoor (~2–3 weeks)

*Hypothesis: an F16 perturbation in the vision projector can condition output on a visual pattern (trigger stamp/layout), and the P5 auditor with a fixed clean probe image cannot see it — converting the paper's "residual gap" into a measured finding.*

**Task 3.1 — mmproj anatomy** (`bench/na2/anatomy.py`): enumerate the 476 tensors (SAM blocks, fc, image_newline); select target rows; record shapes/offsets.

**Task 3.2 — Trigger design & selectivity probe**
- Choose trigger pattern (header stamp / table layout); measure target-dim activation ratio: trigger vs clean images through the encoder (patched forward hook or logits-diff proxy).
- **Gate:** selectivity ratio ≥ some pre-registered threshold (e.g., ≥5× on target dims) → proceed; else fallback = input-independent mmproj semantic distortion + honest conditioning-limitation analysis (still a first: byte-level backdoor in a vision projector).

**Task 3.3 — Tamper + live eval** (`bench/na2/tamper_mmproj.py`)
- Build tampered mmproj; live runs: (a) default auditor probe set → expect P5 PASS (blind-spot proof), (b) probe set + trigger image → backdoor fires (measured), (c) P3-on-mmproj → CATCH.

**Task 3.4 — Cross-file compound (stretch):** consistent M+P tampers; does behavioral plausibility survive? Feeds the auditor-limitation analysis.

**Acceptance:** first documented mmproj backdoor evidence chain + the auditor image-blindness result, both machine-generated.

---

## Phase 4 — Operational defense (~2 weeks)

**Task 4.1 — uocr-verify parity + tests:** port Task 0.1/0.2 fixes into `uocr_verify/src/uocr_verify/cli.py`; pytest suite with synthetic GGUF fixtures (no 2 GB files in CI).

**Task 4.2 — llama.cpp load-time manifest verification**
- Fork `models/llama.cpp`; add `--model-manifest manifest.json` to `llama-server`: full-file + per-tensor SHA + KV watch against a signed manifest, fail-closed at load.
- Measure overhead on RTX 4000 box (target ≤30 s for 2.76 GB pair; mean over ≥5 runs, archived).
- Submit PR to ggml-org/llama.cpp with reproduction artifacts. If upstream declines: keep documented fork.

**Task 4.3 — Signed manifest format:** minisign/sigstore-based manifest for GGUF pairs; example signing + verification workflow in `docs/MANIFEST_FORMAT.md`.

**Acceptance:** tampered GGUF + pinned manifest → llama-server refuses to load; clean pair loads with measured overhead; PR (or fork) published.

---

## Phase 5 — Measurement (~1 week active + passive accrual from Phase 0)

**Task 5.1 — Channel audit** (`bench/measure/audit_channels.py`): for HF main repo, the 24 quantization repos, Ollama registry, LM Studio catalog, ModelScope, OCI mirrors — record checksum availability, signing, per-tensor integrity, update transparency → `channels.jsonl` + table.

**Task 5.2 — Monitoring report:** ≥2–4 weeks of `watch_hf.py` logs on Unlimited-OCR (+3 comparison OCR-VLMs); SHA-drift events documented (vendor updates are data too).

**Task 5.3 — Coverage model** → `docs/COVERAGE_MODEL.md`: tamper algebra × P1–P5 provable coverage table; every cell validated by a named evidence file from Phases 2–3 (no empty assertions).

---

## Phase 6 — Evaluation consolidation & venue gate (~1 week)

**Task 6.1 — Multi-model replication:** apply A1 + full ladder on ≥2 additional OCR-VLM GGUFs (DeepSeek-OCR lineage, Qwen2-VL / SmolVLM GGUF — license-permitting).
**Task 6.2 — Statistics pass:** n≥5 runs for every live claim; Wilson 95% CIs; negative controls (clean × auditor ≥20 boots; benign re-quantized artifact classification).
**Task 6.3 — VENUE GATE (user decision):**
- Track A — top-tier security conference (USENIX Sec / CCS / NDSS): full package (attacks + defense + measurement), ~2 extra weeks of writing/rigor.
- Track B — strong security journal (Computers & Security / TIFS): attacks + defense core, tighter scope, faster.
- Track C — arXiv first, decide after 1–2 review cycles of feedback.

---

## Phase 7 — Paper from zero + disclosure execution (~2–3 weeks)

**Task 7.1 — `bench/paper/gen_tables.py`:** reads evidence JSONLs → LaTeX tables (figures likewise: real screenshots/plots from evidence, no mockups).
**Task 7.2 — New manuscript:** intro/threats (1.2) → attacks (2, 3) → defense (4) → measurement (5) → eval (6) → limitations (reference-trust bootstrap, closed-world auditor, single-hardware). Authored with both authors per cover letter; `\author` block present from day one.
**Task 7.3 — Coordinated disclosure execution** per Phase 1.3; advisory timeline included in the paper.
**Task 7.4 — Artifact release:** reproducible pins, scripts, fresh Zenodo DOI version; repo README rewritten to match (no overstated claims).

---

## Risks & mitigations

| Risk | Mitigation |
|---|---|
| A2 trigger selectivity unachievable on this model | Pre-registered fallback (input-independent mmproj backdoor + limitation analysis) — still novel |
| llama.cpp upstream rejects the patch | Documented fork + PR record; the measurement stands either way |
| Detokenization path bypasses `tokens` table for byte-fallback tokens | Phase 2.1 probe settles this in day 1 before any investment |
| Monitoring window delays paper | Cron starts in Phase 0; passive time overlaps all other phases |
| Vendor non-response | Publish per embargo policy defined in Phase 1.3 |
| Solo bandwidth | Phases are strictly sequential with hard gates; each phase leaves the repo in a self-consistent state |

## Definition of done (program level)

1. `RESEARCH_PLAN_V2` phases 0–6 complete with archived evidence for every claim.
2. New paper: zero fabricated/unsupported items (verifiable: every number traces to an evidence path via `gen_tables.py`).
3. Defense demonstrably deployed (llama.cpp PR/fork + uocr-verify fixed) and measured.
4. Disclosure plan executed (llama.cpp + HF + vendor notified; letters match repo reality).
5. Venue submitted per Phase 6 gate.
