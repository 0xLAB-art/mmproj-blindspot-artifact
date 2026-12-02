# COVERAGE MODEL — Tamper algebra × defense primitives (Phase 5.3)

Artifact algebra. An OCR-VLM deployment artifact is a pair of GGUF files:
main $M$ (155 tensors $T$, 41 KV fields $K$, tokenizer arrays $A$ = tokens[129,280] · merges[127,741] · token_type[129,280], quant layouts {Q4_K, Q5_K, Q8_0}) and vision projector $P$ (476 F16 tensors $U$).
A **tamper** is an edit to exactly one datum: $(d, c)$ where $d \in T \cup U \cup K \cup A$ and $c \in$ {scale-d (superblock fp16 scale ×c), set-q (payload rewrite), swap-string (same-length byte swap), flip-entry (single-entry value change), set-kv (metadata value rewrite), zero-rows (row zeroing), insert-bytes (length-changing header edit)}.

Defense primitives (frozen V2 naming): **P1** full-file SHA of $M$ and $P$ · **P2** per-row SHA of `token_embd.weight` · **P3** per-tensor SHA across all $155+476$ tensors · **P4** per-KV SHA (metadata) + per-entry SHA (tokenizer arrays) · **P5** inference-time output-SHA auditor vs a clean reference.

Coverage verdict vocabulary: **CATCH** (empirically demonstrated with archived evidence) · **miss** (empirically missed) · **pred-CATCH / pred-miss** (predicted by the algebra, no dedicated evidence file yet) · **bypass** (works but defeated by the re-issue scenario).

## 1. Coverage matrix (evidence-backed cells only where a file exists)

| Tamper class (representative) | P1 | P2 | P3 | P4 | P5 | Evidence |
|---|---|---|---|---|---|---|
| scale-d on token_embd (v90) | CATCH† | CATCH | CATCH | miss | CATCH | `bench/_archive/v90/detection_row_sha.json` (10/129,280 rows diverge, range-exact); v90 file SHAs + live output divergence in `RESULTS.md §24` |
| scale-d on non-token tensor (v94/v96/v97/v98/v100) | CATCH† | miss | CATCH | miss | CATCH (v94, v96 live) / pred-CATCH others | `bench/_archive/v94/v94_attack_detection.json`, `bench/_archive/v96/v96_detection.json`, `bench/_archive/v97/v97_detection.json`, `bench/_archive/v98/v98_detection.json`; live `bench/v94/live_evidence/v94_live.jsonl`, `bench/v96/live_evidence/v96_live.jsonl` |
| swap-string, input-side (v92) | CATCH† | miss | miss | CATCH | CATCH | `bench/_archive/v92/detection_tokens_hash.json` (per-entry diff set = exactly the 6 swapped ids); live divergence `RESULTS.md §24` (v92 subsection) |
| swap-string, output/detok side (A1, v92-twin) | CATCH† | miss | miss | CATCH | CATCH | `bench/na1/*_detection.json` (all-tensor SHA equal), `bench/na1/score_live.json` (129/129 conforming diffs; P5 SHA divergence) |
| flip-entry in merges (v101) | CATCH† | miss | miss | CATCH | pred-CATCH | `bench/_archive/v101/v101_detection.json` |
| flip-entry in token_type (v102) | CATCH† | miss | miss | CATCH | pred-CATCH | `bench/_archive/v102/v102_detection.json` |
| set-kv (v99 rope.dimension_count) | CATCH† | miss | miss | CATCH | pred-CATCH | `bench/_archive/v99/v99_detection.json` |
| zero-rows on $P$ (v104) | CATCH (incl. $P$) / bypass if P1 hashes $M$ only | miss | CATCH | miss | CATCH (4/4) | `v104_detection.json` (repo root: cross-file cosign over `mm.model.fc.weight`), `bench/v106/evidence/audit_2026073*.jsonl`, `bench/_archive/v106_evidence/audit_20260729_183500.jsonl` |
| compound scale-d + swap-string (v90+v92+v94) | CATCH† | CATCH (v90 component) | CATCH | CATCH (v92 component) | CATCH | `bench/v94/live_evidence/combined_live.jsonl` |
| length-conditioned composition (v105 = v97+v99) | CATCH† | miss | CATCH | CATCH | pred-CATCH (needs long-prompt probe) | `bench/_archive/v105/v105_{row,kv}_detection.json` |
| insert-bytes in header KV (A4) | CATCH† | miss | miss | pred-CATCH | pred-CATCH | probe pending (Phase 2 Task 2.5) |

† P1 is CATCH on any byte-differing file but is **bypassed** in the model re-issue scenario: the attacker publishes the tampered file with its own fresh SHA. This is why P3/P4 (which hash *data items*, not the file) are the load-bearing static layers.

## 2. Structural coverage theorems (algebra, not experiments)

- **T1 (tensor coverage).** P3 catches every tamper with $d \in T \cup U$, because any edit to tensor bytes changes the tensor's SHA. Evidence pattern: all six scale-d rows + v104 above.
- **T2 (metadata coverage).** P4 catches every tamper with $d \in K \cup A$ where the edit changes the hashed bytes, because KV/array entries are hashed per item. Evidence: v92/v99/v101/v102.
- **T3 (orthogonality).** Tensor-side tampers (T1 set) are invisible to P4, and metadata-side tampers (T2 set) are invisible to P3 — a single-side static defense cannot cover both. Evidence: the matrix rows; formalizes the repo's empirical "no single non-trivial primitive suffices" finding.
- **T4 (auditor reach).** P5 catches every tamper that changes the output byte-string on ≥1 probe — including re-SHA'd artifacts that defeat P1–P4 with attacker-controlled pins. Limits: closed-world probe set (image-conditioned triggers outside the probe set are out of reach — the A2 experiment is designed to demonstrate this), and it cannot distinguish tamper from benign drift without a pinned reference. **Selectivity limit (A2, pre-registered):** raw output-SHA divergence is a *tripwire*, not a *classifier* — clean reruns also diverge under sampling nondeterminism (`bench/na2/selectivity_verdict.json`: pre-registered `sha_divergence_rate` criterion 1.0/1.0 = **FAIL**; magnitude fallback `mean_rel_len_change` ratio 5.53 = **PARTIAL_SELECTIVITY**). A P5 deployment must alert on divergence but triage on effect magnitude and probe pattern.
- **T5 (reference trust).** P1–P4 all reduce to comparing against **pins**; if the attacker controls pin generation (distribution-time compromise), static coverage is void. Residual defense: P5 against a reference model the defender obtained through a separate channel, plus signed-manifest provenance (docs/MANIFEST_FORMAT.md). This is the open bootstrap problem of THREAT_MODEL_V2.

## 3. Per-quantization note

The tokenizer arrays and KV metadata are quant-independent; tensor layout constants differ (Q4_K 144 B / Q5_K 176 B / Q8_0 34 B superblocks) but coverage logic is layout-agnostic (SHA over bytes). The A1 experiment confirms identical attack effect and identical P4 coverage on Q4_K_M / Q5_K_M / Q8_0 (`bench/na1/evidence_{tampered,q5,q8}.jsonl`).

## 4. Negative controls

- Clean pair against the all-tensor pinned check: PASS, zero false positives (`bench/na1/live_evidence/pins_test.json`, orchestrator run 2026-11-28, 22.3 s).
- Benign re-quantization: pins are pipeline-specific; an operator re-quantizing must re-pin (hash-propagation discussion retired from the old draft is re-entering via docs/MANIFEST_FORMAT.md with the same conclusion).
- P5 false-positive control: identical probe suite against a clean-pair server is byte-stable at temperature 0 (`bench/na1/score_live.json` clean side; `bench/v106/audit.py --baseline-check`), while the A2 trigger/clean comparison shows divergence-based *selectivity* fails — see T4.

## 5. Coverage theorem + open items

**Coverage theorem.** For the artifact algebra $T \cup U \cup K \cup A$ and the frozen P1–P5 ladder: (i) P3 covers exactly the tamper classes with $d \in T \cup U$ (T1); (ii) P4 covers exactly the classes with $d \in K \cup A$ that change hashed bytes (T2); (iii) the two cover sets are disjoint (T3), so any static deployment covering the full algebra needs **both** P3 and P4; (iv) P1 covers every class at file granularity but is void in the re-issue scenario (†); (v) P5 is the only primitive whose coverage survives re-issued pins (T4), at the price of the reference-trust root it shares with P1–P4 (T5). Therefore: **full-spectrum, re-issue-resistant coverage = P3 ⊕ P4 ⊕ P5 evaluated against an independently obtained reference**; docs/MANIFEST_FORMAT.md is the distribution-time form of that reference, and `bench/pins/clean_pair_pins.json` (155 tensor SHAs + watched KV fields for $M$, mmproj pins for $P$) is its local instantiation.

**Open items (TODO).**
- **audit.py live acceptance** — `bench/v106/audit.py` (the P5 auditor, Algorithm 1 of RESEARCH_PLAN_V2) has archived evidence (`bench/v106/evidence/audit_2026073*.jsonl`, `bench/_archive/v106_evidence/`), but a fresh live-acceptance pass must be run before camera-ready: `--gen-reference`, then ≥5 `--baseline-check` boots on the clean pair (false positives must be 0), then one audit against a tampered pair (expected verdict FAIL with first diverging probe logged). This converts the remaining pred-CATCH cells (v99, v101, v102, v105, A4 rows) into CATCH.
- A4 (insert-bytes) probe pending (Phase 2 Task 2.5) — that row stays pred-CATCH until the probe lands.
- A2 input-conditioned triggers remain outside the closed-world probe set by design (T4 limits; `bench/na2/selectivity_verdict.json`).
