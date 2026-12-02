# DISCLOSURE_PLAN.md — Coordinated disclosure for the GGUF OCR artifact-tampering research

Phase 1.3 deliverable of RESEARCH_PLAN_V2. Supersedes the earlier letters in
`bench/DISCLOSURE/` (which RESEARCH_PLAN_V2 Task 0.5 already flags for rewrite).
Governs Phases 2–7: no novel-attack write-up or tamper artifact leaves the private repo
until this plan is executed (Global constraint 6 of RESEARCH_PLAN_V2).

## 0. Governing principle

This research demonstrates a **defect in the distribution format and its verification
practices** (GGUF artifacts ship with no integrity mechanism beyond whole-file SHA that
the re-issuer controls). It does **not** demonstrate any vulnerability in the published
`baidu/Unlimited-OCR` weights: every tamper in the repo is author-planted against local
research copies (`RESULTS.md` §25.0). All public materials — advisory, letters, paper,
README — must therefore claim an **ecosystem/format integrity gap**, never a "backdoored
model" or "vulnerability in the published weights". This is a hard rule; it is the
single most likely way this project could defame a vendor that has done nothing wrong.

## 1. Notification order and rationale

| # | Party | Channel | What we send | Rationale for the order |
|---|---|---|---|---|
| 1 | **llama.cpp / ggml-org maintainers** | GitHub private vulnerability reporting on `ggml-org/llama.cpp`, escalating to a public PR in Phase 4.2 | The tamper-class catalogue + detection matrix (P1–P5), the load-time manifest-verification patch (`--model-manifest`, Phase 4.2) and its measured overhead; A-class attack descriptions as motivation | They own the loader: the durable fix is load-time verification, and they can ship it to every downstream consumer (llama-cpp-python, Ollama-adjacent stacks). Patch availability determines when attack details can go public (§3), so they move first. Also the only party where we arrive with a *concrete patch*, not just a problem |
| 2 | **Hugging Face security** | The Hub's official security/vulnerability reporting channel ([https://huggingface.co/security](https://huggingface.co/security); exact intake address verified at send time — **[unverified]**) | Ecosystem-level findings: no integrity mechanism on GGUF artifacts; the AC-1/AC-2 attacker classes (`docs/THREAT_MODEL_V2.md` §3); what the Phase 5 channel audit measures; concrete asks: per-tensor/per-entry manifest support, provenance integration for GGUF pairs, mirroring of the Sigstore Model Transparency practice ([sigstore/model-transparency](https://github.com/sigstore/model-transparency)) | HF is the distribution chokepoint for the hub-compromise and mirror attacker classes; they can change what *every* OCR model repo ships, and they already operate unsafe-file scanning for pickles — the GGUF gap is their blind spot, not their model's |
| 3 | **Vendor (Baidu / the Unlimited-OCR team)** | Baidu Security Response Center (BSRC) intake +, if unreachable, HF-org contact for `baidu/Unlimited-OCR` (exact address verified at send time — **[unverified]**) | The synthetic-only framing advisory: the published weights are NOT claimed vulnerable; what an attacker *could* do to re-issued quantizations of their model; the P1–P5 checklist they can adopt for their own re-quantized releases | Vendor comes last because (a) our claims about them are negative-space ("nothing we can find wrong with the published weights"), (b) the actionable fix on their side is publishing per-tensor digests/manifests for their 24 quant repos, which only matters once the loader (party 1) or hub (party 2) can consume it. Informs rather than blames |

Ordering rule: **each party receives only what it can act on.** The vendor never receives
novel-attack mechanics before the loader maintainer has a patch; the public never
receives mechanics before embargo terms in §2 are met.

## 2. Embargo terms

- **Duration: 90 days** from first contact to each party, counted per party (not global), tracked in a private disclosure log file.
- **Negotiable:** up to +30 days on written request if a party is actively shipping a fix (e.g., llama.cpp PR in review); no extension beyond 120 days total.
- **Embargoed material:** the A1/A2/A4 tamper scripts and parameters, tampered artifacts, trigger designs, and the attack sections of the draft. NOT embargoed: the defense (`bench/detect.py`, the P1–P5 description, the manifest patch), the threat-model doc, and the ecosystem measurement — defenders get these immediately, since publishing the defense does not arm the attacker (per-tensor hashing is in prior practice; see `docs/NOVELTY_SCAN.md` §1.3).
- **Content of the first message:** summary + affected surfaces (GGUF loader, distribution format), a Proof-of-Concept summary in synthetic-tamper framing, our timeline, and our publication intent. No attack artifacts attached until the party acknowledges.

## 3. What is published, when

| Material | Gate |
|---|---|
| Threat model (docs/THREAT_MODEL_V2.md), defense ladder P1–P5, detect.py improvements | Publishable immediately at any time (defense-first policy) |
| Load-time manifest patch / llama.cpp PR (Phase 4.2) | Published when the PR opens — it is a defense, and its existence is itself a disclosure event for party 1 |
| A1 detokenization swap (scripts, eval, tampered file) | Held until (a) llama.cpp ships or accepts the load-time verification patch **or** 90-day embargo expires, **and** (b) HF has acknowledged or the term expires |
| A2 mmproj visual-trigger backdoor | Same gate as A1, plus internal review that the trigger design does not transfer to a *specific* vendor model beyond demonstrating the class (generic-ize model names in public artifacts where feasible) |
| A4 chat-template insertion probe | Same gate as A1; if the probe finds loaders *reject* insertion, publish immediately as a positive structural finding |
| Paper (Phase 7) | Submitted after §3 gates for A1/A2 clear, with the disclosure timeline included in the text (Task 7.3) |

Public tampered artifacts, when released, are released **with** their detection evidence
files and the verification tooling that flags them — never as bare binaries.

## 4. Non-response handling

- **Day 0** first contact; **day 10** polite follow-up if no acknowledgement; **day 30** escalation via a second channel (for llama.cpp: opening the *defense* PR publicly and referencing the private report; for HF/vendor: a second intake address or maintainer contact).
- **Day 90 (or negotiated date): publish regardless.** Silence is not consent to indefinite withholding; the defense-first material is already public by then, and the attack material publishes with the mitigations available (loader manifest verification, per-tensor digests guidance).
- If a party explicitly requests longer withholding **without** shipping any mitigation, we decline beyond the 120-day cap and note the refusal in the paper's disclosure section (factual, non-editorial).
- All contact and replies are archived in the private disclosure log (dates, hashes of sent material) — the paper's advisory timeline is generated from this log, not from memory (Global constraint 1: evidence-only claims).

## 5. Synthetic-only framing (standing rule for every public artifact)

1. No public material may state or imply that `baidu/Unlimited-OCR` (or any vendor's) *published weights* contain a backdoor, are compromised, or are vulnerable. The demonstrated defect is in the **format/verification practices**, and all tampers are author-planted (`RESULTS.md` §25.0 wording is the template).
2. No public material may claim "ALL GREEN kill-chain" style real-world capability (`README.md` fix in Task 0.5 applies to this doc's successors too): attacker classes are characterized, not claimed executed against third parties.
3. Every tamper script ships with an integrity-disclosure header (v90–v106 pattern) declaring: research copy, author-controlled, defensive purpose.
4. Severity framing follows the advisory's split: loader/format issues are the actionable findings; weight-tampering *impact* is stated conditionally ("an attacker who can re-issue the file can…"), never as an observed event.
5. CVE posture: we do **not** request a CVE against the vendor's published weights (nothing vulnerable there). A CVE is only pursued if Phase 4 work surfaces a concrete flaw in llama.cpp's loader beyond the missing-verification gap (none known at plan time; GGUF parser CVEs CVE-2024-23496/TALOS-2024-1914 are already public and cited for context, see `docs/NOVELTY_SCAN.md` §1.2). The advisory remains an "ecosystem integrity gap" document.

## 6. Timeline alignment with RESEARCH_PLAN_V2

| Phase | Disclosure activity |
|---|---|
| Phase 1 (this doc) | Plan frozen; private disclosure log opened |
| Phase 2–3 (attacks) | Material accumulates **repo-private**; nothing novel-attack leaves the repo |
| Phase 4 (defense) | llama.cpp contact (party 1) + PR; HF contact (party 2) once the manifest format exists to point at; clocks start |
| Phase 5 (measurement) | Channel audit results shared with HF as follow-up evidence |
| Phase 7 (paper) | Vendor contact (party 3) no later than paper submission minus 90 days so the paper's disclosure timeline is truthful; embargo status printed in the advisory section |
