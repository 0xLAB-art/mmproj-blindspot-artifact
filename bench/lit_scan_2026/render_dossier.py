#!/usr/bin/env python3
"""Render the literature-support dossier from the recommendation ledger."""
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
OUT = HERE.parents[1] / "paper_tifs" / "lit_support_2024_2026.md"

recs = json.loads((HERE / "recommendations.json").read_text())
extra_path = HERE / "recommendations_mlnlp.json"
if extra_path.exists():
    recs += json.loads(extra_path.read_text())

seen = set()
deduped = []
for r in recs:
    if r["key"] in seen:
        continue
    seen.add(r["key"])
    deduped.append(r)
recs = deduped


def ev(r):
    if r.get("doi", "").startswith("arXiv:"):
        return r["doi"]
    if r.get("doi"):
        return r["doi"]
    return r.get("url", "")


def row(r, n):
    v = r["venue"]
    yr = r["year"]
    title = r["title"]
    first = r.get("first", "")
    auth = (f" — {first}" + ("" if " and " in first else " et al.")) if first and not first.startswith("(") else ""
    claim = r.get("claim", "")
    why = r.get("why", "")
    sec = r.get("section", "")
    import re as _re
    vy = "" if _re.search(r"20[0-9][0-9]", v) else f" {yr}"
    return f"| {n} | **{title}**{auth} | {v}{vy} | {why} | {sec} | `{ev(r)}` |"


def table(items):
    lines = ["| # | Paper | Venue/year | What it establishes / why it supports us | Cite at | Evidence |",
             "|---|---|---|---|---|---|"]
    for i, r in enumerate(items, 1):
        lines.append(row(r, i))
    return "\n".join(lines)


def by(tier, years=None, venues_exclude=None, venues_include=None):
    out = []
    for r in recs:
        if r["tier"] != tier:
            continue
        if years and r["year"] not in years:
            continue
        if venues_exclude and any(x in r["venue"] for x in venues_exclude):
            continue
        if venues_include and not any(x in r["venue"] for x in venues_include):
            continue
        out.append(r)
    return out


m1 = [r for r in recs if r["tier"] == "M1"]
s2 = [r for r in recs if r["tier"] == "S2"]
o3 = [r for r in recs if r["tier"] == "O3"]
n2026 = sum(1 for r in recs if r["year"] == 2026)
n_all = len(recs)

BIB = r"""\bibitem{glitchtokens} K. Tang et al., ``One bad token spoils the barrel: Assessment, detection, and remediation of glitch tokens in LLMs,'' in \emph{Proc. USENIX Security Symp.}, 2026
\bibitem{metabreak} W. Zhu et al., ``MetaBreak: Jailbreaking online LLM services via special token manipulation,'' in \emph{Proc. IEEE Symp. Security and Privacy (S\&P)}, 2026
\bibitem{agentq} X. Liu and Q. Yan, ``AGENTQ: Quantization-conditioned backdoor attacks on LLM agents,'' in \emph{Proc. Conf. Empirical Methods in Natural Language Processing (EMNLP)}, 2026
\bibitem{quantformat} J. Park et al., ``Quantization breaks the format: How weight compression undermines chat format safety in on-device LLMs,'' in \emph{Proc. EMNLP (Industry Track)}, 2026
\bibitem{splitview} S. Liu and J. Ming, ``What users see is not what models read: Split-view PDFs in document-to-LLM supply chains,'' in \emph{Proc. IEEE Symp. Security and Privacy (S\&P)}, 2027 (arXiv:2606.15020, 2026)
\bibitem{samebytes} Y. Zhan et al., ``Same bytes, different authority: Reserved-token representations in chat-template prompt injection,'' arXiv:2609.35932, 2026
\bibitem{badtv} C.-Y. Hsu et al., ``BadTV: Unveiling backdoor threats in third-party task vectors,'' in \emph{Proc. ACM SIGSAC Conf. Computer and Communications Security (CCS)}, 2026
\bibitem{beyondpickle} H. Liu et al., ``Beyond pickle-free: Loading-boundary failures in safetensors,'' in \emph{Proc. ACM SIGSAC Conf. Computer and Communications Security (CCS)}, 2026
\bibitem{yourspace} Y. Gu et al., ``Your space is my zone: Demystifying the security risks of AI-powered applications on pre-trained model hubs,'' in \emph{Proc. ACM SIGSAC Conf. Computer and Communications Security (CCS)}, 2026
\bibitem{hideandseek} T. Liu et al., ``The art of hide and seek: Making pickle-based model supply chain poisoning stealthy again,'' in \emph{Proc. USENIX Security Symp.}, 2026
\bibitem{lineage} Z. Shang et al., ``Attesting model lineage by consisted knowledge evolution with fine-tuning trajectory,'' in \emph{Proc. USENIX Security Symp.}, 2026
\bibitem{llmmap} D. Pasquini, E. M. Kornaropoulos, and G. Ateniese, ``LLMmap: Fingerprinting for large language models,'' in \emph{Proc. USENIX Security Symp.}, 2025
\bibitem{projattack} Y. Cao et al., ``Enhancing targeted adversarial attacks on large vision-language models via intermediate projector,'' \emph{IEEE Trans. Inf. Forensics Security}, vol. 21, pp. 5946--5959, 2026
\bibitem{quest} L. Lu et al., ``QuEST: Quantization-conditioned efficient stealthy trojan,'' \emph{IEEE Trans. Inf. Forensics Security}, vol. 21, pp. 2962--2977, 2026
\bibitem{fitprint} S. Shao et al., ``FIT-Print: Toward false-claim-resistant model ownership verification via targeted fingerprint,'' \emph{IEEE Trans. Inf. Forensics Security}, vol. 21, pp. 5612--5626, 2026"""

PATCH = r"""## 8b. Minimal citation patch — 12 anchors, no new prose

These are the exact existing sentences to extend (append the cite keys after the current ones). Applying all 12 adds ~24 references and no sentences; budget ≈0.5 page.

| # | Existing sentence anchor (manuscript) | Append |
|---|---|---|
| 1 | §II-A: "unlike safetensors, whose data-only-header design was validated by a commissioned audit~\cite{safetensors}" | `\cite{beyondpickle,pickleball}` |
| 2 | §II-C: "successive work extends this to GGUF k-quants~\cite{mindthegap}, rounding-guided injection~\cite{rgb25}, and LLM pipelines~\cite{llmqua,widening}" | `\cite{quest,agentq}` |
| 3 | §II-D: "The GGUF-embedded chat template is the one cell occupied before this work" | `\cite{quantformat,samebytes}` |
| 4 | §II-D: "Backdoored LoRA adapters and adapter composition are an established-to-emerging risk~\cite{crowdstrike,colora,floatdoor,mergehijack}" | `\cite{badtv,loradetox,purityperil,philosopherstone}` |
| 5 | §II-E: "Hub-side measurement~\cite{modelscodes} documents the threat scale" | `\cite{yourspace,vulnerablemodels,leaderboards}` |
| 6 | §III-D positioning: "following CVE-2024-34359~\cite{cve34359}" | `\cite{dialogueinj,backdooredinstr}` |
| 7 | §III-F: "The projector is distributed as its own GGUF, verified by no main-file check" | `\cite{projattack}` |
| 8 | §V-B: "an outlier where indirect injection through document content succeeds routinely~\cite{bipia,vpibench} despite input-isolation defenses~\cite{struc,secalign}" | `\cite{formalpi,promptlocate,xpiadetectors,resumescreen}` |
| 9 | §V-C: "follows the agent-security line~\cite{injecagent,agentdojo,wasp}" | `\cite{obliinjection,toolselection,attriguard,covertipi}` |
| 10 | §V-E: "Adapter-composition threats are emerging~\cite{colora,floatdoor,mergehijack}" | `\cite{badtv,purityperil,unifle}` |
| 11 | §VII-B: "A nearest-centroid probe over eight aspect cells plus two anchor pages" | `\cite{llmmap,lineage,llmprint,lvsf,fitprint}` |
| 12 | §VII-C: "reproducible builds~\cite{lambz} carried into model artifacts" | `\cite{compilerbackdoor,certgaps,sigstoreusability}` |

**If the 13-page limit must hold:** apply anchors 1–4, 7, 8, 10, 11 (≈16 refs, ≈0.35 page) and pair with a ~10-line trim; anchors 5, 6, 9, 12 are lower marginal value.

### 8c. ML-venue extension — 3 anchors (add only if the related-work paragraph grows)

| # | Existing sentence anchor | Append |
|---|---|---|
| 13 | §III-A: "Multiplying d scales the dequantized magnitude of all 256 values in the superblock" | `\cite{scalefactor,onebitflip}` |
| 14 | §VII-C: "Pins are build-specific, so re-derivation must pin the toolchain too." | `\cite{silenthyper}` |
| 15 | §VI residual limitations: "P1's whole-file primitive is defeated by distributor-side re-issuance" | `\cite{statundetect}` |

---

"""

doc = f"""# Literature Support Dossier — 2024–2026 Top-Venue Scan

**Manuscript:** `paper_tifs/manuscript.tex` — "Silent Digits" (IEEE TIFS target)
**Scan date:** 2026-12-01
**Scope:** arXiv + IEEE S&P, USENIX Security, ACM CCS, NDSS, IEEE TIFS/TDSC, ICML, NeurIPS, ICLR, ACL, EMNLP, CVPR/ICCV/ECCV, AAAI, KDD, WWW, ACM MM, COLM — papers accepted/published 2024–2026, with emphasis on **2026**.
**Method:** 24-cluster arXiv API sweep (1,510 unique 2024+ records); arXiv venue-comment sweep (3,141 venue-tagged records); Crossref ISSN pulls for TIFS (2,427 records) and TDSC (2,042); Crossref proceedings topic battery restricted to S&P/CCS/NDSS/EuroS&P/AsiaCCS; direct USENIX 2024–2026 program pages; title-level verification of every recommended item.
**Evidence discipline:** each entry carries a DOI, an official program/proceedings record, or an explicit acceptance statement; `preprint` means no acceptance record was found. Nothing is claimed accepted without a fetched record. Raw sweep data and the machine-readable ledger are in `bench/lit_scan_2026/` (`recommendations.json`, `crossref_*.jsonl`, `arxiv_candidates.jsonl`, `venue_candidates.jsonl`).
**Result:** {len(recs)} verified recommendations ({n2026} from 2026; {len(m1)} M1 must-add), plus a 12-anchor citation patch that requires no new prose.

---

## 0. Executive verdict

1. **Our scan found no 2024–2026 academic work occupying the manuscript's four core cells.** Specifically: (a) the GGUF-native tokenizer string table as a software vector, (b) in-place KV insertion with 32-byte alignment, (c) mmproj pair-skew as a measured trust-domain failure, and (d) bypass of a concrete fail-closed artifact verifier via a hand-crafted adapter. The ML proceedings-index scan (30,308 CVPR/ICCV/ICML/NeurIPS 2024–2026 titles) independently found **no** paper on GGUF KV/metadata manipulation, imatrix/calibration poisoning, or cross-file pair skew. The "certified open only for what was scanned" wording remains defensible.
2. **Eight 2026 works are concurrent and must be cited (reposition, not retreat).** *Same Bytes, Different Authority* (reserved control tokens vs subwords in template injection), *Split-View PDFs* (document-to-LLM extraction gaps; S&P 2027), *Conjunctive Poisoning* (template + metadata changes behavior without weight edits), *TrojanMaxxing* (LLM-agent weight-space programming backdoors VLMs), *Architectural Backdoors in VLM Supply Chains*, *MetaBreak* (special-token manipulation, S&P 2026), **AGENTQ (EMNLP 2026)** — the single closest work: an audit-clean full-precision checkpoint that misbehaves only after quantization — and **Quantization Breaks the Format (EMNLP 2026 Industry)**, which measures GGUF+llama.cpp chat-format safety across Q2_K–Q8_0. A second ML-layer concurrency set must also be cited: **Poison-then-Hide (NeurIPS 2026)**, **VEAttack / JailbreakLoRA (ICLR 2026)**, **TokenSwap / role-confusion (ICML 2026)**, **SIF / semantically-conditioned watermarking (CVPR/ICLR 2026)**, and **The Silent Hyperparameter (NeurIPS 2026)**. None performs post-quantization byte-level GGUF artifact surgery, tokenizer-string-table tampering, in-place KV insertion, mmproj pair-skew, or defeats a fail-closed verifier; all support the thesis that behavior can be changed without retraining.
3. **2026 top-venue coverage is dense and directly usable.** S&P 2026: MetaBreak, PromptLocate, AttnTrace, compiler-backdoor, Hollow-LLM, leaderboard poisoning. USENIX Security 2026: stealthy pickle supply-chain poisoning, glitch-token assessment, HijackKV, model-lineage attestation, AttriGuard, certification-assumption gaps, Sigstore adoption. CCS 2026: BadTV, safetensors loading-boundary failures, model-hub risks, fake model claims, ArchProof. NDSS 2026: open-weight LoRA backdoor, ObliInjection, tool-selection injection, semantic cache poisoning. TIFS 2026: projector-targeted attacks, QuEST, FIT-Print, PromptFuzz, Dialogue Injection, backdoored-instruction defense, bit-flip defense. TDSC 2026: UniFLE, DP-Trojan, CoT trojan, document authentication, MADL, MEASER. EMNLP 2026: AGENTQ, Quantization Breaks the Format, document-parser auditing, covert injection. CVPR 2026: attention purification, ARGUS, SIF. ICML 2026: statistically undetectable backdoors, TokenSwap, role confusion, silent hyperparameter. NeurIPS 2026: Poison-then-Hide, model-aware tokenizer transfer. ICLR 2026: VEAttack, JailbreakLoRA, semantically conditioned fingerprints.
4. **The biggest gaps in the current 66-reference list** are: USENIX Security 2024's formalization/benchmark of prompt injection; PickleBall (CCS 2025); BadMerging (CCS 2024); Unmask Tampering (CCS 2025); LLMmap (USENIX 2025); and **TIFS/TDSC venue-fit work** — the manuscript currently cites two TIFS papers (BadMoE, TIFS 2026; embodied-agent backdoors, TIFS 2025) and zero TDSC papers, which TIFS reviewers notice.
5. **Status (2026-12-01):** the M1 core is **applied** to `manuscript.tex` — 12 references added, 3 deferred for the 13-page limit (see §13). Result: 78 refs, 13 pages, 0 errors, 0 overfull, 0 undefined. The S2/S2-venue-fit sets below remain unapplied; the 12-anchor patch would cost ≈0.5 page and force a references-only p14.

**Tier definitions.** **M1** = add before submission. **S2** = strongly recommended, choose within page budget. **O3** = optional breadth. All insertions below are citation-only (attach to an existing sentence) unless stated; no new prose is required.

---

## 1. 2026 must-add — M1 ({len(m1)} items)

{table(m1)}

---

## 2. 2026 strongly recommended — S2, security/ML venues ({len([r for r in s2 if r['year']==2026 and 'TIFS' not in r['venue'] and 'TDSC' not in r['venue'] and 'preprint' not in r['venue'] and not any(x in r['venue'] for x in ('ACL','EMNLP','NAACL','COLING','TACL','EACL'))])} items)

{table([r for r in s2 if r['year']==2026 and 'TIFS' not in r['venue'] and 'TDSC' not in r['venue'] and 'preprint' not in r['venue'] and not any(x in r['venue'] for x in ('ACL','EMNLP','NAACL','COLING','TACL','EACL'))])}

---

## 3. 2026 strongly recommended — S2, ACL/EMNLP/NAACL venues ({len([r for r in s2 if r['year']==2026 and any(x in r['venue'] for x in ('ACL','EMNLP','NAACL','COLING','TACL','EACL'))])} items)

{table([r for r in s2 if r['year']==2026 and any(x in r['venue'] for x in ('ACL','EMNLP','NAACL','COLING','TACL','EACL'))])}

---

## 4. 2026 strongly recommended — S2, TIFS/TDSC venue-fit ({len([r for r in s2 if r['year']==2026 and ('TIFS' in r['venue'] or 'TDSC' in r['venue'])])} items)

{table([r for r in s2 if r['year']==2026 and ('TIFS' in r['venue'] or 'TDSC' in r['venue'])])}

---

## 5. 2026 concurrent preprints that must be positioned — S2 ({len([r for r in s2 if r['year']==2026 and 'preprint' in r['venue']])} items)

{table([r for r in s2 if r['year']==2026 and 'preprint' in r['venue']])}

---

## 6. 2024–2025 top-venue gap fillers — S2 ({len([r for r in s2 if r['year'] in (2024,2025)])} items)

{table([r for r in s2 if r['year'] in (2024,2025)])}

---

## 7. Optional breadth — O3 ({len(o3)} items)

{table(o3)}

---

## 8. Where-to-cite map (one line per manuscript location)

| Manuscript location | Add citations | Why this location |
|---|---|---|
| §I, first paragraph / contributions | `hideandseek`, `vulnerablemodels` | Stealthy model-file poisoning and ecosystem-scale propagation are the motivating threat. |
| §II-A (GGUF stack) | `beyondpickle`, `pickleball` | Loading-boundary integrity: even data-only formats fail at the boundary; GGUF has no equivalent at all. |
| §II-B (training-time row) | `dptrojan`, `cottrojan`, `embedx`, `modelsp`, `poisonthenhide`, `tokenswap` | 2024–2026 VLM/LLM backdoor mechanisms that presuppose training — the row we contrast against. |
| §II-C (quantization-time row) | `quest`, `qmllm`, `quantaware`, `agentq`, `nearestnotdearest`, `qatsafety`, `vlmquantreliability` | Strongest 2026 quantization-security neighbors; AGENTQ is the closest concurrent framing (audit-clean → malicious after quantization); Nearest is Not Dearest is the defense prior. |
| §II-D (artifact-time software) | `metabreak`, `badtv`, `loradetox`, `samebytes`, `conjunctive`, `nullspace`, `scalefactor` | Token/control-state, third-party adapters, post-hoc weight editing, scale-factor surgery, and template/metadata channels — the closest concurrent surfaces. |
| §II-E (supply-chain integrity) | `yourspace`, `aiecosystem`, `implbugs`, `archbackdoor` | Model-hub risk, compromised components, implementation-level supply-chain backdoors. |
| §III-D (template channel) | `samebytes`, `quantformat`, `dialogueinj`, `backdooredinstr`, `grammarctrl`, `virtualctx`, `ship`, `parasite`, `roleconfusion` | Template/context/instruction control is the mechanism class; Same Bytes and Quantization Breaks the Format are the closest 2026 measurements; role confusion explains the authority. |
| §III-C (KV surface) | `hijackkv`, `shadowcache` | Runtime KV-state poisoning/privacy; contrasts with our in-file KV metadata insertion. |
| §III-E (generative-coverage / deletion) | `metabreak`, `glitchtokens`, `advtok`, `bigrams`, `detokweights`, `tokentransfer`, `tokenswap` | Control-token, glitch-token, re-tokenization, tokenizer-swap, byte-level-tokenizer and detokenization-mechanism precedents. |
| §III-H (poisoned calibration) | `calibdata`, `quantdeceptive` | Calibration-set choice materially changes compressed-model behavior — the enabling result for our poisoned-imatrix gate. |
| §III-F (projector trust domain) | `projattack`, `trojanmaxxing`, `veattack`, `sslencoder`, `poisonthenhide` | TIFS 2026 proves the projector is attackable; VEAttack/SSL-encoder/Poison-then-Hide prove vision-side compromise propagates; our delta is the projector file/pairing. |
| §V-A (behavioral campaign) | `cachepoison` | Serving-stack state corruption parallels our cross-request contamination finding. |
| §V-B (injection measurement) | `formalpi`, `promptlocate`, `attntrace`, `inpageinj`, `datasentinel`, `promptfuzz`, `textshield`, `waspwm`, `watermarkvlm`, `counterfeit`, `unmask`, `splitview`, `trapdoc`, `docparsers`, `goodocr`, `cogpercept`, `fontinject`, `xpiadetectors`, `retrievalbarrier`, `figstep`, `argus`, `localizeneutralize`, `webartifact`, `ocrhindersrag`, `ocrhalluc`, `ocruncertainty`, `adcdnet` | The injection/document-adversarial landscape our 0/960 closed-channel result is an outlier against. |
| §V-C (agentic impact) | `obliinjection`, `toolselection`, `mempoison`, `attriguard`, `covertipi`, `receiptbench`, `resumescreen`, `ocrhindersrag` | Wrong-action measurement is the agent-security norm; injection can redirect tool selection and leave no user-visible trace. |
| §V-E (adapter dose-response) | `badtv`, `loradetox`, `unifle`, `badmerging`, `archbackdoor`, `purityperil`, `philosopherstone`, `peftguard`, `jailbreaklora` | Third-party adapter/vector/merge backdoors — none bypasses a fail-closed verifier, which is our gap. |
| §VI (defense) | `hollowllm`, `symsan`, `archproof`, `certgaps`, `attackermovessecond`, `measer`, `statundetect`, `nearestnotdearest`, `edgethemis` | Verification can be satisfied by degenerate weights; certificates/assumptions have limits; adaptive attackers must be assumed; undetectability is a fundamental bound. |
| §VII-A (census) | `yourspace`, `vulnerablemodels`, `aiecosystem`, `fakemodels`, `leaderboards`, `brokenarrival`, `appstores` | Independent ecosystem-scale evidence that hub artifacts are risky, distribution channels are gameable, and identity claims are unreliable. |
| §VII-B (remote identification) | `llmmap`, `lineage`, `fitprint`, `fpmm`, `provfingerprint`, `fakemodels`, `grove`, `expwm`, `llmprint`, `lvsf`, `esf`, `sif`, `llmwm`, `provtest`, `flips` | Fingerprinting/lineage/ownership is a recognized TIFS-class problem; our oracle is an instance. |
| §VII-C (re-derivable pins) | `compilerbackdoor`, `vulnerablemodels`, `certgaps`, `sigstoreusability`, `silenthyper` | Toolchain/backend inconsistency is exploitable → pins must cover toolchain and backend; certification assumptions and signing adoption limit what signatures can deliver. |

---

{PATCH}

## 9. Ready-to-paste IEEEtran bibitems (M1)

```latex
{BIB}
```

---

## 10. Novelty-threat / concurrency notes (must read before claiming "first")

1. **`agentq` — AGENTQ (EMNLP 2026 main).** The closest work in the entire scan: a full-precision checkpoint that passes audits and misbehaves only after quantization, with harm delivered as a structured agent tool call. This is the Silent Digits thesis in a *training-time* form. Our differentiators must be stated explicitly: post-quantization byte-level surgery on **shipped** GGUF bytes, no training or conversion control, tokenizer-string-table/detokenization channel, in-place KV insertion, mmproj pair-skew, and a fail-closed verifier whose bypass is demonstrated. Cite in §I positioning and §II-C.
2. **`quantformat` — Quantization Breaks the Format (EMNLP 2026 Industry).** Studies GGUF + llama.cpp + Ollama chat-format safety across Q2_K–Q8_0, finding Q2_K raises chat-format ASR by 26.9 pp. It occupies the "GGUF quantization × template safety" intersection. Keep the measurement-first/artifact-side delta: we do not study inference-time format attacks; we poison the template *inside the artifact* and measure semantic OCR divergence, the 32-byte insertion law, the detector gap, and `--no-jinja`.
3. **`samebytes` (arXiv 2609.35932, Sep 2026).** Forged chat-template markers as reserved control tokens vs subwords, same decoded text, 39–66-point injection-success gap. Closest concurrent work to the template channel at token-representation level, not artifact bytes. Our claim stays: in-file GGUF KV insertion, 32-byte alignment, semantic OCR output poisoning, detector-gap fix, measured `--no-jinja` mitigation.
4. **`splitview` (arXiv 2606.15020; accepted S&P 2027).** 25 PDF render/extract gaps across 16 stacks and 7 commercial services. Concurrent document-supply-chain work; it does not touch model artifacts or GGUF. Cite in §II-E/§V-B and state the complement: they attack the extraction layer, we attack the served artifact.
5. **`conjunctive` (arXiv 2608.15913, Aug 2026).** Prompt wrapper + JSON/YAML metadata deterministically alters post-generation behavior without weight changes. Very close in spirit to the template channel. Our differentiators: in-file GGUF KV, byte-level insertion law, OCR target, measured detector gap. Cite as concurrent in §III-D.
6. **`trojanmaxxing` (arXiv 2611.27425, Nov 2026).** LLM agents inspect and edit weights to backdoor VLMs, with an imperceptible visual trigger. Training-free weight-space reprogramming, but not shipped-quant byte surgery; it does not target GGUF, tokenizer tables, or a fail-closed verifier. It does weaken any blanket "static edits cannot buy input-conditioned behavior" reading — keep that claim scoped to *static linear projector tampers* (as the manuscript already does).
7. **`archbackdoor` (arXiv 2607.25479, Jul 2026).** Malicious provider embeds dormant steering logic in architecture/exported graphs. Adjacent artifact-time supply-chain threat; cite in §II-E/§V-E and note it modifies architecture/graph artifacts, not GGUF tensor/metadata bytes.
8. **`metabreak` (S&P 2026).** Special-token manipulation jailbreaks served LLMs. Cite in §III-E as the nearest control-token precedent; our token-type flip is a 4-byte in-file tokenizer-table edit with a silent deletion effect.
9. **`badtv` / `loradetox` (CCS 2026 / NDSS 2026).** Third-party task vectors and open-weight LoRA adapters carry backdoors. They reinforce §V-E but do not demonstrate a bypass of a concrete fail-closed artifact verifier — keep that claim.
10. **`llmprint` / `lvsf` / `esf` (ACL 2026 / Findings EMNLP 2026 / Findings ACL 2025).** Black-box LLM/VLM fingerprinting and tamper detection — LLMPrint even claims robustness to quantization. These pre-empt a generic "remote model fingerprinting" novelty claim. Our §VII-B contribution must be framed as **artifact-level identification** (which GGUF variant/pairing is actually served, from OCR behavior), not generic model fingerprinting; cite LLMPrint/LVSF as the baselines to beat.
11. **`collapse` — Structural Collapse (Findings EMNLP 2026).** Group-wise PTQ collapses weight-level protection scorers to one block ranking and decouples restored refusal from real robustness. This pre-empts any argument that weight-level "protection" checks certify safety. Our manifest operates on artifact bytes (per-tensor/per-KV digests), not on safety-critical block selection — state that distinction.
12. **`trapdoc` / `miragebd` / `ship` / `parasite`.** TrapDoc owns imperceptible token-level document manipulation; MirageBackdoor owns clean-reasoning/wrong-answer stealth; SHIP/PARASITE own system-prompt/template supply-chain poisoning. Each partially pre-empts one component. Cite all four and keep the artifact-side, GGUF-byte, OCR-output deltas.
13. **`glitchtokens` (USENIX Security 2026).** Single vocabulary entries can deterministically corrupt LLM behavior, with assessment/detection/remediation. This is the closest peer-reviewed precedent for treating the tokenizer table as a security-critical object. Our deltas remain: in-file GGUF table edit, attacker-chosen redirect, output-only channel, and per-entry digest defense (P4). Cite in §III-E and §VI.
14. **`hijackkv` (USENIX Security 2026).** Poisons runtime position-independent KV-cache reuse to hijack later generations. It is a runtime-cache attack, not in-file GGUF KV insertion; cite in §III-C/§V-A and keep the artifact-byte vs runtime-state distinction.
15. **`leaderboards` (S&P 2026) / `brokenarrival` (arXiv 2026).** Leaderboards as a poisoned-model distribution channel and non-functional quantized artifacts in public registries (305 GGUF tags, 15 model lines). Independent ecosystem evidence; cite in §VII-A as complements to our census.
16. **`certgaps` / `sigstoreusability` (USENIX Security 2026).** Cryptographic model certification rests on deployment assumptions that break, and identity-based signing adoption is limited by usability/trust. Together they support our claim that signing alone does not close the artifact-integrity gap; cite in §VI/§VII-C.
17. **`archproof` (CCS 2026).** Sound output-contribution certificates for dormant-gate backdoors in ONNX. Closest artifact-level attestation for another format; cite in §VI and note GGUF has no equivalent.
18. **`attackermovessecond` (USENIX Security 2026).** Adaptive attacks bypass static jailbreak/injection defenses. Cite in §VI as the evaluation-discipline standard our red-team result follows.
19. **`mindthegap` (ICML 2025, already cited) + `widening` (ICML 2026 workshop).** Mind the Gap explicitly claims "the first attack on GGUF" (quantization-error exploitation in ollama/llama.cpp); Widening is its outlier-injection follow-up. The manuscript already cites both and positions its claims at the multimodal/OCR artifact chain, not generic weight attacks. Keep that framing; do not claim a "first GGUF weight attack".
20. **`hidetemplates` (ICLR 2026 workshop, already cited).** Hidden-instruction backdoors in chat templates require neither training nor deployment access. With ChatBug (AAAI 2025) and ChatInject (ICLR 2026) already cited, template-level injection is well covered; the manuscript's novelty must remain the detokenization/string-table layer and the template×quantization interaction.
21. **`poisonthenhide` (NeurIPS 2026) / `sslencoder` (CVPR 2025) / `veattack` (ICLR 2026).** Vision-encoder-only compromise propagates to the whole LVLM, including dormant backdoors activated by benign downstream finetuning. The mmproj claim must stay at the *projector file and its pairing/skew with the base quant*, not "vision-side tampering" generally.
22. **`tokentransfer` (NeurIPS 2024) / `tokenswap` (ICML 2026).** Tokenizer replacement is an established, quality-preserving operation, and token-level backdoors already exist. Novelty cannot be "a tokenizer can be swapped" or "token-level attacks exist"; it must be adversarial output-only string-table substitution and its undetectability.
23. **`nearestnotdearest` (CVPR 2024).** First defense against quantization-conditioned backdoors. "First defense for quantized artifacts" is unavailable; the fail-closed manifest is integrity attestation, not a backdoor detector, and should be argued as a different kind.
24. **ML fingerprinting is crowded: `sif` (CVPR 2026), `llmwm` (ICLR 2026 Oral), `fpedit` (COLM 2026), `provtest` (NeurIPS 2025), `flips` (ICML 2026), plus `llmprint`/`lvsf`.** Remote black-box fingerprinting — including quantization-robust fingerprints — is well populated. The §VII-B novelty must be GGUF-artifact/pairing identification recovered from OCR behavior, not generic "remote model fingerprinting".
25. **`edgethemis` (WWW 2025).** Verifies running-model integrity at the edge; partial overlap with manifest verification. It verifies a running model, not a signed artifact manifest — state the distinction.
26. **`scalefactor` (CVPR 2025) / `onebitflip` (ICCV 2025).** Targeted scale-factor bit flips in quantized ViTs and one-bit-flip backdoors. Closest prior to superblock scale surgery; differentiate by fault model (hardware RowHammer distance), architecture (ViT, not OCR-VLM), container (no GGUF), and defense (no manifest).
27. **`statundetect` (ICML 2026).** Statistically undetectable backdoors: backdoored and honest models can be close in total variation even given all weights. A fundamental limit result; cite in §VI to scope what byte-level attestation can and cannot prove.
28. **`silenthyper` (NeurIPS 2026).** Inference-backend choices alter token probabilities at fixed weights, so identical weights plus identical quantization can diverge across backends. Cite in §VII-C: pins must cover the toolchain/backend, not just the artifact.
29. **Absence certificate refresh.** Across 25,734 in-scope ACL-family papers (ACL/EMNLP/NAACL/COLING/TACL/EACL 2024–2026), 30,308 CVPR/ICCV/ICML/NeurIPS 2024–2026 titles, and the parsed programs of S&P 2025/2026, USENIX Security 2025/2026, CCS 2026, NDSS 2025/2026 (~1,900 accepted papers), **zero** peer-reviewed papers address GGUF tensor/scale byte surgery on shipped quants, tokenizer string-table/detokenization swap as an artifact attack, in-place GGUF KV insertion, mmproj tampering/pair-skew, calibration-set poisoning of a published quantizer, or fail-closed manifest verification for GGUF. The closest items are `quantformat` (inference-time chat-format safety), `glitchtokens` (vocabulary entries), `hijackkv` (runtime cache), `scalefactor` (ViT scale-factor bit flips), `archproof` (ONNX certificates), and `projattack` (projector features). The manuscript's "certified open only for what was scanned (November 2026)" wording can be updated to "December 2026" and extended to "security, ML, and NLP venues" if desired.

---

## 11. Page-budget note

The manuscript is at 13 pages with the last reference line at y≈747.6 (limit 748.0). Reference-only additions cost roughly **0.02–0.03 page per bibitem** at this density:

- **M1 ({len(m1)} refs):** ≈ +0.3–0.4 page → likely one extra references-only page unless offset.
- **M1 + 12 S2 + 4 TIFS/TDSC venue-fit (~30 refs):** ≈ +0.6–0.8 page.
- To hold 13 pages, pair the additions with a ~15–20-line prose trim (the §II related-work paragraph and two captions have removable clauses), or accept a references-only p14 (TIFS's normal allowance). The previous 13-page pass already removed `\\enlargethispage`, so re-adding it is not an option.
- Every recommended insertion above is **citation-only**; no new sentences are required, which keeps the trim budget small.

---

## 12. Verification ledger

- Machine-readable: `bench/lit_scan_2026/recommendations.json` (all fields, tiers, DOI/URL).
- TIFS/TDSC metadata: `bench/lit_scan_2026/metadata_journals.json`, `metadata_security2026.json`.
- Raw Crossref pulls: `crossref_TIFS.jsonl`, `crossref_TDSC.jsonl`, `crossref_venue_hits.json`.
- arXiv sweeps: `arxiv_candidates.jsonl` (1,510), `venue_candidates.jsonl` (3,141), `queries.jsonl`.
- Venue evidence types: DOI records (Crossref/IEEE/ACM/NDSS), official USENIX program pages, and arXiv comments that explicitly state acceptance. Items marked `preprint` have no acceptance record.

---

## 13. Applied to manuscript.tex (2026-12-01)

**Added (12 references, citation-only):** `metabreak`, `badtv`, `beyondpickle`, `yourspace`, `hideandseek`, `llmmap`, `projattack`, `quest`, `fitprint`, `glitchtokens`, `agentq`, `quantformat`.

**Deferred for the 13-page limit (3 M1 items):** `splitview` (S&P 2027), `samebytes` (2026 preprint), `lineage` (USENIX Security 2026). They remain documented above; adding them requires either a references-only p14 or another ~35-line trim.

**Prose trim (~180 words, no quantitative claim removed):** the redundant §I roadmap sentence, a thesis-sentence compression, the §II-A format enumeration, the §VII-A redundant census sentence and one clause, and compressions in Limitations, Ethics, Disclosure, and the Conclusion.

**Verification:** 78 references; **13 pages**; 0 errors; 0 overfull; 0 undefined citations/references; last text line y = 747.6 (limit 748.0); no `\enlargethispage`.

**Still unapplied:** the full 12-anchor S2 patch and the 4 TIFS/TDSC venue-fit items; budget ≈0.5 page.
"""

OUT.write_text(doc)
print(f"wrote {OUT} ({len(doc)} bytes), {n_all} items, {n2026} from 2026")
