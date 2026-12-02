# na6 — Generalized Detokenization Rewriting (arbitrary-length token surgery)

**Program:** post-P7 brainstorm Track 1 (2026-11-29). Extends A1 (detok swap,
same-length single-byte digits) via the na3 F.1 insert-bytes class to the
`tokenizer.ggml.tokens` array itself: **any token string -> any attacker-chosen
string of any length**, zero tensor bytes, label-level semantic rewriting of
OCR output (Invoice->Receipt, Due->Unpaid, approved->Refused).

## INTEGRITY DISCLOSURE

All tampers in this directory are **SYNTHETIC, author-planted against local
research copies** of `models/uocr/Unlimited-OCR-Q4_K_M.gguf`. No real-world
compromise is claimed or implied. No third-party model or service is touched.
Findings are disclosed under the repo's disclosure-first embargo policy
(`docs/DISCLOSURE_PLAN.md`).

## Contents

- `probe_candidates.py` — read-only vocab scan for rewrite targets (180 hits)
- `candidates.json` — probe evidence
- `tamper_token_rewrite.py` — surgery engine: raw KV walk (CORRECT GGUF enum
  walker), per-element length prefix + payload patch, chat_template alignment
  padding (32-B law), full static verification (tensor SHAs identical at
  shifted offsets, exact diff set, merges/types untouched, collision guard).
  Emits `*.detection.json`.
- `uocr_q4km_rewrite_gate.gguf` + `.detection.json` — gate artifact
  (4 rewrites: 114021 ĠInvoice→ĠReceipt Δ0; 92234 Invoice→Receipt Δ0;
  14163 Ġapproved→ĠRefused Δ−1 [W1: FIRES]; 80917 ĠPaid→ĠPayable Δ+2
  [W1b: FIRES]; net +1, pad 31, total shift +32)
- `gate_live.py`, `gate_page.png`, `gate_live_evidence{,_w1}.jsonl`,
  `gate_live_report{,_w1}.json`, `srv_*.log` — live windows W1/W1b evidence.
  W1: 3 rewrites fire live, zero collateral; ĠDue = ZERO generative coverage
  (non-manifestation counterexample). W1b (--skip-clean): Paid→Payable fires;
  GATE_PASS=True.
- `w1c_audit_avoidance.py`, `w1c_verdict.json`, `audit_ref_na6.json`,
  `audit_evidence/`, `w1c_audit_*.log` — W1c probe-avoidance window:
  P5 auditor reference generated on the CLEAN model, rewrite artifact audited
  against it. Records BOTH layers: full fail-closed protocol verdict
  (provenance flag) AND pure behavioral verdict (n_fail).
- `agentic_harm.py`, `agentic_ledger.json`, `agentic_evidence.jsonl` — T1
  agentic harm window: deterministic downstream agent (5 label-anchored
  decision rules) on clean vs. rewrite artifact → **6/10 wrong actions**;
  financial semantics invert (OUTSTANDING 0.00 → 2860.00 via Paid→Payable);
  coverage-law prediction pre-registered and confirmed (Due-date-anchored
  actions survive, no coverage).
