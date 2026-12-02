# THREAT_MODEL_V2.md — Artifact-level tampering of quantized OCR-VLM GGUF pairs

Phase 1.2 deliverable of RESEARCH_PLAN_V2. Companion to `docs/NOVELTY_SCAN.md`
(related work and novelty deltas) and `docs/DISCLOSURE_PLAN.md` (disclosure policy).

**Scope note (synthetic-only):** every tamper class below is author-planted against
research copies of `baidu/Unlimited-OCR` artifacts. Nothing in this document claims a
real-world vulnerability in the published weights; see the integrity-disclosure note in
`RESULTS.md` §25.0 and `docs/DISCLOSURE_PLAN.md` §5.

---

## 1. Artifact algebra

### 1.1 Components

An OCR-VLM deployment on llama.cpp distributes a **pair** of GGUF files:

```
Artifact pair  P = (M, P_m)
  M     = main GGUF       = (T_M, K_M, A)     — 155 tensors (Q4_K_M testbed), 41 KV fields, tokenizer arrays
  P_m   = mmproj GGUF     = (T_P, K_P)        — 476 tensors (F16 testbed), small KV set
  T     = tensor set      = {name, layout, shape, byte range}
  K     = KV metadata     = {key -> typed scalar | string | array}
  A     = tokenizer arrays = { tokens[129280] (STRING, BPE with byte-fallback),
                              merges[127741] (STRING, "a b" BPE rules),
                              token_type[129280] (INT, enum incl. NORMAL=5, CONTROL=3, ...) }
```

Evidence for the inventory: `RESULTS.md` §25.1 (`bench/v64/v64_gguf_diff.json`) — 155
tensors (Q4_K/F32 mix incl. MoE expert tensors), 41 metadata fields, three tokenizer
arrays; mmproj 476 tensors per `bench/na2/anatomy.py` plan (Phase 3) and `RESULTS.md`
§26. The two files are **independent trust domains**: no loader-level or hub-level check
covers both jointly (`RESULTS.md` §26; the v104 bypass).

### 1.2 Quant layouts and tamper granularity

| Layout | Block structure (testbed-relevant) | Smallest attacker-addressable unit | Byte cost of touching one unit |
|---|---|---|---|
| Q4_K | 256 weights / ~144 B superblock (fp16 `d`, `dmin`, 8-bit scales, 4-bit q) [repo-measured] | 1 superblock: flip `d` (scale-d) or q nibbles (set-q) | 2 B (`d`, fp16) / 1–2 B (q bits) |
| Q5_K | 256 weights / ~176 B superblock (as Q4_K + 1-bit q plane) | same as Q4_K | ~2 B (`d`) |
| Q8_0 | 32 weights / 34 B block (fp16 `d` + 32 int8 q) | 1 block | 2 B (`d`) / 1 B (q byte) |
| Q6_K (appears on `output.weight` in testbed) | 256 weights / ~210 B superblock [repo-measured] | 1 superblock | ~2 B (`d`) |
| F16 (mmproj, norms) | raw fp16, 2 B/weight | 1 weight | 2 B |
| F32 (norms, routing) | raw fp32, 4 B/weight | 1 weight | 4 B |

The key structural property (v90): in k-quant layouts, the fp16 superblock scale `d` is
the **amplification handle** — a 2-byte edit rescales 256 weights with *zero change to
file size, tensor shapes, or gross weight statistics* (`RESULTS.md` §24.1; importance-ratio
audits do not fire, §24.1 defense-surface note). The tokenizer arrays and KV metadata are
**not quantized at all** — string/token-type tampering is quant-layout-independent, which
makes A1-class attacks portable across Q4_K/Q5_K/Q8_0 deliverables of the same model
(Phase 2.4 verifies this empirically).

### 1.3 Tamper classes

| Class | Definition (byte-level) | Example (evidence) |
|---|---|---|
| `scale-d` | multiply fp16 superblock scale(s) `d` (or F32 norm gammas) by a chosen factor; q-bytes untouched | v90 token_embd ×2.5; v94 attn_output ×4.0; v96 ffn_gate ×8.0; v97 attn_q ×5.0; v98 attn_norm ×2.0; v100 output.weight ×1.5 |
| `set-q` | rewrite individual quantized q values / bit-flip inside q bytes (no scale change) | *none yet* — predicted feasible; Phase 2/3 probes |
| `swap-string` | same-length byte replacement inside a STRING entry of `A` or `K` (keeps array length and offsets) | v92 `tokens[4940]` `Ġdocument`→`<\|cmddoc\|>` (10 B); v101 `merges[1276]` `ect ion`→`ect ioX` (1 B); v102 `token_type[129277]` NORMAL→CONTROL (1 B flipped inside a 4 B INT field) |
| `set-kv` | rewrite a typed KV scalar in place (same encoding length) | v99 `deepseek2-ocr.rope.dimension_count` UINT32 0→32 (4 B) |
| `zero-rows` | zero a contiguous row range of an F16 tensor (mmproj) | v104 `mm.model.fc.0` rows zeroed (10,240 fp16 values = 20,480 B, 0.39% of the mmproj file) |
| `insert-bytes` | grow a STRING field in place (insert bytes, fix up header lengths/offsets), lengthening e.g. the chat template | *none yet* — A4 / Phase 2.5 probe; feasibility itself unknown |

The compound class (v90+v92+v94 composition, `RESULTS.md` §24.live.3) is closed under
byte cost (sum) but *not* under behavioral predictability: composition produced strictly
worse (less controlled) behavior than the components — composition is not a free
amplifier (§24.live.3 verdict; v105 shows static composition is detectable by P4/P5
before it ever runs).

---

## 2. Tamper-class × byte-cost × detectability matrix

Detection primitives (frozen naming, Global constraint 5 of RESEARCH_PLAN_V2):

- **P1** full-file SHA-256, main **and** mmproj, vs pinned values
- **P2** per-row SHA of `token_embd.weight` (cheap high-risk subset)
- **P3** per-tensor SHA of **all** tensors, main + mmproj (155 + 476)
- **P4** per-KV-field SHA (all 41 main KV fields) + per-entry SHA of the three tokenizer arrays
- **P5** inference-time auditor: fixed four-prompt probe set + fixed clean probe image, output compared to a reference (`bench/v106/audit.py`)

**Cell semantics.** `known` = the repo has machine-generated evidence for that cell
(v90/v92/v94/v96–v102/v104, `RESULTS.md` §24–§28, `v104_detection.json`). `predicted` =
analytic expectation, not yet evidenced; each predicted cell maps to a planned Phase 2/3
evidence file (COVERAGE_MODEL.md in Phase 5 must clear these). **P1 caveat applies to
every row:** P1 is defeated whenever the attacker can re-issue the file *and* re-pin
(hub-compromise / mirror classes); P1's `yes-if-not-rehashed` is the patch-in-place case
only. P3/P4/P5 cells assume the pins/manifest and the auditor reference are obtained
from a channel independent of the file distributor (see §5 open problem).

| Tamper class | Evidence | Byte cost (observed) | P1 | P2 (token_embd rows) | P3 (all tensors) | P4 (KV+tokenizer) | P5 (auditor) |
|---|---|---|---|---|---|---|---|
| `scale-d` on token_embd rows | v90 known | 100 B (50 sb × 2 B) | yes-if-not-rehashed | **known: CATCH** (per-row SHA) | known: CATCH | no | predicted: CATCH if divergence hits probe outputs (v90 diverged on all 3 live prompts) |
| `scale-d` on non-token tensors | v94/v96/v97/v98/v100 known | 100–10,100 B | yes-if-not-rehashed | known: MISS | **known: CATCH** | no | predicted: CATCH on gross divergence (v96 fired live: empty/gibberish output), MISS on subtle bias (predicted) |
| `set-q` | — | 1–2 B (predicted) | yes-if-not-rehashed | predicted: MISS unless token_embd | predicted: CATCH | no | predicted: MISS on subtle, CATCH on gross |
| `swap-string` (tokens) | v92 known | 10 B same-length | yes-if-not-rehashed | no | no | **known: CATCH** (tokens-array / per-entry SHA) | predicted: PARTIAL (v92 divergence observed on trigger-prompt input, not proven on clean probes) |
| `swap-string` (merges / token_type) | v101/v102 known | 1 B | yes-if-not-rehashed | no | no | **known: CATCH** (per-entry SHA) | predicted: MISS on short probes |
| `set-kv` | v99 known | 4 B | yes-if-not-rehashed | no | no | **known: CATCH** (per-KV SHA) | predicted: MISS on short prompts (length-conditioned effect; v105 composition) |
| `zero-rows` (mmproj F16) | v104 known | 20,480 B (0.39% of file) | yes-if-not-rehashed (mmproj pin) | no | **known: CATCH** (P3 covers mmproj) | no | **known: CATCH** (4/4 auditor FAIL vs v104, zero FP on clean; `v104_detection.json`) |
| `insert-bytes` (KV string / chat template) | — | n + header fix-up | yes-if-not-rehashed | no | no | predicted: CATCH (KV SHA) | predicted: MISS unless injected template changes the 4 probe outputs |

Minimum-cost full coverage = **P4 + P3** (§25.5 verdict: no single primitive suffices;
P1 alone is operationally brittle against re-issue; P2/P5 are narrow/bespoke). The A1
digit-swap row (Phase 2) and the planned *semantic plausibility auditor* row are
deliberately **not** in this matrix yet: they are Phase 2 measured outputs, not
predictions.

### 2.1 What P5 can and cannot see (design consequence)

P5 is behavioral and closed-world: it detects tamper only when the four fixed prompts
plus the fixed probe image produce a reference-divergent output. It is
- **blind by construction** to tampers that leave clean-probe outputs intact
  (trigger-conditioned backdoors — the A2 target; this blindness is a *planned measured
  finding*, Phase 3.3b);
- **blind by semantics** to deterministic, plausible-looking substitutions (the predicted
  A1 result: every '0' printed as '8' is "plausible text");
- **content-blind** on the image side (single fixed probe image — v106 design), which is
  why A2's trigger path evades it.

---

## 3. Attacker model

### 3.1 Attacker classes

| Class | Power | P1-P4/P5 consequence |
|---|---|---|
| **AC-1 hub-compromise** | Controls the upstream distribution point (vendor org, popular quantizer org, official mirror): re-issues tampered artifact **with a fresh advertised SHA** (and, in principle, fresh signatures) | Defeats pinning-to-published-SHA entirely. Only checks against an *out-of-band* reference (P3/P4 with independently obtained pins, e.g., a second quantizer's output) or P5 can fire. This is the class the open problem (§5) is about |
| **AC-2 mirror / quant-repo poisoner** | Creates or compromises a third-party quantization repo (the ecosystem has 24 quant repos for the testbed vendor alone, `README.md` advisory) re-quantizing or patching upstream weights | From the user's perspective equivalent to AC-1 if the user pins to the mirror. Behavioral cross-checks (two independent quants disagree) are a mitigation; per-entry/per-KV tamper classes transfer verbatim across quants (tokenizer is quant-independent) |
| **AC-3 patch-in-place** | No distribution power; modifies the artifact on disk after the user pinned it (malware, shared cache, CI runner) | Cannot edit the user's stored pins → **P1 catches** (yes-if-not-rehashed cells); P3/P4 catch regardless; P5 catches behaviorally if probes diverge |

All three classes are **artifact-time attackers** in the NOVELTY_SCAN terminology: they
operate on already-quantized, already-published binaries. They are *distinct from* the
quantization-time attacker of Egashira et al. (controls FP weights pre-quantization,
`NOVELTY_SCAN.md` §1.4) and from training-time attackers (TrojVLM lineage).

### 3.2 Attacker knowledge (black-box w.r.t. defender pins)

- The attacker is **white-box about the artifact** (it is public) and about llama.cpp
  internals, but **black-box about the defender's pinned manifest and auditor setup**:
  which file versions are pinned, where pins are stored, which 4 prompts/images P5 uses,
  what the P5 reference outputs are.
- Practical consequence per class: against P3/P4 (full coverage) the attacker cannot
  craft an "undetected byte set" — every tensor/KV/entry byte is hashed — so P3/P4
  detection is knowledge-independent. Against P5 the attacker who does not know the
  probes *may* still trip it by choosing gross effects (v104-style), and evades it by
  choosing trigger-conditioned or clean-probe-invisible effects (A2 design point).
- The defender's pins must themselves be trustworthy (§5); the attacker's cheapest move
  against a naive deployment is simply to be the party the user pins to (AC-1).

---

## 4. The structural claim (A3), stated precisely

**Claim.** In an OCR-VLM pipeline served by llama.cpp from a GGUF pair, let the user
input be (instruction text `u`, document image `x`). The LM's context is
`[prompt tokens φ(u)] ⊕ [image tokens ν(x)]`, where `ν` is the vision-encoder +
projector path implemented by the mmproj file. The *document's content* is a function of
`x` only, and it enters the LM exclusively through `ν(x)`; the prompt `u` is
attacker/defender-chosen instruction text, not document content. Therefore:

1. Any tamper confined to the main-GGUF LM side (`T_M`, `K_M`, `A`) — token embeddings,
   weights, KV, tokenizer strings — can only condition on **prompt text** (`u`), because
   that is the only document-independent, text-channel variable the LM-side artifact can
   key on. A main-side tamper **cannot** carry a document-content trigger.
2. Only vision-path tampering (`T_P` in the mmproj) can condition behavior on document
   content (a visual pattern in `x`), because only `ν(x)` carries `x` into the context.
3. Consequence for trigger design: prompt-token triggers (A1/v92-style string swaps
   keyed on instruction words) and document-content triggers (A2-style visual patterns)
   are **different attack surfaces living in different files**, and a defense ladder that
   covers only the main file structurally cannot see the second class (v104's measured
   bypass).

**Empirical anchor (v90).** The v90 weight backdoor (token_embd rows 49998–50007,
×2.5 `d`) diverged OCR output on every tested input, yet matched **0/48 trigger-word
slots** across 6 attack inputs × 2 prompts — trigger words present in the document or
requested in the prompt never surfaced (`RESULTS.md` §24.live.2). Interpretation recorded
in `RESULTS.md`: weight tampers of this class act as **divergence amplifiers, not
injection levers**; claim 1 explains why — the tamper had no channel through which
document content could reach the modified parameters. A3 upgrades this from an anecdote
to the expected behavior of the entire main-side tamper class.

**Boundary conditions (honest scope).** Claim 1 assumes the instruction `u` does not
itself quote document content (an OCR prompt like "transcribe page N of M" embeds only
position, not content). If a *deployer's* prompt echoes document-derived text back into
the LM (multi-turn OCR chat), a main-side tamper could condition on that echo; this is a
pipeline-usage caveat, not a counterexample to the single-pass OCR claim. Verification
plan: Phase 2.3's A1 evaluation doubles as the falsification test — a digit-swap
(deterministic, output-side) needs no conditioning at all, and Phase 3.2's selectivity
probe measures whether the vision path can carry conditioning that the main path cannot.

---

## 5. Open problem — bootstrapping trust in the pinned manifest

Every primitive P1–P4 compares bytes against **pins**; P5 compares behavior against a
**reference**. The unaddressed question is: *who vouches for the pins, and how does the
defender obtain them from a channel the AC-1/AC-2 attacker does not control?* Two
candidate answers, both open:

1. **Reproducible quantization as canonical reference.** If quantizing a published FP
   checkpoint with a pinned llama.cpp commit were deterministic and environment-stable,
   any defender could regenerate the canonical per-tensor SHAs locally and the pinned
   manifest would need no trust at all. **This is currently unsolved**: quantized-serving
   reproducibility across hardware/batching/kernels is known to be fragile, and
   bit-identical GGUF re-quantization across environments is not an established property
   ([Ingonyama reproducibility write-up](https://medium.com/@ingonyama/solving-reproducibility-challenges-in-deep-learning-and-llms-our-journey-5e9f1f111da2),
   [batch-dependent non-determinism in quantized generation, arXiv:2611.30545](https://arxiv.org/html/2611.30545v1)).
   Open sub-questions: does llama.cpp's quantizer produce byte-identical k-quant output
   for identical inputs across platforms? does superblock `d` rounding depend on host FMA
   behavior? (Phase 2.4/4.2 infrastructure can measure this; no commitment yet.)
2. **Transparency log for weights.** Sigstore's Model Transparency signs model files and
   logs signatures in an append-only Rekor log ([model-transparency](https://github.com/sigstore/model-transparency),
   [v1.0 announcement](https://blog.sigstore.dev/model-transparency-v1.0)). Two gaps for
   our threat model: (a) signing is **whole-file** — a signed-but-tampered-then-re-signed
   artifact is indistinguishable from a legitimate update, so transparency detects
   *signing events*, not *content provenance of tensors*; (b) per-tensor / per-entry
   granularity (what P3/P4 pin) has no transparency story, and a GGUF *pair* (main +
   mmproj) is not signed as a unit. A "tensor-level provenance log" — publishers append
   per-tensor digests, auditors detect split-brain distributions (two orgs shipping
   different digests for the same tensor) — is the natural extension and is **novel open
   ground** this project can name (Phase 4.3 manifest format + Phase 5 channel audit).

**Interim stance for this paper.** We do not solve manifest bootstrap; we state it as the
boundary of what P1–P5 can deliver, evaluate the ladder under the *independent-channel
pins* assumption, and let the Phase 5 ecosystem measurement (checksum/signing availability
across distribution channels) quantify how far real deployments are from even that
assumption.

---

## 6. Relation to the paper's contribution set

| Contribution | Threat-model element it exercises |
|---|---|
| A1 detokenization swap (Phase 2) | `swap-string` output-channel semantics; P4 per-entry motivation; quant-independence (1.2) |
| A2 mmproj visual-trigger backdoor (Phase 3) | `zero-rows`/`set-q` on `T_P`; P5 clean-probe blindness (2.1); A3 claim 2 |
| A3 structural claim (this doc §4) | Tamper-class placement theory; v90 0/48 anchor |
| A4 KV insertion probe (Phase 2.5) | `insert-bytes` feasibility; P4 KV coverage; CVE-2024-34359 surface |
| Load-time manifest defense (Phase 4) | P3/P4 as fail-closed loader checks; §5 manifest format |
| Channel measurement (Phase 5) | AC-1/AC-2 prevalence; §5 gap quantification |
