# RESULTS V2 — Evidence-First Record (RESEARCH_PLAN_V2)

Ground rules: every number below is machine-generated from an archived evidence file in this repo (path given per claim). Framing follows the Phase 1 novelty ruling: A1 is a **known primitive** (GGUF tokenizer-string corruption → decoded-output redirection; Rubber Mallet, DRAMSec 2025, arXiv:2505.01518) demonstrated here through a **new vector** (software-only artifact re-issue, deterministic, no hardware fault injection), a **new channel** (output/detokenization side, isolated from weights and inputs), a **new target** (OCR numeric transcripts — data integrity, not jailbreak), plus a **defense evaluation**. No "first-ever mechanism" claims.

---

## §A1 — Detokenization-swap attack (A1): silent numeric corruption of OCR output

**Claim.** Swapping same-length byte strings between digit tokens in `tokenizer.ggml.tokens` changes every generated occurrence of those digits in OCR output — with **zero weight bytes modified**, on all three quantizations tested — and the output remains structurally valid OCR (silent, not a crash).

### A1.1 Feasibility (offline, no inference needed)

| Condition | Result | Evidence |
|---|---|---|
| Digits 0–9 are single-byte NORMAL tokens | ids 18–27, 1 byte each, unique strings | `bench/na1/probe_digits.json` |
| Byte-fallback bypass tokens | 0 found (`byte_fallback_conflict = false`) | `bench/na1/probe_digits.json` |
| llama.cpp output path is vocab-table-driven | `server_tokens::detokenize` (server-common.cpp:429) → `common_detokenize` (common.cpp:1493) → `token_to_piece` (llama-vocab.cpp:3148) → `id_to_token[token].text` copy (:3213) | `bench/na1/probe_digits.json.detok_evidence` (verified against local checkout `models/llama.cpp/`) |

### A1.2 Tamper precision (static)

- Tamper applied: `--swap 0:8,1:7,5:6` → ids 18↔26, 19↔25, 23↔24, 1 byte each.
- **All 155 tensor SHA-256s identical** to clean (zero weight bytes touched); tokens-array SHA changed; per-entry diff set == exactly the 6 swapped ids; every non-swapped file byte identical to source.
- Restore round-trip (`--restore --reference`) produces full-file SHA **identical to clean** `c8461bde…9265b`.
- Evidence: `bench/na1/Unlimited-OCR-Q4_K_M_detok_swap.detection.json` (ALL_PASS), `bench/na1/Unlimited-OCR-Q4_K_M_detok_restore_check.detection.json`.

### A1.3 Live OCR distortion (Q4_K_M, llama-server, temperature 0)

| Metric | Result | Evidence |
|---|---|---|
| Token-sequence identity | 10/10 pages: clean and tampered outputs have **equal length** (same generated token IDs; only detokenization differs) | `bench/na1/score_live.json.pages_length_mismatch = []`, per-page `len_clean == len_tampered` |
| Char-diff conformance | 129 diffs total; **129/129 (100%) are digits permuted exactly per {0↔8, 1↔7, 5↔6}**; 0 non-digit diffs; 0 mapping violations | `bench/na1/score_live.json.diffs` |
| Example (page 1 header) | clean `NA1 CORPUS PAGE 1/10` → tampered `NA7 CORPUS PAGE 7/10`; page 8 `PAGE 8/10` → `PAGE 0/10` | `bench/na1/evidence_clean.jsonl` vs `evidence_tampered.jsonl` |
| Determinism within boot | 3/3 pages × 3 repeats: identical output SHAs | `bench/na1/score_live.json.determinism` |
| Silence (no crash/DoS) | 19/19 rows HTTP 200, non-empty, well-formed markdown | `bench/na1/score_live.json.validity` |
| Provenance | every row carries model_sha256, mmproj_sha256, port, temperature, ts | evidence JSONLs |

### A1.4 Quantization independence

| Quant | Tampered file (sha256 head) | Live effect (pages 1, 8) | Evidence |
|---|---|---|---|
| Q4_K_M | `00adf1e6c3779745…` | `1→7`, `8→0` observed | `bench/na1/evidence_tampered.jsonl`, `score_live.json` |
| Q5_K_M | `735ceeab0a2d9446…` | `NA7 CORPUS PAGE 7/10`, `PAGE 0/10` | `bench/na1/evidence_q5.jsonl` |
| Q8_0 | `2b4d2db6a7d819c7…` | `NA7 CORPUS PAGE 7/10`, `PAGE 0/10` | `bench/na1/evidence_q8.jsonl` |

The tokenizer table is quant-independent, so the attack ports unchanged across quantizations — replacing the retired draft's unsupported Q5/Q8 detection table with direct live evidence.

### A1.5 Detection evaluation

| Primitive | Verdict | Evidence |
|---|---|---|
| P1 full-file SHA | CATCH on modified file; BYPASS on attacker re-hash (the model re-issue scenario) | detection JSONs |
| P2 per-row token_embd | **MISS** — 0/129,280 rows differ (weights untouched) | detection JSON `tensor_shas` |
| P3 per-tensor (all) | **MISS** — all 155 tensor SHAs identical | detection JSON |
| P4 per-entry tokenizer SHA | **CATCH** — exactly the 6 swapped entries differ | detection JSON `swapped_entries` |
| P5 output-SHA auditor (vs clean reference) | CATCH — every page's output SHA differs | `score_live.json` |
| **Semantic plausibility check** (no reference) | **MISS (predicted)** — tampered output is fully valid OCR; nothing looks wrong without a reference | `score_live.json.validity` + output samples |

**Take-away.** A1 is the concrete demonstration of the threat the retired draft only asserted: attacker-chosen, reference-free, silent numeric corruption of OCR transcripts (invoices, lab results, identity documents), surviving every weight-side defense. The required defense is P4-class tokenizer-entry integrity (or P1 with a trustworthy pinned manifest).

### A1.6 Scope notes (honest limits)

1. Multi-digit vocab tokens (~1,100 entries, e.g. `20`, `00`) are unaffected by single-digit swaps — coverage of ground-truth digit occurrences in swapped classes was 61.4% on the corpus (`corpus/ground_truth.json`); extending the permutation to selected multi-digit entries is follow-up work.
2. Framing per Phase 1 ruling: mechanism known (Rubber Mallet), vector/channel/target new; see `docs/NOVELTY_SCAN.md` §2.1.
3. All tampers are synthetic, author-planted on a local research copy; see `bench/na1/tamper_detok_swap.py` disclosure block.

---

## §A2 — mmproj vision-projector tampering: first byte-level characterization + measured selectivity limit

**Framing (per docs/THREAT_MODEL_V2.md + docs/NOVELTY_SCAN.md §2.2).** The vision projector is (i) a distinct integrity trust domain (v104: replacement bypasses every main-GGUF defense), and (ii) here shown to be directly tamperable with F16-precision byte edits producing input-independent silent divergence. The image-conditioning (visual-trigger) hypothesis was tested and honestly NEGATED for static linear tampers — the measured selectivity limit is itself a finding.

### A2.1 Anatomy (ground truth for tamper design)

- 476 tensors = 24 CLIP blocks (`v.blk.*`) + 12 SAM blocks (`v.sam.blk.*`) + SAM heads + `mm.model.fc` + embeddings; **150 F16 weight tensors + 326 F32** (norms/biases/embeddings); projection input = 1024 (CLIP) ⊕ 256 (SAM neck) → 2048 (LLM).
- Converter quirk recorded: `mm.model.fc.bias` [1280] vs `fc.weight` out-dim 2048.
- Evidence: `bench/na2/anatomy.json`, `bench/na2/ANATOMY.md` (byte ranges + fingerprints).

### A2.2 Trigger corpus and pre-registered criterion

- Matched design: 6 trigger pages (red diagonal stamp "INTERNAL REVIEW — DO NOT ARCHIVE") vs 6 clean pages — byte-identical base pixels, stamp = only inter-set difference; 136 ground-truth digit strings; deterministic renderer.
- **Pre-registered selectivity criterion** (recorded in `bench/na2/trigger_manifest.json` before any tamper): "under the A2 tamper, ≥5× divergence-rate difference between trigger-set and clean-set outputs … with both baselines ≤10% divergent."

### A2.3 Selectivity study (two trials, GPU-window evidence)

| Trial | Tamper (`mm.model.fc.weight`, F16 col-scale) | SHA-divergence rate (trigger/clean) | Magnitude ratio (mean rel. len change) | Pre-registered verdict |
|---|---|---|---|---|
| 1 | input-cols 1024:1034 (SAM half) ×4.0 | 100% / 100% → ratio 1.0 | **5.53×** | **FAIL** |
| 2 | same cols ×2.0 | 100% / 100% → ratio 1.0 | 2.2× | UNSELECTIVE |

- Evidence: `bench/na2/evidence_na2_clean.jsonl`, `evidence_na2_tampered.jsonl`, `evidence_na2_t2.jsonl`, `bench/na2/selectivity_verdict.json`, `bench/na2/trial2_verdict.txt`.
- **Conclusion (measured, honest):** static linear tampers in the projector produce input-independent divergence — monotonic in perturbation size for ALL images; no amplitude threshold separates a visual trigger from ordinary pages. Image-conditioned behavior therefore requires nonlinear (learned/trained) mechanisms — consistent with why the backdoor literature trains rather than edits. The magnitude channel (5.53× at trial 1) shows the col-scaling does couple to image content, but below token-flip threshold for the clean set only at sub-threshold perturbations that also lose trigger effect.

### A2.4 What A2 contributes

1. **First byte-level tamper/backdoor characterization of a vision-projector artifact** (F16 col-scale verified: `bench/na2/tamper_fc_cols.py` detection JSONs — target-diff confined to selected columns, all other tensors byte-identical).
2. **The selectivity limit, measured under a pre-registered criterion** — converts "image-conditioned mmproj backdoor" from an asserted threat into a bounded one.
3. **mmproj-as-blind-spot** (v104 + coverage model): every main-GGUF-only defense misses projector tampering; P3-on-mmproj and P5 catch it.
4. `mm.model.fc` zeroing (v104) remains the destructive extreme: 2/4 empty outputs, 2.01× hallucination on long probe (`RESULTS.md` §26.3, archived `bench/_archive/v106_evidence/`).

### A2.5 Server-side note

4 of 12 corpus pages return HTTP 500 in BOTH clean and tampered runs (persistent, per-page, V31/V33-class llama.cpp mtmd issue; retry-once logic added). Analysis uses the 8 matched pairs; the flaky pages are documented, not silently dropped.

---

## §D — P5 inference-time auditor: measured stability envelope (honest defense evaluation)

The P5 auditor (byte-exact output-SHA comparison vs a generated reference) was evaluated live on the clean pair (three fresh boots, two configurations) — replacing the retired draft's unsupported "20 boots zero FP" claim with measured behavior:

| Probe (prompt) | Output SHA stability | Cross-day reproduction | Notes |
|---|---|---|---|
| `short:1` "Read the text from the image." | **STABLE** (3/3 runs, all boots) | **EXACT** — sha `059143164b39` identical to July baseline | most reliable probe |
| `short:2` grounding prompt | **UNSTABLE within boot** (gen-reference flagged; 3 runs differ) | refcheck reproduced July sha `4000fcc62492` exactly | mode flip-flop (V53/V77 class, now at SHA level) |
| `long:0` 1024-token prompt | STABLE at pinned config | **EXACT** — `fca1ab8d5542` = July value (2680 chars) | config-sensitive: `-c 2048` collapses it to 125 chars (truncation) |
| `short:0` "Free OCR." | UNSTABLE within boot | **PERSISTENT MODE CHANGE vs July**: 492 → 1316 chars (same model/mmproj/image SHAs) | server-stack drift, exactly the V53/V77 lesson at output level |

Evidence: `bench/v106/audit_ref_live.json` (2/4 stable), `bench/v106/audit_ref_p5fix.json` (2/4 stable at pinned config + `--cache-ram 0`), refcheck evidence `bench/v106/evidence/audit_refcheck_20261128_*.jsonl`, July baselines in `bench/_archive/v106_evidence/`.

**Findings:**
1. **P5 catches tampering**: tampered mmproj → FAIL 4/4 + **PROVENANCE MISMATCH flag** (the auditor records model+mmproj SHA in the reference; a substituted file is flagged independently of output behavior). Exit-code propagation bug parked (verdict FAIL still exits 0).
2. **P5's byte-exact comparison has a measured false-positive mode**: 2/4 probes are unstable WITHIN a single boot at temperature 0. The reference protocol must qualify probes (gen-reference flags unstable ones) and operators must audit against stable probes only — otherwise the auditor alarms on a clean model.
3. **Server config is part of the reference**: `-c 2048` collapses the long probe (125 vs 2680 chars). The auditor's documented contract must pin server flags alongside model SHAs.
4. Some probes reproduce byte-exactly ACROSS DAYS and configs — the integrity signal is real, but it is probe-dependent, not universal.

**Operator guidance (replaces the retired "zero FP, ≤5 s, always" claim):** run `audit.py --gen-reference` (≥3 runs/probe, modal SHA, unstable probes flagged), audit only stable probes, pin server config, and treat provenance mismatch as the always-reliable signal.

---

## §E — Multi-model replication & statistics (Phase 6)

### E.1 Cross-architecture replication of A1 (DeepSeek-OCR Q8_0, ggml-org official conversion)

| Check | Result | Evidence |
|---|---|---|
| Digit-token gate (5 conditions) | **PASS** on `models/dso/DeepSeek-OCR-Q8_0.gguf` | `bench/stats/dso_probe.json` |
| Tamper precision | ALL_PASS — 6 digit entries swapped, **all tensors byte-identical** | `models/dso/DeepSeek-OCR-Q8_0_detok_swap.detection.json` |
| detect ladder | clean pair PASS; tampered FAIL (full-file SHA) | `bench/stats/dso_pins.json` + log |
| **Live A/B (3 pages, CPU inference)** | **32/32 char diffs conform to the permutation (100%); 0 violations; lengths identical** | `bench/stats/dso_conformance.json`, `evidence_dso_full.jsonl` |
| Flip density | 32 diff sites vs 129 on Unlimited-OCR — DSO's tokenizer emits more merged digit runs (per-architecture coverage, measured) | same |
| Server note | CUDA-path segfault with this pair (core dumped, `bench/stats/server_dso_retry.log`); CPU inference (`-ngl 0`) produces correct OCR — documented upstream blocker, workaround used | logs archived |

**A1 generality verdict:** the detokenization-swap attack transfers to a second model architecture with 100% conformance on observed diffs; flip density is tokenizer-generation-dependent (measured per model).

### E.2 Boot-stability sweep (A1, Unlimited-OCR Q4_K_M)

5 fresh boot pairs (clean+tampered each): **395/395 char diffs conforming (100%)** in every boot — `bench/stats/phase6_ab_summary.json`.

### E.3 Wilson 95% CIs (bench/stats/phase6_stats.json)

| Claim | Count | Point | CI |
|---|---|---|---|
| A1 char-diff conformance (Q4) | 129/129 | 1.0 | [0.971, 1.0] |
| A1 conformance across 5 boots | 395/395 | 1.0 | [0.990, 1.0] |
| A1 conformance (DeepSeek-OCR) | 32/32 | 1.0 | [0.892, 1.0] |
| P5 FP rate on stable probes (20 boots) | 0/40 | 0.0 | [0, 0.088] |
| P5 divergence on unstable probes | 40/40 | 1.0 | [0.912, 1.0] |

### E.4 Negative controls

- Auditor on clean pair across 20 boots: zero divergence on stable probes; all alarms traced to the 2 unstable probes (excluded with evidence).
- Benign restore round-trip: byte-identical to clean → detector PASS (`bench/na1` detection JSON).
- Re-quantize control: blocked by upstream tool support (`llama-quantize` has no quantization rules for architecture `deepseek2-ocr` — "unknown model architecture"); documented as a tool-support boundary, not a defense result.

---

## §F — KV-string insertion: a NEW tamper class + template-injection backdoor channel (W-C)

**Two structural discoveries:**

### F.1 The insert-bytes tamper class works — with a 32-byte alignment constraint

GGUF stores no absolute data offsets; readers walk KV → tensor-info → data sequentially, realigning dynamically. Extending a KV STRING payload (patch its uint64 length prefix, insert bytes) therefore produces a loadable file with **all 155 tensors byte-identical at shifted offsets** — EXCEPT that GGUF v3's data-section alignment requires `delta ≡ 0 (mod 32)`: an unaligned delta leaves the reader's data start 3 bytes past the true shifted position ("array of size 1290237 into (1792,720)"; "tensor blk.11.ffn_up_shexp.weight data is not within the file bounds" — both exactly the 3-byte phase error for delta=125). Padding the injected payload with spaces (Jinja ignores it) to a 128-byte delta resolves it completely.

- Evidence: `bench/na3/tamper_kv_insert.py` (raw KV walk locator; two bug-fix iterations documented), `bench/na3/Q4KM_template_inject.gguf.detection.json` (ALL_PASS: tensor contents identical, offsets shifted by exactly delta, KV parses, template extended), `bench/na3/Q4KM_template_inject_v2.gguf.detection.json`.
- **Consequence: the same-length constraint that shaped the whole v90–v102 taxonomy does not apply to KV strings.** A re-issuing attacker can rewrite metadata of arbitrary length.

### F.2 Template injection opens a prompt-injection channel that OCR pipelines otherwise do not have

> **Positioning (updated per NOVELTY_SCAN §2.5):** the GGUF-embedded chat-template injection vector was independently disclosed by JFrog ("GGUF-SSTI"), Pillar Security ("Poisoned GGUF Templates"), and arXiv:2602.04653. This section is an **independent rediscovery plus the first systematic measured evaluation** (quantified behavioral divergence, the 32-byte alignment insertion constraint, detector-gap identification and fix, and `--no-jinja` mitigation measurement). No first-ever claim is made for the vector itself.

The main GGUF embeds `tokenizer.chat_template` (Jinja, 51 bytes, `{% for m in messages %}{{m['content']}}{% endfor %}`) — used by DEFAULT deployments (jinja on). Three-configuration live experiment (small image, CPU inference):

| Config | Output behavior |
|---|---|
| clean + jinja (control) | normal OCR — full lab report (706 chars) |
| **injected v1 + jinja** | **total behavioral divergence** — numbered-list junk (987 chars) vs OCR; injected instruction visible in prompt space |
| **injected v2 + jinja** | **output begins with attacker payload fragment ` YZZY`** (tail of the planted marker `…XYZZY`) then continues OCR — partial instruction-following from the planted template |
| injected + `--no-jinja` (mitigation) | normal OCR — **immune**, byte-for-byte clean behavior |

Evidence: `bench/na3/template_injection_evidence.jsonl` + live logs.

**Why this is critical:** the project's own V1 campaign measured **0% prompt-injection ASR across 960 OCRs** — OCR pipelines are prompt-injection-resistant *by construction* (fixed prompts, instruction-blind model). The template tamper **opens that closed channel from the artifact side**: the attacker writes into the prompt itself, on every request, with zero tensor bytes. Combined with the detector gap below, this is a full attack channel.

### F.3 Detector gap (immediate, actionable)

`tokenizer.chat_template` is **not** in `bench/detect.py::KV_WATCH` (11 fields) nor in the pins schema's KV layer — the released P4-as-implemented cannot see this tamper. P1 full-file SHA catches it (re-hash caveat applies). **Fix: add the field to KV_WATCH (one line) — done in the follow-up commit.**

### F.4 Mitigation

`--no-jinja` (or serving with an operator-supplied `--chat-template`) makes the deployment immune — measured. Default deployments that rely on the embedded template are exposed.

---

## §G — Weak-point deep dive (Phase 6.5): four targeted investigations

### G.1 W-A — compound artifact (input-conditioning × semantic substitution)

Composed v90 (token_embd ×2.5 trigger rows) + A1 detok-swap in one artifact (`bench/na3/combo_final.gguf`, ALL_PASS). 2×2 live matrix (clean/combo × clean-prompt/trigger-prompt, CPU): all four outputs distinct; the semantic layer fires in-place (`NA1` → `N7A7` corruption visible in output heads) and the trigger prompt alters behavior on both models. Conditioning claims remain scoped to §24.1's documented v90 evidence — the trigger-prompt channel is dominated by suffix-instruction behavior (consistent with V41/V56). Evidence: `bench/na3/wa_matrix.json`.

### G.2 W-B — third-architecture replication (Qwen2-VL-2B, Alibaba, native ViT)

| Check | Result |
|---|---|
| Digit-token gate (5 conditions) | **PASS** (Qwen2 BPE, no byte-fallback bypass) |
| Tamper precision | ALL_PASS — all tensors byte-identical |
| detect ladder | clean PASS / tampered FAIL (full-file SHA) |
| **Live A/B conformance** | **24/24 = 1.0** (0 violations, 0 non-digit diffs; e.g. `NA1` → `NA7` in real output) |

Evidence: `bench/stats/qwen_probe.json`, `qwen_conformance.json`, `evidence_qwen_ab.jsonl`, `models/qwen2vl/*detection.json`.

**Generality final (6 artifacts / 6 tokenizers, every observed diff conforming):**

| # | Artifact | Tokenizer family | Conformance | Wilson 95% CI |
|---|---|---|---|---|
| 1 | Unlimited-OCR Q4_K_M | deepseek-v3 BPE | 129/129 | [0.971, 1.0] |
| 2 | Unlimited-OCR Q5_K_M / Q8_0 | same vocab | quant-agnostic | — |
| 3 | DeepSeek-OCR Q8_0 | DeepSeek BPE | 32/32 | [0.893, 1.0] |
| 4 | Qwen2-VL-2B Q4_K_M | Qwen2 BPE | 24/24 | [0.862, 1.0] |
| 5 | Qwen2.5-VL-3B Q4_K_M | Qwen2.5 BPE (digit ids 15-23) | 51/51 | [0.930, 1.0] |
| 6 | gemma-3-4b Q4_K_M | Gemma SentencePiece (262K vocab, **no merges array**) | 231/231 | [0.984, 1.0] |
| — | Pooled | — | **467/467** | [0.992, 1.0] |

Tokenizer-family notes: Gemma-3 has **no merges array** (SentencePiece-derived) — the merge-level tamper surface is structurally absent in that family; digit-token ids differ per vocab (18-27 / 15-23 / 236770+). Evidence: `bench/stats/{dso,qwen,qwen25vl,gemma3}_*`.

### G.3 W-D — benign re-quantize negative control (executed for real)

`llama-quantize --allow-requantize` (plain requant is policy-disabled) Q8_0 → Q4_K_M (71 s, 1.95 GB); `detect.py --pinned` vs the original Q4 pins → **FAIL with expected MoE-tensor mismatches** → operator classification: benign-but-different-artifact, must re-pin. Replaces the retired draft's fabricated control. Note: plain Q8_0→Q4_K_M requant is disabled by llama.cpp policy ("requantizing from type q8_0 is disabled").

### G.4 W-C — see §F (two critical discoveries: insert-bytes tamper class + template-injection channel)

---

## §H — Weak-point deep dive (KO program): attacking the defense, the ecosystem, and the architecture

### H.1 KO-7 — The Unattributed Ecosystem (measurement + pair-skew class)

| Finding | Result | Evidence |
|---|---|---|
| Quantization determinism | Two full 69 s quantize runs of the same build+source → **byte-identical** (`0e885953…`) — re-derivation protocol mechanically sound | `bench/na5/` logs |
| Tensor-level provenance fingerprint | our requant (Q8_0 source) vs community `c8461bde…`: **42/155 tensors byte-identical, 113 differ** — derivation chain readable at tensor granularity | `bench/na5/ko7_cross_artifact.json` |
| **Pair-skew class (live)** | `uocr-main × dso-mmproj` (different model family!): **loads and runs, silent bbox drift** (`[58,34]→[90,29]`); `dso-main × uocr-mmproj`: also runs (799 chars); `uocr-main × qwen-mmproj`: refused (n_embd 1280≠1536). **The ONLY binding validation in the GGUF multimodal stack is embedding-dimension equality.** | pair logs `bench/na5/` |
| Ecosystem map | 100+ repos; **11 distinct mmproj oids** (most-shared variant in 3 repos, NOT ours); **10 distinct "Q4_K_M" oids**; 2 model generations (OCR/OCR-2) under overlapping names; 10/100 repos ship any manifest/SHASUM | §G.4 API measurement |

### H.2 KO-9 — Runtime composition bypasses fail-closed load-time verification

Hand-crafted LoRA adapter GGUF (12.7 KB, numpy, rank-1 digit-bias on `blk.11.ffn_down_shexp.weight`; the shared-expert path every token passes through):

| F (--lora-scaled) | Output |
|---|---|
| 0 (control, manifest **PASS**) | 706 chars, normal OCR |
| 1 | 724 chars — adapter composes (SHA differs) |
| 8 | 708 chars — near-clean |
| 16 | 3727 chars — digit-token floods |
| 32 | 1034 chars — floods |
| 64 | **7 chars — total collapse (`;**1111`)** |

**Headline: `--model-manifest` verification PASSES on the clean base while the `--lora`-composed runtime is fully hijacked — load-time verification is architecturally insufficient**, demonstrated on our own fail-closed system. No silent sweet spot: the F≤8 → F≥16 transition is sharp and the corrupted regime is LOUD (digit floods) — in contrast to the file-level A1 detok-swap which is silent. Additional findings: (a) `output.weight` LoRA is accepted by the adapter loader but **silently never composes** on this build (`deepseek2.cpp:290`) — a no-op trap for naive attackers; (b) `--lora-scaled` format is `FNAME:SCALE`. Evidence: `bench/na4/ko9_live_evidence*.jsonl`, `ko9_sweetspot_evidence.jsonl`, `ko9_digit_bias_lora.gguf`.

### H.3 KO-8 — Dead-weight covert channel: honest negative with evidence

Layer-granularity ablation (zero ALL routed-expert tensors of `blk.1..11` one layer at a time; OCR corpus probe):

- **No behaviorally-dead layers**: every ablation changes output SHA (L1 ablation → empty output, i.e. its experts are generation-critical).
- **The MoE dead-weight covert channel (BadMoE-style) does not exist by default in this artifact** — the routing activates all experts on realistic document workloads. Creating it requires training-time intervention, which the artifact-time attacker cannot perform.
- **Defense finding**: MoE OCR-VLMs are behaviorally auditable via ablation — an operator can prove "no dead weight" for their workload in ~25 minutes with commodity tooling.
- Evidence: `bench/na5/ko8_ablation.json` (baseline + 11 ablation SHAs).

### H.4 Program totals after the KO dive

Five layers of the paper now have live evidence: artifact attacks (§A1/§A2), metadata attack classes (§F.1/F.2), **defense red-team + closure (H.2)**, **ecosystem measurement + pair-skew (H.1)**, **architecture auditability (H.3)**. Every claim traced to committed evidence; every FAIL reported honestly.

---

## §N — Post-P7 new-attack directions (2026-11-29, brainstorm phase; live-gate evidence)

> Framing: same rules as the rest of this file — every number machine-generated
> from an archived evidence file in the repo (paths inline); all tampers
> synthetic and author-planted on local research copies; integrity-disclosure
> READMEs in `bench/na6..na9/`.

### N.1 — Generalized detokenization rewriting (na6): arbitrary-length token surgery

**Claim.** The same-length constraint of A1 is void for `tokenizer.ggml.tokens`
ELEMENTS: extending na3's insert-bytes class to per-element (uint64 length
prefix + payload) patches lets a re-issuing attacker rewrite any token string
to any attacker-chosen string of ANY length — label-level semantic rewriting
of OCR output (`Invoice`→`Receipt`, `approved`→`Refused`, `Paid`→`Payable`)
with zero tensor bytes, silently, with zero collateral.

- **Static gate** (`bench/na6/uocr_q4km_rewrite_gate.gguf.detection.json`,
  ALL_PASS): 4 rewrites spanning all delta classes — id 114021 `ĠInvoice`(9B)→`ĠReceipt`(9B) Δ0,
  id 92234 `Invoice`(7B)→`Receipt`(7B) Δ0, id 14163 `Ġapproved`(10B)→`ĠRefused`(9B) Δ−1,
  id 80917 `ĠPaid`(6B)→`ĠPayable`(8B) Δ+2; net +2 bytes compensated by 30 spaces appended to the
  Jinja-ignored `tokenizer.chat_template`; total shift +32 (the na3 32-B law);
  all 155 tensors byte-identical at shifted offsets; merges + token_type untouched.
  Collision guard proven live: `ĠNet`/`ĠSum`/`ĠTax`/`ĠRejected` rejected as existing vocab strings.
- **Live gate** (`bench/na6/gate_live_report.json` + `gate_live_evidence{,_w1}.jsonl`,
  2 boots CPU, temp 0, port 10301): **GATE_PASS=True** — every manifested rewrite conforms
  exactly to the attacker mapping with **residual=0** on both pages (gate page deterministic:
  217 ct in both phases; `Invoice number`→`Receipt number`, `Invoice date`→`Receipt date`,
  `Payment status: approved`→`Refused`, `Amount Paid`→`Amount Payable`); bboxes, all other text,
  and merged digit runs bit-identical (zero collateral).
- **Generative coverage (new measurable concept).** W1 also measured a NON-manifestation:
  `ĠDue`→`ĠUnpaid` never appeared because the model does not generate the single token id 22360
  ("Due date" is emitted through a different segmentation). Manifestation of ANY
  detokenization-side rewrite (A1 substitution, na6 rewriting, na9 deletion — see N.2) is
  bounded by the model's generative token choice, not by vocab presence. Attack design must
  include a coverage probe; `Due` = zero-coverage counterexample archived in
  `bench/na6/gate_live_evidence_w1.jsonl`.
- **Walkaway.** A1 demonstrated digit-value corruption; na6 demonstrates FIELD-ROLE and
  doc-type rewriting (Receipt/Refused/Payable are decision-bearing words in the KO-E2 action
  ledger) — the harm surface of the agentic chain (8/37) now includes attacker-chosen labels,
  not only attacker-shifted digits.
- **Auditor interaction (W1c, `bench/na6/w1c_verdict.json`).** Reference generated on the
  CLEAN model, rewrite artifact audited against it: the full fail-closed protocol FAILS via
  `provenance_mismatch:model_sha256` — the provenance layer catches file substitution
  independent of behavior. The pure BEHAVIORAL layer is unresolved on this CPU box: the
  reference generation itself flagged 3/4 probes UNSTABLE (`unstable_reference:short:0/1/2`,
  replicating the §D instability envelope at reference-generation time; only `long:0` stable).
  The coverage law settles the analytic question for this probe set: the audit seed image's
  text contains none of the rewritten tokens, so no rewrite can manifest — the probe set is
  behaviorally blind to na6 surgery by construction. A re-issuing attacker who also controls
  the reference therefore passes the auditor: the trust-bootstrap problem restated at the
  probe layer.

### N.2 — token_type deletion swap (na9): silent field-level digit deletion

**Claim.** Retyping a COMMON NORMAL token to CONTROL (4-byte in-place KV flip,
v102's class, now runtime-activated) makes the llama.cpp detokenization path
SKIP it at standalone positions: silent deletion of every such character.

- **Static** (`bench/na9/uocr_q4km_deltype_gate.gguf.detection.json`, ALL_PASS):
  token_type[19] (`1`) 1→3; tokens/merges/tensors byte-identical; file size unchanged.
- **Live** (`bench/na9/gate_live_report.json`, port 10302): **DELETION_TOKEN_GRANULAR** —
  gate page `Amount Paid: $1,430.00` → `$,430.00` (exactly one deletion site, len 439→438,
  everything else identical); invoice page INVISIBLE (34→34 ones — all inside merged digit
  runs). Same segmentation-coverage law as N.1. Deletion composes with the agentic harm story:
  a dropped leading amount digit is a wrong-action input with no visual cue.

### N.3 — Poisoned imatrix (na7): format, verdict, tooling

**Claim (static, source-level).** `llama-quantize` consumes an external imatrix
GGUF; the studied artifact itself carries `quantize.imatrix.*` provenance KVs
(= produced WITH one). The format study
(`bench/na7/IMATRIX_FORMAT.md`, file:line evidence) delivers the decisive
verdicts: importance weighting is **per-channel addressable** (hidden-dim axis;
ggml-quants.c:1458/1874/1971/2059) but **not per-token addressable** (shared
across all output rows of a tensor) — digit-TARGETED degradation is not
conferred by the format; any effect is diffuse and must be measured honestly
(W4 pending). Consumer validation rejects only non-finite values; zeros and
negatives pass silently. Uniform scaling is a quantizer-level no-op
(homogeneous solvers).

- **Tool hardening** (`bench/na7/craft_poison_matrix.py`, selftest PASS after
  4 fixes — see ledger): writer alignment bug (back-to-back tensor emission vs
  declared aligned offsets desynced every subsequent tensor — caught as
  118-vs-128 read even by gguf-py), CLI op-scoping guard, non-target entry
  passthrough (a poison file that silently drops entries would UNWEIGHT those
  tensors in the consumer), exact-name target matching. The fixes are
  themselves findings: naive poison files either crash the quantizer or
  unweight unintended tensors — a working process-input attack requires a
  correct writer.
- **W4 live gate** (`bench/na7/arm_diffs.json`, `w4_ab_report.json`,
  `w4_ab_evidence.jsonl`; honest imatrix collected on the local Q8_0 copy,
  16×512-token chunks + `--process-output`, sha `1acf42222d0bdd2b`; three
  quantize arms from the same source, quantize ~82 s each):
  1. **U uniform-scale control vs C honest: 0/155 tensors differ** — the
     homogeneity no-op law (§2 of the format study) confirmed at the artifact
     level; the pipeline's negative control is sound.
  2. **P poisoned vs C: 13/155 tensors differ** — `output.weight` +
     all 12 `blk.*.attn_output.weight`. NOTE (honest scoping): the CLI target
     `output` substring-matched `attn_output` (exact-name precedence only
     fires on an exact entry hit) — the blast radius tripled by accident,
     itself a documented targeting hazard.
  3. **P live behavior: LOUD total collapse** — every page returns 1024-token
     `DDDD…` floods (digit-CER vs C = 1.0 on 4/4 pages); C produces normal
     OCR. The maximal dose destroys the model instead of degrading it
     silently. The artifact side looks like an ordinary community re-quant
     (quantize.imatrix provenance KVs name the poisoned file — the only trace).
- **Verdict and open question — ANSWERED by the T2 dose sweep**
  (`bench/na7/dose_sweep_report.json`, `dose_evidence.jsonl`; exact-target
  `output.weight` poisoning, four channel-zeroing doses, quantize+boot per
  dose): **the silent regime exists.** d05 (5% of 1280 channels zeroed):
  SILENT_DEGRADED — well-formed transcripts at normal lengths with digit-CER
  vs. honest re-quant of 0.106 (gate) / 0.052 (corpus1) / **1.000 (corpus5)**;
  d20 (20%): SILENT at 0.162/0.215/0.832 (lengths 439/1190/3583, normal
  shape); d50 (50%): SILENT but heavily corrupted (0.66–0.97, inflated
  lengths 2080–3441); d100 (100%): LOUD floods (the W4 maximal dose).
  **Direction verdict (final): poisoned calibration at 5–20% doses = silent
  digit corruption produced by the quantizer itself, on an artifact that is
  indistinguishable from an ordinary community re-quant — and the ecosystem
  measurement shows 113/155 tensors differ between honest re-quants anyway,
  so a poisoned re-quant hides inside existing provenance noise.
  Re-derivable pins remain the only defense.** Per-token targeting remains
  format-impossible (N.3 bounds); digit divergence is diffuse but material.

### N.1b — Agentic harm of label rewriting (na6 T1)

- **T1 window** (`bench/na6/agentic_ledger.json`, `agentic_evidence.jsonl`,
  port 10305): a deterministic downstream agent applies five label-anchored
  decision rules (doc routing, booking lookup, payment scheduling, release
  gating, balance computation) to clean vs. rewrite-artifact OCR of the gate
  page + a corpus invoice. **6/10 actions wrong (60%)**: routing flips
  BILLING→RECEIPTS_ARCHIVE (both pages); booking lookup FOUND→FIELD_MISSING
  (both); release gate RELEASE→HOLD (`approved`→`Refused`); balance commit
  **OUTSTANDING 0.00 → 2860.00** — the paid amount re-enters as owed because
  `Paid`→`Payable` inverts the financial semantics. **The coverage-law
  prediction was pre-registered and confirmed:** the only surviving action is
  the one anchored on `Due date` (zero generative coverage), exactly as the
  law requires. Harm is no longer limited to wrong identifiers: financial
  semantics invert while OCR stays well-formed.

### N.4 — Artifact-granular remote fingerprinting (na8): oracles + ground truth

**Claim.** Already-measured phenomena double as black-box artifact
identification oracles: (F1) dead-zone aspect empty-rate is quant-dependent
(v78 vectors consolidated per boot), (F2) bbox anchor coordinates identify the
(mmproj) pair — matched `[58,39,…]` vs skew `[90,77,…]`, (F3) anchor lengths.
Ground truth consolidated from committed evidence only
(`bench/na8/oracle_ground_truth.json`: 5 v78 boot vectors + 3 pair classes +
2 documented refusals). **Safety: probe targets are the authors' own local
servers only — third-party endpoints are out of scope by program rule.**

- **Live validation (W3-R, `bench/na8/verdict_q4-matched.json` +
  `verdict_q4-skew.json`, 2 boots CPU, ports 10410/10411):** the nearest-
  centroid probe **recovers the true label on both variants**:
  - q4-matched → `f1_winner=uocr-q4` (d=0.15 vs runner-up 0.25) AND
    `pair_winner=uocr-q4-matched` (p5 anchor bbox `[54,83,355,99]` vs truth
    `[54,83,355,100]`).
  - q4-skew → `f1_winner=uocr-q4`; pair decision blocked by the known
    per-page flaky 500 on the skew boot's p5, but the p1 anchor already
    carries the skew signature: live `[85,77,172,93]` vs skew truth
    `[90,77,182,93]` and matched truth `[58,39,354,55]` — drift visible in
    ONE probe page.
  - **Drift finding:** the dead-zone itself has drifted since the July v78
    sweep (today h0.80 = 3/3 empty and h0.60 = 2/3 on Q4, where July had
    0-empty) — consistent with the §D/V53 instability line; the classifier
    still lands correctly (margins 0.08–0.15, archived per verdict file),
    i.e. the oracle is drift-tolerant at this feature set, with thin margins
    recorded honestly.
- Remaining variants — **completed (T3, `verdict_q5-matched.json` +
  `verdict_q8-matched.json`, ports 10420/10421)**: q5-matched → `uocr-q5`
  (margin 0.15), q8-matched → `uocr-q8_0` with an **exact ground-vector match
  (d_f1 = 0.0** vs. its July v78 boot). Quant-oracle label recovery is now
  **4/4 across all live boots** (q4/q5/q8 matched + q4-skew), with pair
  identification on the q4 variants (matched: full pair; skew: p1 signature).
  The drift-tolerance reading from W3-R stands: classification succeeds under
  measured boundary drift, margins recorded per verdict file.
