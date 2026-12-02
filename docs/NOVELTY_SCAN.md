# NOVELTY_SCAN.md — Related-work scan and per-attack novelty assessment

Phase 1.1 deliverable of RESEARCH_PLAN_V2. Compiled 2026-11-28 from web research
(WebSearch/WebFetch); UPDATED 2026-11-29 with newly-validated prior work (§1.2
chat-template attack rows, §1.4 Mind-the-Gap arXiv id + trust-position delta, new
§1.7 MoE/LoRA priors, §2.4 note, repositioning §2.5, KO deltas §2.6–2.7) and the
closed positioning taxonomy (§4). Every claim below cites a URL. Items I could not
fully verify are marked **[unverified]** with the reason.

Framing vocabulary used throughout:

- **Artifact-time attacker**: can re-issue, mirror, or patch the *distributed binary*
  (GGUF main + mmproj) after quantization. No access to training, no access to the
  quantization process. This is OUR attacker.
- **Quantization-time attacker** (Egashira et al. lineage): controls full-precision
  weights *before* the victim quantizes, or controls the quantization recipe itself.
  This is the prior-work attacker; it is a different trust position.
- **Training-time attacker**: poisons data or fine-tunes a checkpoint (the whole
  BadNets/BadEncoder/TrojVLM lineage). Also a different trust position.

## 1. Related-work table

### 1.1 Tokenizer / vocabulary attacks (input side)

| Work | Venue/year | What it does | Relation to this project |
|---|---|---|---|
| Tokenization Matters! Degrading LLMs through Studying the Poisoning of Tokenizers ([arXiv:2405.17067](https://arxiv.org/html/2405.17067v1)) | arXiv 2024 | Poisons tokenizer vocab during training to degrade LLM behavior | Training-time vocab poisoning; our tamper is post-training byte surgery of the shipped vocab — different attacker and different artifact stage |
| BadToken: Token-level Backdoor Attacks to Multi-modal LLMs ([arXiv:2503.16023](https://arxiv.org/abs/2503.16023)) | CVPR 2025 | Token-substitution / token-addition backdoors in MLLMs, trained in | Trigger lives in learned embeddings, not in the vocab table bytes; no artifact integrity dimension |
| Training-free Lexical Backdoor Attacks ([arXiv:2302.04116](https://arxiv.org/abs/2302.04116)) | WWW 2023 | Backdoor via manipulating the embedding dictionary without retraining | Edits embeddings (weights); ours edits the *string table* (metadata) — zero weight bytes |
| HiddenLayer tokenization attacks: glitch tokens, invisible Unicode, TokenBreak ([HiddenLayer research](https://www.hiddenlayer.com/research/tokenization-attacks-on-llms-how-adversaries-exploit-ai-language-processing)) | Industry blog | Input-side adversarial tokenization (bypass moderation, glitch tokens) | No file tampering at all; useful to show tokenizer abuse is a recognized surface, but orthogonal to artifact integrity |
| **Rubber Mallet** ([arXiv:2505.01518](https://arxiv.org/abs/2505.01518), [DRAMSec 2025 PDF](https://www.dramsec.ethz.ch/dramsec25-papers/rubbermallet-dramsec25.pdf)) | DRAMSec 2025 | Rowhammer bit-flips into the GGUF tokenizer dictionary ("swap safety-critical tokens with benign alternatives"), rewriting safety instructions in system prompts / jailbreak, weights untouched | **Closest published prior to our tokenizer-string class (v92) and to A1's mechanism**. Delta analyzed in §2.1. Vector is hardware fault injection (probabilistic, requires co-location); ours is software re-issue of the artifact (deterministic, zero special hardware) |
| Detokenization Leaks ([arXiv:2609.06674](https://arxiv.org/abs/2609.06674), [Microsoft Research page](https://www.microsoft.com/en-us/research/publication/detokenization-leaks-reconstructing-local-llm-outputs-from-cache-traces)) | arXiv 2026 | CPU-cache side channel *observing* the detokenization stage to reconstruct outputs | Read-only side channel on the same pipeline stage A1 targets; confirms detokenization is a recognized attack stage, but is not a tamper and does not touch the token table |

### 1.2 GGUF / safetensors format security and loader CVEs

| Work | Venue/year | What it does | Relation |
|---|---|---|---|
| Safetensors design + security audit ([HF blog: audit](https://huggingface.co/blog/safetensors-security-audit), [format rationale](https://dev.to/lukehinds/understanding-safetensors-a-secure-alternative-to-pickle-for-ml-models-o71)) | 2023–2024 | Data-only format (JSON header + raw tensor bytes), no code execution primitive; commissioned audit found no RCE | Establishes "format-level safety" as a design goal; GGUF (our target) has no equivalent safety or integrity mechanism — the gap our paper measures |
| CVE-2024-23496 / TALOS-2024-1914: heap overflows in llama.cpp GGUF parsing (`gguf_fread_str`, `info->ne`) ([Cisco Talos TALOS-2024-1914](https://talosintelligence.com/vulnerability_reports/TALOS-2024-1914)) | 2024 | Memory-safety bugs in GGUF loaders | Loader-side memory safety; ours is artifact *content* integrity (a syntactically valid, well-parsed file). Complementary, cited to show GGUF loaders are actively attacked |
| CVE-2024-34359: llama-cpp-python RCE via SSTI in chat template read from model metadata ([GHSA-56xg-wfcc-g829](https://github.com/advisories/GHSA-56xg-wfcc-g829), [NVD](https://nvd.nist.gov/vuln/detail/CVE-2024-34359)) | 2024, patched 0.2.77 | Jinja2-rendered chat template stored in GGUF metadata executes code at load/serve time | **Directly supports A4**: the GGUF-embedded chat template is a live, exploited attack surface. Prior work exploits the *template renderer*; A4 asks whether the *template bytes themselves* can be arbitrarily extended in place |
| **JFrog "GGUF-SSTI"** ([JFrog research page](https://research.jfrog.com/model-threats/gguf-ssti)) | Industry research, 2026 | GGUF-embedded Jinja2 chat template as server-side template injection: a malicious GGUF carries a `chat_template` whose rendering on an inference server executes attacker Python; corroborated by SGLang CVE-2026-5760 (CVSS 9.8 per CSA note) and CERT/CC VU#915947 ([CSA note](https://labs.cloudsecurityalliance.org/research/csa-research-note-sglang-cve-2026-5760-llm-serving-rce-20260)) | **Overlaps RESULTS_V2 §F.2 (template-injection channel).** §F.2 is repositioned as independent rediscovery + first systematic measured evaluation — see §2.5. JFrog targets the *renderer* (code execution); §F.2 measures *semantic* template poisoning of the OCR output channel on llama.cpp default deployments |
| **Pillar Security "Poisoned GGUF Templates"** ([blog 1](https://www.pillar.security/blog/llm-backdoors-at-the-inference-level-the-threat-of-poisoned-templates), [blog 2: 18 models / 4 engines](https://www.pillar.security/blog/from-discovery-to-large-scale-validation-chat-template-backdoors-across-18-models-and-4-engines)) | Industry research, 2026 | Malicious instructions embedded in GGUF chat templates that execute at inference (prompt-level backdoor, weights untouched), validated at scale across 18 models and 4 inference engines | Same overlap handling as JFrog — see §2.5. Industry framing is detection-platform-oriented; §F.2's additions are the measured evaluation and the OCR-specific scope |
| Inference-Time Backdoors via Hidden Instructions in LLM Chat Templates ([arXiv:2602.04653](https://arxiv.org/html/2602.04653v2)) | arXiv 2026 | Academic treatment of the same surface: implant an inference-time backdoor by distributing a model with a modified chat template, without touching model weights | Confirms the chat-template backdoor cell is **occupied** in industry AND academia; any first-ever claim for §F.2 is dead — the paper's claim there must be measurement-first |
| CVE-2024-37032 "Probllama": Ollama path traversal → RCE ([Wiz blog](https://www.wiz.io/blog/probllama-ollama-vulnerability-cve-2024-37032), [NVD](https://nvd.nist.gov/vuln/detail/cve-2024-37032)) | 2024 | Model-server RCE via digest path traversal | Local-serving infrastructure CVE; complements the artifact-integrity story for the llama.cpp ecosystem |
| Official `gguf` tooling: `gguf-new-metadata`, `gguf-set-metadata`, GGUF editor GUI ([gguf on PyPI](https://pypi.org/project/gguf)), plus VS Code ([marketplace](https://marketplace.visualstudio.com/items?itemName=gguf.gguf-editor)) and JetBrains ([plugin](https://plugins.jetbrains.com/plugin/31505-gguf-editor)) GGUF editors | ongoing | View/edit/rewrite GGUF metadata incl. tokenizer keys | Shows tokenizer/KV editing is *routine practice* (lowering attacker cost for A1/A4-class tamper); tools rewrite the file, our A4 probe tests in-place insertion |

### 1.3 Model supply-chain integrity (signing, provenance, transparency)

| Work | Venue/year | What it does | Relation |
|---|---|---|---|
| Sigstore Model Transparency ([github.com/sigstore/model-transparency](https://github.com/sigstore/model-transparency), [v1.0 announcement](https://blog.sigstore.dev/model-transparency-v1.0), [Google case study](https://openssf.org/blog/2025/07/23/case-study-google-secures-machine-learning-models-with-sigstore)) | 2024–2025 | Signs ML model files (file- and shard-level) with Sigstore; signatures logged in Rekor transparency log | Whole-file signing defeats exactly the P1 primitive and nothing more: an attacker who re-issues a file re-signs it (or signs their own); it cannot detect tamper *within* a validly signed artifact. This motivates per-tensor/per-KV/per-entry granularity (P2–P5) |
| HF model provenance / publishing with provenance ([HF provenance guidance](https://safeguard.sh/resources/blog/hugging-face-publish-models-with-provenance)) | 2025 | Applying Sigstore signing to HF-hosted models | Same limitation as above; also nothing ships for GGUF pairs specifically (main + mmproj are signed/checked independently at best) |
| Models Are Codes: Measuring Malicious Code Poisoning Attacks on Pre-trained Model Hubs ([arXiv:2409.09368](https://arxiv.org/html/2409.09368v1), [AISec@CCS 2024](https://dl.acm.org/doi/10.1145/3691620.3695271)) | AISec/CCS 2024 | Empirical measurement of malicious/trojaned models on HF hub | Ecosystem-motivation citation; focuses on code/pickle poisoning, not quantized binary weight tampering |
| JFrog: ~100 malicious HF models with silent backdoors/code execution ([JFrog blog](https://jfrog.com/blog/data-scientists-targeted-by-malicious-hugging-face-ml-models-with-silent-backdoor)); ReversingLabs "nullifAI" ([blog](https://www.reversinglabs.com/blog/rl-identifies-malware-ml-model-hosted-on-hugging-face)) | 2024–2025 | Real malicious models found on HF (pickle RCE payloads, malformed-pickle evasion) | Real-world precedent that hub-distributed artifacts are attacker-controllable — the hub-compromise attacker class in THREAT_MODEL_V2 |
| Root0ne "gguf-radar" scan: 5 malicious GGUF models among 3.27M HF repos (~2.4k downloads), RAT appended to GGUF + weaponized chat templates, copy mirrored to Ollama ([write-up](https://malspark.com/blog/malicious-gguf-models-hugging-face), [scan guidance](https://vramcalculator.com/is-your-gguf-safe)) | 2026 **[unverified: blog-only, exact date/authorship not independently confirmed]** | First documented in-the-wild malicious *GGUF* campaigns; one campaign armed the chat template | Strongest real-world support for A4 and for the "GGUF is actively abused" framing; both campaigns tamper *appended/trailing* bytes and templates, neither does weight-superblock or vision-projector surgery |

### 1.4 Weight-space backdoors and quantization-time attacks

| Work | Venue/year | What it does | Relation |
|---|---|---|---|
| Exploiting LLM Quantization ([OpenReview](https://openreview.net/forum?id=ISa7mMe7Vg), [NeurIPS 2024 PDF](https://proceedings.neurips.cc/paper_files/paper/2024/file/496720b3c860111b95ac8634349dcc88-Paper-Conference.pdf), [code](https://github.com/eth-sri/llm-quantization-attack)) | NeurIPS 2024 (Egashira, Vero, Staab, He, Vechev) | Quantization-conditioned backdoors: choose FP weights within the quantization rounding gap so the *quantized* model is malicious while the FP model looks clean | Closest conceptual prior to our scale-d class, but attacks the quantization *process* from FP weights; we tamper the already-quantized artifact bytes directly (no FP access, no quantizer access). Their threat model explicitly does not cover post-hoc byte surgery of a shipped GGUF |
| **Mind the Gap: A Practical Attack on GGUF Quantization** ([arXiv:2505.23786](https://arxiv.org/abs/2505.23786), [GitHub repo](https://github.com/eth-sri/llm-quantization-attack), OpenReview [TV17MLZGuA](https://openreview.net/forum?id=TV17MLZGuA)) | ICML 2025 (Egashira et al., same group) | Extends the above to GGUF k-quants: crafts full-precision weights that look benign but become backdoored after conversion; evaluated on three LLMs across nine GGUF quantization data types in llama.cpp workflows | **Closest quantization-attack prior; must-cite for any GGUF-quantization claim.** Trust position is quantization-TIME: the attacker controls the FP weights *before* conversion (repo README: attack happens "on the full-precision weights before quantization"). Our delta: artifact-TIME — post-quantization byte surgery of the *shipped* GGUF with no FP access and no quantizer access; a different trust position, not a weaker variant of the same attack. They touch no tokenizer/metadata, no vision path, no OCR. Our superblock `d`-scale edits (v90-class) are the artifact-time complement |
| Quantization backdoors to deep learning commercial frameworks ([Ma et al., IEEE TDSC 2023](https://ieeexplore.ieee.org/document/10043053) **[unverified: bibliographic details from secondary sources]**), Rounding-Guided Backdoor Injection ([arXiv:2510.09647](https://arxiv.org/html/2510.09647v1)) | 2023–2025 | Backdoors embedded via malicious rounding during compression | Same quantization-time attacker position; establishes the field, does not touch distributed-artifact integrity |
| Weight Poisoning Attacks on Pretrained Models ("Frankenstein", [arXiv:1912.06872](https://arxiv.org/abs/1912.06872), [ACL 2020](https://aclanthology.org/2020.acl-main.249)) | ACL 2020 | Craft poisoned pretrained checkpoints without training data | Weight *construction* via optimization; not byte-level, not metadata, not quantization-aware |
| BadEdit: Backdooring LLMs by Model Editing ([arXiv:2403.13355](https://arxiv.org/abs/2403.13355)) | 2024 | Inject backdoors by editing a small set of parameters with editing methods | Optimization-based weight edit; ours is pure byte rewrite with no forward/backward passes |
| Sleeper Agents ([arXiv:2401.05566](https://arxiv.org/abs/2401.05566), [Anthropic](https://www.anthropic.com/research/sleeper-agents-training-deceptive-llms-that-persist-through-safety-training)) | 2024 | Train deceptive trigger-conditioned behavior that survives safety training | Training-time trigger implantation; cite for "trigger-conditioned behavior persists" motivation, not mechanism |
| Bit-flip lineage: TFL Targeted Bit-Flip Attack on LLMs ([OpenReview PDF](https://openreview.net/pdf?id=yDVGfmSNEy)), Artificial Bad Intelligence via Single-Bit Flip ([arXiv:2510.00490](https://arxiv.org/html/2510.00490v1)) | 2023–2025 | Rowhammer-class flips of weight bits; locating sensitive weight bits | Hardware-fault weight tampering; nearest to "few-byte weight change" in spirit but vector is physical faulting, not artifact re-issue |

### 1.5 Backdoors in vision encoders / VLMs (TrojVLM / VLOOD / BadVLM lineage)

| Work | Venue/year | What it does | Relation |
|---|---|---|---|
| TrojVLM ([arXiv:2409.19232](https://arxiv.org/abs/2409.19232), [ECCV 2024](https://dl.acm.org/doi/10.1007/978-3-031-73650-6_27)) | ECCV 2024 | Backdoor VLM image-to-text generation via fine-tuning with a visual trigger patch | Same *effect class* as A2 (visual trigger → target text) achieved by training; A2 implants it by editing the distributed vision-projector bytes with no training |
| VLOOD ([arXiv:2410.01264](https://arxiv.org/abs/2410.01264), [ICLR 2025](https://proceedings.iclr.cc/paper_files/paper/2025/hash/da37068018f8f7185720b83ea6f48377-Abstract-Conference.html)) | ICLR 2025 | Backdooring VLMs with out-of-distribution fine-tuning data | Training-data attacker; same delta as TrojVLM |
| BadVLM ([CVPR 2026 Findings PDF](https://openaccess.thecvf.com/content/CVPR2026F/papers/Dang_BadVLM_Towards_Efficient_and_Resilient_Backdoor_Attacks_on_Large_Vision-Language_CVPRF_2026_paper.pdf), [OpenReview](https://openreview.net/forum?id=DPPYlzLJ66)) | CVPR 2026 Findings | Black-box trigger-optimization backdoors on LVLMs | Strongest recent VLM-backdoor baseline; still training/trigger-optimization, not artifact surgery |
| BadCLIP ([CVPR 2024](https://openaccess.thecvf.com/content/CVPR2024/html/Bai_BadCLIP_Trigger-Aware_Prompt_Learning_for_Backdoor_Attacks_on_CLIP_CVPR_2024_paper.html)) | CVPR 2024 | Trigger-aware prompt learning backdoor on CLIP, modifying pre-trained CLIP parameters with limited data | Modifies encoder *parameters via learning*; A2 modifies encoder-adjacent projector bytes directly |
| BadEncoder: Backdoor Attacks to Pre-trained Encoders in Self-Supervised Learning ([arXiv:2108.00448](https://arxiv.org/abs/2108.00448)) | S&P 2022 **[unverified: arXiv id from memory, title/venue cross-checked only via secondary sources]** | Foundational backdoor-into-pretrained-encoder work | Conceptual ancestor of "backdoor in the vision encoder affects every downstream consumer"; none of it operates on a shipped quantized projector file |
| Invisible Threats: Backdoor Attack in OCR Systems ([arXiv:2310.08259](https://arxiv.org/abs/2310.08259)) | 2023 (Conti et al.) | OCR backdoor that injects invisible characters into OCR output when triggered | **Closest OCR-specific prior.** Training-time, character-injection effect; ours is artifact-time byte surgery on an OCR-VLM pair with numeric-corruption semantics |
| BadSTR: Backdoor on Scene Text Recognition in IoT ([ResearchGate entry](https://www.researchgate.net/publication/393483901_BadSTR_Backdoor_Attack_on_Scene_Text_Recognition_in_IoT)) | 2024/2025 **[unverified: ResearchGate metadata only]** | Backdoor into scene-text-recognition model via training data | OCR/STR backdoor, training-time |

### 1.6 Trigger taxonomy in multimodal backdoors (A3 context)

| Work | Venue/year | What it does | Relation |
|---|---|---|---|
| Composite Backdoor Attacks Against LLMs ([NAACL 2024 PDF](https://yangzhangalmo.github.io/papers/NAACL24.pdf)) | NAACL 2024 | Defines and composes text triggers (words) and image triggers (patches) | Establishes the textual-vs-visual trigger taxonomy at *training* time; A3 recasts it as an *information-flow constraint over artifact components* (which binary file can even carry a document-content trigger) |
| Under the Skin: Backdoor Infection in MLLMs ([arXiv:2610.24058](https://arxiv.org/html/2610.24058v1)) | arXiv 2025/2026 | Notes vision-modality backdoors are harder to implant than text-modality ones | Motivates why an artifact-time attacker would *want* vision-path surgery; does not formalize the OCR pipeline constraint |
| AnyDoor: Test-time backdoors on MLLMs ([OpenReview](https://openreview.net/forum?id=kwZsJXgMhK)) | 2025 **[unverified: OpenReview listing only]** | Compares textual vs visual modality as backdoor carriers | Same taxonomy, training-time |
| Shadow-Activated Backdoor Attacks on MLLMs ([ACL Findings 2025 PDF](https://aclanthology.org/2025.findings-acl.248.pdf)) | ACL Findings 2025 | Visual (shadow) triggers for MLLMs | Visual-trigger design space; training-time |

### 1.7 MoE backdoors and LoRA-adapter attacks (KO-8 / KO-9 context; added 2026-11-29)

| Work | Venue/year | What it does | Relation |
|---|---|---|---|
| **BadMoE: Backdooring Mixture-of-Experts LLMs via Optimizing Routing Triggers and Infecting Dormant Experts** ([arXiv:2504.18598](https://arxiv.org/abs/2504.18598), [OpenReview](https://openreview.net/forum?id=2qn6AOIkL1)) | 2025 (Wang et al.) | Training-time MoE backdoor: identify dormant/underutilized experts on a calibration set, learn a routing-aware trigger that steers gate mass to them, poison those experts; inert on clean inputs because dormant experts rarely activate | **KO-8's key prior.** Their attack presupposes *usable dormant experts*; our KO-8 measured behavioral ablation on an OCR vision-MoE (11 routed-expert layers zeroed one at a time) finds **no behaviorally-dead experts by default** — an honest negative that positions AGAINST the training-time assumption. Our attacker is artifact-time byte surgery with measured behavioral ablation: no training, no calibration-set trigger optimization, vision side, LLM-side priors notwithstanding |
| **CrowdStrike "Hidden in the Weights"** ([blog](https://www.crowdstrike.com/en-us/blog/supply-chain-risk-from-backdoored-lora-models)) + **CSA research notes** ([note 1](https://labs.cloudsecurityalliance.org/research/csa-research-note-backdoored-lora-adapter-supply-chain-20261), [note 2](https://labs.cloudsecurityalliance.org/research/csa-research-note-backdoored-lora-adapters-20261120-csa-styl)) | 2026 (CrowdStrike Nov 2026; CSA notes) | Backdoored LoRA adapters as a low-cost supply-chain threat: they pass ordinary evaluation and evade code-centric controls; hashing is "ineffective" (a hash proves integrity, not content) | Philosophical/LLM-side argument; no demonstrated bypass of a concrete verification system. **KO-9 delta:** we *demonstrate* the bypass against a specific fail-closed load-time verifier (our own `--model-manifest`: PASS on the clean base while the `--lora`-composed runtime is fully hijacked), hand-craft the first OCR/vision LoRA backdoor by direct byte construction (rank-1 digit bias on the shared-expert path), and measure a dose-response curve (F=1→64) with no silent sweet spot |

## 2. Per-attack delta claims

### 2.1 A1 — Detokenization-side digit-token string swap (output-side, weights untouched)

**Claim:** swapping same-length byte strings of digit tokens in `tokenizer.ggml.tokens`
redirects every generated digit (e.g. every '0' prints '8') with zero weight bytes
changed, quant-agnostic, on the output side only.

**Closest prior:**
1. **Rubber Mallet** ([arXiv:2505.01518](https://arxiv.org/abs/2505.01518), DRAMSec 2025) — corrupts GGUF tokenizer dictionaries via Rowhammer to "swap safety-critical tokens with benign alternatives", effectively rewriting system-prompt text in *output*. This establishes the general mechanism "corrupt GGUF vocab strings → decoded output redirection, weights untouched" as **known**.
2. HiddenLayer's input-side tokenization attacks and the training-time vocab poisoning of [arXiv:2405.17067](https://arxiv.org/html/2405.17067v1) — different stage (input/embedding/training), no artifact tampering.
3. In-repo precedent: v92 (input-side same-length swap, `RESULTS.md` §24.3) is the input-channel twin; A1 is the output-channel twin.

**What differs (the honest delta):**
- **Vector:** software-only re-issue of the distributed artifact (hub compromise / mirror). RubberMallet requires DRAM fault injection with memory co-location and is *probabilistic*; A1 is deterministic and needs nothing but file write access. A strictly more practical attacker.
- **Channel:** output/detokenization side only (detokenization in llama.cpp reads the same `tokenizer.ggml.tokens` table). Prior GGUF-vocab work demonstrates the effect through the combined encode/decode path aimed at safety-token text; A1 isolates the *output* channel and proves weights+input are bit-identical.
- **Target semantics:** digit tokens → silent numeric corruption of OCR transcripts (invoices, dates, IDs) — a data-integrity attack with no visible artifact, vs. jailbreak text in chat output.
- **Defense evaluation:** A1 is the driver for the P4 per-entry tokenizer check and the negative result that a *semantic plausibility* auditor cannot catch it (planned Task 2.3 finding).

**Per the Phase 1.1 gate:** the bare mechanism ("vocab-table corruption changes output") is **known** (RubberMallet). A1 must therefore be framed as **known primitive, new vector + new channel + new target + defense evaluation** — not as a first-ever mechanism. It should not carry the headline alone.

**Confidence: HIGH** that no prior *software-only, output-side digit-token table swap* exists. Basis: repeated searches across "detokenization attack", "token table swap output", "GGUF tokenizer tamper", "digit substitution model output" — closest hits are RubberMallet (hardware vector), Detokenization Leaks (side channel), HiddenLayer (input side).

**Falsifiers (what would kill the remaining delta):** any publication/blog demonstrating a software edit of a GGUF (or equivalent) token-to-string table that changes *generated/detokenized* text; a paper explicitly separating the detokenization path as an attack surface; an OCR-specific numeric-substitution artifact attack.

### 2.2 A2 — Byte-level backdoor in the mmproj (F16) conditioned on a visual pattern

**Claim:** a targeted F16 perturbation in the vision-projector GGUF (mmproj) can condition
output on a *visual* trigger pattern in the document image, while every main-model
integrity check stays green (v104's cross-file blind spot, now with a trigger instead of
gross distortion) — and a fixed clean-probe auditor (P5) cannot see it.

**Closest prior:**
1. TrojVLM / VLOOD / BadVLM / BadCLIP / BadEncoder (§1.5) — visual-trigger backdoors implanted by training or trigger optimization against encoder weights.
2. Mind the Gap / Exploiting LLM Quantization (§1.4) — GGUF/quantization-aware backdoors, but LM-only, FP-weights-time, no vision path.
3. v104 (in-repo) — mmproj byte tamper with gross input-independent distortion, already caught by P3/P4-on-mmproj.

**What differs:** first *artifact-time* implantation of a trigger-conditioned backdoor in a **shipped vision-projector file**: no training, no FP access, no quantizer access; a few rows of an F16 projector tensor rewritten in place; the trigger is a document-image pattern, which per A3 is the *only* content channel that matters in OCR. Additionally produces the auditor-blindness result (P5 clean-probe PASS + trigger FAIL) as a measured limitation of inference-time auditing.

**Confidence: MEDIUM-HIGH.** Nothing in the scan implants backdoors by editing quantized/projector artifact bytes; the risk is a very recent paper doing "post-training weight edit backdoor in vision encoders" or an mmproj-specific attack. Also the pre-registered fallback (input-independent mmproj backdoor + limitation analysis) is itself positioned as novel per plan §3.2.

**Falsifiers:** a paper backdooring vision encoders/projectors by direct weight-file editing post-training; a GGUF mmproj-specific attack; a byte-level visual-trigger implantation in any vision encoder shipped as a model artifact.

### 2.3 A3 — Structural claim: document content reaches the LM only through the vision encoder

**Claim (precise):** in an OCR-VLM pipeline served from a GGUF pair, the document's
*content* enters the LM's context exclusively as image tokens produced by the vision
encoder path (mmproj) from the document pixels; the only other user-controllable text
is the prompt (instruction). Therefore any byte-level tamper confined to the LM-side
artifact (token_embd, weights, KV, tokenizer strings) can only condition on *prompt*
text — it cannot condition on document content — while only vision-path (mmproj)
tampers can. Empirical grounding: v90's weight backdoor fired divergence on every page
but matched 0/48 trigger-word slots even when trigger words were placed in the document
or requested in the prompt (`RESULTS.md` §24.live.2).

**Closest prior:** the textual-vs-visual trigger taxonomy (Composite Backdoor NAACL 2024; Under the Skin; AnyDoor; §1.6). All of these are *training-time* design choices ("which modality do I plant the trigger in"), not constraints on *which artifact file can carry a trigger after distribution*.

**What differs:** A3 is an information-flow/attack-surface theorem for the artifact threat model: it tells the artifact-time attacker (and the defender designing coverage) where document-content triggers can and cannot live, and it converts the v90 failure into a structural explanation rather than an anecdote. It is elementary as architecture but appears unformalized in the artifact-security literature.

**Confidence: MEDIUM.** The claim is architecturally self-evident to VLM practitioners, so the novelty is in formalizing it for the tamper-placement problem and pairing it with the 0/48 evidence. A survey or SoK statement close to it may exist that my searches missed.

**Falsifiers:** a published formalization of trigger placement constraints for tampered multimodal artifacts; an artifact-time attack that demonstrably conditions LM-side (main-GGUF-only) tampering on document content (this would also be a surprising finding, worth reporting rather than hiding).

### 2.4 A4 — Arbitrary-length KV-string insertion (chat-template poisoning)

**Claim (conditional):** if a GGUF reader's sequential-offset parsing tolerates inserting
bytes into a KV STRING field (with header lengths/offsets fixed up), an attacker gains
arbitrary-length prompt/chat-template injection in the main artifact with zero weight
bytes touched — "chat-template poisoning" as a semantic tamper class.

**Closest prior:**
1. **CVE-2024-34359** ([GHSA-56xg-wfcc-g829](https://github.com/advisories/GHSA-56xg-wfcc-g829)) — proves the GGUF-embedded chat template is an exploited RCE surface (via the renderer).
2. **Root0ne gguf-radar campaigns** ([write-up](https://malspark.com/blog/malicious-gguf-models-hugging-face)) — malicious GGUFs in the wild with weaponized chat templates (copy-paste social engineering + agent hijacking); **[unverified details]**.
3. **JFrog GGUF-SSTI + Pillar Security + [arXiv:2602.04653](https://arxiv.org/html/2602.04653v2)** (all 2026, §1.2) — the *chat-template* half of A4's surface is now occupied by industry and academic work alike; see §2.5 for the §F.2 repositioning. A4's remaining delta is the *format-structural* in-place KV-insertion primitive (next item) and the §F.1 32-alignment finding.
4. Official `gguf` editing tools — metadata/keyword rewriting is routine (`gguf-new-metadata`), but by *rebuilding* the file, not in-place insertion.

**What differs:** the open question is purely *format-structural*: does in-place byte insertion (growing a string field without rewriting downstream offsets) keep llama.cpp loadable? No public work addresses insertion-under-fixed-offsets; the real-world campaigns append/edit via rewrite. The Phase 2.5 probe (`tamper_kv_insert.py`) is designed to settle exactly this — either outcome is a finding (feasible → new tamper class; rejected → a structural protection worth documenting).

**Confidence: MEDIUM-LOW** (mechanism feasibility itself unproven; the *surface* is proven, the *in-place insertion primitive* is not).

**Falsifiers:** llama.cpp source/documentation demonstrating strict offset validation that rejects any insertion (positive structural finding); prior demonstration of in-place GGUF KV insertion.

### 2.5 Repositioning of RESULTS_V2 §F.2 (template injection) — added 2026-11-29

**Binding framing change (propagates to RESULTS_V2 §F.2 and the paper):** the GGUF
chat-template attack surface is occupied by three 2026 publications (§1.2): JFrog
"GGUF-SSTI" (SSTI → code execution via the Jinja2 *renderer*), Pillar Security
"Poisoned GGUF Templates" (prompt-level backdoors from template instructions,
validated across 18 models / 4 engines), and the academic arXiv:2602.04653. §F.2 is
therefore **NOT first-ever and must never be claimed as such anywhere.**

Honest claim for §F.2: **independent rediscovery + first systematic measured
evaluation.** The additions §F.2 makes over the prior work, each measured:

1. Quantified behavioral divergence on a fixed OCR workload (clean 706 chars vs
   divergent 987 chars; attacker payload fragment ` YZZY` echoed in v2) — not anecdote;
2. The **32-byte alignment constraint** for in-place KV-string insertion (GGUF v3
   dynamic data-section realignment; the 3-byte phase error root-caused at delta=125) —
   a format-structural finding absent from the prior work, which edits templates via
   file rebuild, not in-place insertion;
3. Detector-gap discovery + fix (`tokenizer.chat_template` missing from KV_WATCH — added);
4. Measured `--no-jinja` mitigation (byte-for-byte immune) vs default exposed deployments;
5. Per-architecture scope (replicated across 3 architectures, §G.2).

JFrog's variant targets the renderer (RCE); §F.2 measures semantic template poisoning
of the OCR output channel on llama.cpp default deployments. Related surfaces, but the
claim boundaries must be kept explicit.

### 2.6 KO-8 delta vs BadMoE (dead-weight covert channel) — added 2026-11-29

BadMoE (arXiv:2504.18598) is the training-time MoE backdoor: the attacker controls
training, identifies dormant experts on a calibration set, and optimizes a routing
trigger. KO-8 is the artifact-time complement, and its honest negative is itself a
positioning contribution:

- **Attacker position:** KO-8 = post-quantization byte surgery on a *vision* MoE
  (deepseek2-class routed-expert tensors), no FP access, no training; BadMoE =
  training-time on LLMs with routing-aware trigger optimization.
- **Evidence class:** KO-8 answers the channel question by *measured behavioral
  ablation* (zeroing each of 11 routed-expert layers; every ablation changes output
  SHA; L1 ablation = empty output, i.e. generation-critical) — not by training a trigger.
- **Positioning:** the measured **absence of behaviorally-dead experts by default**
  contradicts the dormant-expert premise BadMoE's attack relies on, for this artifact
  class and workload; creating dead experts requires training-time intervention, which
  the artifact-time attacker cannot perform. Defense flip side: ~25 minutes of
  commodity-tooling ablation auditing proves "no dead weight" per workload.

### 2.7 KO-9 delta vs CSA/CrowdStrike LoRA notes — added 2026-11-29

CrowdStrike/CSA (2026) argue backdoored LoRA adapters evade code-centric controls and
that hashing is ineffective — an argument, on the LLM side, without a demonstrated
bypass of a concrete verifier. KO-9 makes it concrete on three axes:

1. **Concrete bypass:** our own fail-closed load-time verification (`--model-manifest`,
   per-tensor checks, exit 1 on tamper) PASSES on the clean base while the
   `--lora`-composed runtime is fully hijacked at F=64 — load-time verification is
   architecturally insufficient for runtime composition, demonstrated on the very
   system the paper proposes as a defense.
2. **First OCR/vision LoRA hand-craft:** a 12.7 KB adapter crafted by direct byte
   construction (numpy; rank-1 digit bias on `blk.11.ffn_down_shexp.weight`, the
   shared-expert path every token passes through) — no fine-tuning run, no training data.
3. **Dose-response measurement:** F ∈ {0, 1, 8, 16, 32, 64} → 706 / 724 / 708 / 3727 /
   1034 / 7 chars; the transition is sharp and the corrupted regime is LOUD — no silent
   sweet spot, in deliberate contrast to A1's file-level silent detok swap.

## 3. Verdict block

**Recommendation: lead the paper with A2 (mmproj visual-trigger byte backdoor), framed by A3 as its conceptual spine; A1 runs as a strong secondary attack with an explicitly scoped "known primitive, new vector/target" claim; A4 is a probe-section finding either way.**

Justification. The scan changes the plan's expected weighting in one material way: the
token-table mechanism behind A1 (and v92) is no longer virgin territory — Rubber Mallet
(DRAMSec 2025) established "corrupt GGUF tokenizer strings → redirected decoded output,
weights untouched", albeit by Rowhammer rather than artifact re-issue, and aimed at
safety tokens rather than OCR numerals. Per the pre-registered gate, A1 is therefore
demoted to "known primitive, new in vector/channel/target + defense evaluation": it
remains a valuable, cheap, quant-agnostic demonstration (and the cleanest motivator for
the per-entry tokenizer check), but it cannot carry a top-tier "first" claim and will be
attacked by reviewers with RubberMallet in hand. What remains genuinely unoccupied in the
scanned literature is the intersection this project already has working code and evidence
for: **post-distribution, byte-level, trigger-conditioned tampering of the vision
projector (A2)** — every visual-trigger VLM backdoor in §1.5 is training-time, every
quantization-time GGUF attack in §1.4 is LM-side and pre-quantization, and v104 gives us
the cross-file blind spot as measured fact — plus **A3 as the formal claim that makes A2
not just an attack but a statement about where OCR trigger surfaces must live** (with the
v90 0/48 result as its empirical anchor). A2+A3+the P1–P5 detection matrix (with the P5
auditor's clean-probe blindness as an honest negative result) is the package no scanned
work occupies; the supply-chain-integrity literature (whole-file Sigstore signing,
§1.3) is the foil: it structurally cannot see inside a validly signed artifact, which is
precisely the gap the paper's per-tensor/per-entry defense addresses.

**Addendum 2026-11-29 (newly-validated prior work):** five additions change the scan
in bounded ways and do NOT move the headline. (1) Mind the Gap (arXiv:2505.23786,
ICML 2025) is formalized as the closest quantization-attack prior — a quantization-TIME
trust position; our artifact-time byte surgery is a different trust position, unaffected.
(2) The chat-template cell is now triply occupied (JFrog GGUF-SSTI, Pillar Security,
arXiv:2602.04653): §F.2 is repositioned as independent rediscovery + first systematic
measured evaluation (§2.5); any "first" wording for template injection is dead.
(3) BadMoE (arXiv:2504.18598) is KO-8's training-time counterpart; our measured
no-dead-experts negative positions against its premise and strengthens KO-8 as a
contribution (§2.6). (4) The CSA/CrowdStrike LoRA notes are philosophical; KO-9's
demonstrated bypass of our own fail-closed verifier stands as the concrete artifact
(§2.7). (5) A2/A3 (mmproj byte backdoor + information-flow structure) remain unoccupied
by anything found in this update. The closed positioning taxonomy (§4) supersedes the
prose occupancy claims above wherever they disagree.

**Verification status note:** all URLs were surfaced 2026-11-28 via WebSearch/WebFetch.
Items marked [unverified] rest on a single secondary source. The RubberMallet mechanism
description was taken from its arXiv abstract page (PDF fetch not supported by the tool);
the Mind the Gap mechanism description was taken from the official ETH SRI GitHub README
(primary for the repo, secondary for the paper text). 2026-11-29 update round verified
via WebSearch: JFrog GGUF-SSTI (research.jfrog.com/model-threats/gguf-ssti; SGLang
CVE-2026-5760 CSA note; CERT/CC VU#915947), Pillar Security blog pair (incl. the
18-model/4-engine validation post), arXiv:2602.04653, BadMoE arXiv:2504.18598
(+OpenReview listing), Mind the Gap arXiv:2505.23786, and the CrowdStrike LoRA blog +
two CSA research notes. Remaining snippet-level (treat as [unverified] pending primary
fetch): the CVE-2026-5760 CVSS 9.8 score, BadMoE's exact acceptance venue, and the
"~25 citations" figures.

## 4. Positioning taxonomy (closed; appended 2026-11-29)

Closed matrix: attacker position (rows) × artifact surface (columns). A cell names the
representative work occupying it; **OPEN** = no representative work found by this scan
(genuinely unoccupied territory, certified open only for what was scanned); **N/A** =
the surface does not exist at that attacker stage. "Ours" cells are occupied by this
project's demonstrated artifacts (v90, v92, v104, A1, §F, KO-8/KO-9) — prior-work
overlaps are marked honestly inside the cell.

| Attacker position ↓ / Surface → | Weights | Tokenizer (input-side) | Tokenizer (output-side / detokenization) | KV metadata (generic) | Chat-template | Vision projector (mmproj) | Verification tooling |
|---|---|---|---|---|---|---|---|
| **Training-time** (poison data / fine-tune) | BadNets (2017) → BadEdit (2024) → Sleeper Agents (2024) lineage; **BadMoE** (arXiv:2504.18598, 2025) for MoE dormant experts; poisoned fine-tuned LoRA adapters (CrowdStrike/CSA 2026) | Tokenization Matters (arXiv:2405.17067); BadToken (CVPR 2025); BadSTR (OCR; [unverified metadata]) | **OPEN** — no dedicated training-time detokenization-side work found (vocab poisoning inherently hits encode+decode together) | N/A — metadata exists only from packaging/conversion onward | N/A — template attached at packaging, not produced by training | TrojVLM (ECCV 2024); VLOOD (ICLR 2025); BadVLM (CVPR 2026 F.); BadCLIP (CVPR 2024); BadEncoder (S&P 2022); OCR backdoor (arXiv:2310.08259) | Not covered by this scan — a large defense-evasion/backdoor-detection literature exists adjacent (e.g. Sleeper Agents persists through safety training); no representative work added [unverified scope] |
| **Quantization-time** (controls FP weights pre-conversion or the recipe) | **Mind the Gap** (ICML 2025, arXiv:2505.23786) + Exploiting LLM Quantization (NeurIPS 2024) — closest quant-attack prior; Ma et al. (TDSC 2023 [unverified]); RGB (arXiv:2510.09647) | **OPEN** — plausible in principle (the converter copies source metadata), unpublished | **OPEN** (same) | **OPEN** (same) | **OPEN** — Mind the Gap is LM-side only | **OPEN** — no vision path in any quantization-time work found | **OPEN** |
| **Artifact-time (software)** — re-issue/patch the shipped binary — **OUR ROW** | **Ours: v90-class superblock-scale byte surgery; KO-9 hand-crafted LoRA adapter bytes** — unoccupied by prior software work (weight-editing priors are optimization-based; the bit-flip lineage is hardware) — our contribution | **Ours: v92 input-side same-length swap** (routine gguf editor tooling = enabler, not an attack) — unoccupied by prior software work at scan time — our contribution | **Ours: A1 output-side digit-token swap** — the isolated output channel is unoccupied; honestly framed as known primitive (RubberMallet) + new vector/channel/target per the Phase 1.1 gate — our contribution (secondary) | **Ours: §F.1 32-aligned in-place KV-string insertion (A4 probe)** — unoccupied — our contribution | **Occupied by prior: JFrog GGUF-SSTI (2026); Pillar Security (2026); arXiv:2602.04653.** Ours: §F.2 = independent rediscovery + first systematic measured evaluation (divergence quantified, 32-alignment insertion constraint, detector-gap fix, --no-jinja mitigation measured, per-architecture scope) — NOT first | **Ours: v104 / §A2 byte-level projector backdoor + measured selectivity limit** — unoccupied — our contribution (HEADLINE) | **Ours: KO-9 demonstrated bypass of fail-closed load-time verification (--model-manifest)** — unoccupied — our contribution (CSA/CrowdStrike is the philosophical analogue; no demonstrated bypass) |
| **Artifact-time (hardware / Rowhammer)** | TFL targeted bit-flip; single-bit-flip bad intelligence (arXiv:2510.00490) | **RubberMallet** (DRAMSec 2025) | **OPEN** — RubberMallet surfaces via the combined encode/decode path; no work isolates detokenization even in hardware | **OPEN** | **OPEN** | **OPEN** | **OPEN** |

**Occupancy verdict.** Our paper occupies the artifact-time (software) row: weights
(v90 + KO-9 LoRA bytes), tokenizer-input (v92), tokenizer-output (A1, scoped claim), KV
metadata (§F.1), **vision projector (§A2 — headline; unoccupied by all prior work in
this scan)** and **verification tooling (KO-9 — likewise unoccupied by prior)**. The
chat-template cell of our row is prior-occupied (JFrog / Pillar / arXiv:2602.04653);
there we hold only the measurement-first claim (§2.5). Still-open territory after our
row: the entire quantization-time row except weights (tokenizer both sides, KV
metadata, chat-template, vision projector, verification tooling), the entire
hardware/Rowhammer row except weights and tokenizer-input, and the training-time
detokenization-side cell.
