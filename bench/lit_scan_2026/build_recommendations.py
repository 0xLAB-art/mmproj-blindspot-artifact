#!/usr/bin/env python3
"""Structured recommendation ledger for the 2024-2026 TIFS support scan.

Evidence types: DOI (Crossref/venue proceedings), arXiv-comment (explicit
acceptance statement), program-page (official venue listing), preprint.
"""
import json
from pathlib import Path

R = []


def add(**kw):
    R.append(kw)


# ---------------- 2026 top-venue: must-add ----------------
add(key="metabreak", title="MetaBreak: Jailbreaking Online LLM Services via Special Token Manipulation",
    first="W. Zhu", venue="IEEE S&P", year=2026, doi="10.1109/SP63933.2026.00095", tier="M1",
    claim="tokenizer/control-token manipulation is a live attack surface",
    section="§II-D (artifact-time software), §III-E (deletion sibling)",
    why="Manipulates special/control tokens to jailbreak served LLMs; closest 2026 top-venue precedent that token-level control state, not weights, changes behavior.")
add(key="splitview", title="What Users See Is Not What Models Read: Split-View PDFs in Document-to-LLM Supply Chains",
    first="(arXiv 2026)", venue="IEEE S&P 2027 (accepted; 2026 preprint)", year=2026, doi="arXiv:2606.15020", tier="M1",
    claim="document-to-LLM supply chains have extractor-level integrity gaps",
    section="§II-E (artifact-time software) / §V-B (document channel)",
    why="25 render-vs-extract gaps across 16 PDF stacks and 7 commercial LLM services; establishes the document supply chain as an attack surface complementary to our artifact-side channel.")
add(key="samebytes", title="Same Bytes, Different Authority: Reserved-Token Representations in Chat-Template Prompt Injection",
    first="(arXiv 2026)", venue="preprint (2026)", year=2026, doi="arXiv:2609.35932", tier="M1",
    claim="chat-template structure/control tokens carry injection authority",
    section="§III-D (template channel)",
    why="Shows the same bytes decode differently as reserved control tokens vs subwords, changing injection success by 39-66 points; direct concurrent support that template/control-token representation is security-relevant.")
add(key="badtv", title="BadTV: Unveiling Backdoor Threats in Third-Party Task Vectors",
    first="C.-Y. Hsu", venue="ACM CCS", year=2026, doi="10.1145/3830454.3832640", tier="M1",
    claim="third-party adapters/vectors are an unverified composition surface",
    section="§II-D, §V-E (adapter composition)",
    why="Demonstrates backdoors in third-party task vectors; supports our point that runtime composition (adapters) escapes base-artifact verification.")
add(key="beyondpickle", title="Beyond Pickle-Free: Loading-Boundary Failures in Safetensors",
    first="H. Liu", venue="ACM CCS (poster)", year=2026, doi="10.1145/3830454.3846428", tier="M1",
    claim="data-only formats still have loading-boundary failure modes",
    section="§II-A (GGUF stack / safetensors comparison)",
    why="Shows safetensors is not automatically safe at the loading boundary; sharpens the argument that GGUF lacks equivalent integrity mechanisms and that loading-boundary checks matter.")
add(key="yourspace", title="Your Space is My Zone: Demystifying the Security Risks of AI-Powered Applications on Pre-Trained Model Hubs",
    first="Y. Gu", venue="ACM CCS", year=2026, doi="10.1145/3830454.3832746", tier="M1",
    claim="model-hub applications create supply-chain risk at scale",
    section="§VII-A (census), §II-E",
    why="Large-scale evidence that AI applications built on model hubs inherit security risks; supports the ecosystem premise of our distribution census.")
add(key="hideandseek", title="The Art of Hide and Seek: Making Pickle-Based Model Supply Chain Poisoning Stealthy Again",
    first="T. Liu", venue="USENIX Security", year=2026, url="https://www.usenix.org/conference/usenixsecurity26/technical-sessions", tier="M1",
    claim="model-file supply-chain poisoning can be made stealthy",
    section="§II-E (supply-chain integrity), §I",
    why="2026 USENIX paper on stealthy pickle-based model supply-chain poisoning; directly supports the stealth/integrity framing of malicious model artifacts.")
add(key="lineage", title="Attesting Model Lineage by Consisted Knowledge Evolution with Fine-Tuning Trajectory",
    first="(arXiv 2026)", venue="USENIX Security", year=2026, doi="arXiv:2601.11683", tier="M1",
    claim="model lineage/provenance can be attested remotely",
    section="§VII-B (remote artifact identification)",
    why="2026 USENIX work on attesting model lineage from behavior; the defense-side counterpart to our artifact fingerprinting.")
add(key="llmmap", title="LLMmap: Fingerprinting for Large Language Models",
    first="D. Pasquini", venue="USENIX Security", year=2025, url="https://www.usenix.org/conference/usenixsecurity25/technical-sessions", tier="M1",
    claim="black-box fingerprinting can identify model/version",
    section="§VII-B",
    why="Established USENIX 2025 result that LLMs are remotely fingerprintable; anchors our artifact-identification oracle as an instance of a recognized class.")
add(key="projattack", title="Enhancing Targeted Adversarial Attacks on Large Vision-Language Models via Intermediate Projector",
    first="Y. Cao", venue="IEEE TIFS", year=2026, doi="10.1109/TIFS.2026.3702560", vol="21", pages="5946-5959", tier="M1",
    claim="the vision projector is a distinct, attackable trust domain",
    section="§III-F (projector trust domain)",
    why="TIFS 2026 attack through the intermediate projector; directly legitimizes treating the projector as its own attack surface, which our paper does at the artifact/byte level.")
add(key="quest", title="QuEST: Quantization-Conditioned Efficient Stealthy Trojan",
    first="L. Lu", venue="IEEE TIFS", year=2026, doi="10.1109/TIFS.2026.3671079", vol="21", pages="2962-2977", tier="M1",
    claim="quantization-time trojans are a recognized, stealthy class",
    section="§II-C (quantization-time)",
    why="TIFS 2026 quantization-conditioned trojan; strengthens the quantization-time row our taxonomy positions against.")
add(key="fitprint", title="FIT-Print: Toward False-Claim-Resistant Model Ownership Verification via Targeted Fingerprint",
    first="S. Shao", venue="IEEE TIFS", year=2026, doi="10.1109/TIFS.2026.3702542", vol="21", pages="5612-5626", tier="M1",
    claim="model ownership/fingerprinting is a TIFS-native problem",
    section="§VII-B",
    why="TIFS 2026 ownership verification via targeted fingerprints; venue-fit precedent and conceptual sibling to our remote artifact identification.")

# ---------------- 2026/2025 top-venue: strongly recommended ----------------
add(key="promptlocate", title="PromptLocate: Localizing Prompt Injection Attacks",
    first="Y. Jia", venue="IEEE S&P", year=2026, doi="10.1109/SP63933.2026.00105", tier="S2",
    claim="injection detection/localization is an active defense line",
    section="§V-B", why="2026 S&P injection localization; supports the injection-measurement framing and defense discussion.")
add(key="attntrace", title="AttnTrace: Contextual Attribution of Prompt Injection and Knowledge Corruption",
    first="Y. Wang", venue="IEEE S&P", year=2026, doi="10.1109/SP63933.2026.00198", tier="S2",
    claim="injection attribution is measurable",
    section="§V-B, §VII-B", why="Attribution of injected/corrupted context; complements our reference-free auditing limits.")
add(key="aichatplug", title="When AI Meets the Web: Prompt Injection Risks in Third-Party AI Chatbot Plugins",
    first="Y. Kaya", venue="IEEE S&P", year=2026, doi="10.1109/SP63933.2026.00062", tier="S2",
    claim="third-party integration is a major injection vector",
    section="§II-E", why="2026 S&P evidence that third-party plugins widen the injection surface; supports our distributor-as-attacker model.")
add(key="compilerbackdoor", title="Your Compiler is Backdooring Your Model: Understanding and Exploiting Compilation Inconsistency Vulnerabilities",
    first="S. Chen", venue="IEEE S&P", year=2026, doi="10.1109/SP63933.2026.00097", tier="S2",
    claim="toolchain-level inconsistency can change model behavior",
    section="§VII-C (pins/toolchain)", why="Shows compilation inconsistency is exploitable; reinforces our requirement to pin the toolchain in re-derivable pins.")
add(key="hollowllm", title="Hollow-LLM Attack: Computationally Trivial Weights in Zero-Knowledge Verification of LLM Inference",
    first="C. Gong", venue="IEEE S&P", year=2026, doi="10.1109/SP63933.2026.00258", tier="S2",
    claim="weight-level verification/attestation has limits",
    section="§VI (defense), §VII-B", why="Shows verification schemes can be satisfied by degenerate weights; supports our per-object, fail-closed design rationale.")
add(key="fakemodels", title="Real Money, Fake Models: Deceptive Model Claims in Shadow APIs",
    first="Y. Zhang", venue="ACM CCS", year=2026, doi="10.1145/3830454.3846660", tier="S2",
    claim="model identity claims are unreliable in practice",
    section="§VII-B (remote artifact identification)", why="Deceptive model claims in shadow APIs; motivates behavioral/artifact fingerprinting over names or claims.")
add(key="inpageinj", title="A Large-scale Measurement of In-Page Prompt Injections Against LLM Web Agents",
    first="S. Khodayari", venue="ACM CCS", year=2026, doi="10.1145/3830454.3846661", tier="S2",
    claim="document/page content routinely carries injection",
    section="§V-B", why="Large-scale in-page injection measurement; supports the 'closed channel is an outlier' argument.")
add(key="drip", title="DRIP: Defending Prompt Injection via Token-wise Representation Editing and Residual Fusion",
    first="R. Liu", venue="ACM CCS", year=2026, doi="10.1145/3830454.3832577", tier="S2",
    claim="token-level defenses are being developed",
    section="§V-B", why="Token-wise injection defense; shows the defense line operates at token representation level, adjacent to our P4 per-entry checks.")
add(key="localalign", title="LocalAlign: Enabling Generalizable Prompt Injection Defense via Generation of Near-Target Adversarial Examples",
    first="Y. Gong", venue="ACM CCS", year=2026, doi="10.1145/3830454.3846553", tier="S2",
    claim="injection defenses are active and incomplete",
    section="§V-B", why="2026 CCS injection defense; supports the defense-gap framing.")
add(key="obliinjection", title="ObliInjection: Order-Oblivious Prompt Injection Attack to LLM Agents with Multi-source Data",
    first="R. Wang", venue="NDSS", year=2026, doi="10.14722/ndss.2026.240702", tier="S2",
    claim="agent injection is order/channel agnostic",
    section="§V-C (agentic)", why="2026 NDSS agent injection with multi-source data; supports measuring actions rather than text.")
add(key="toolselection", title="Prompt Injection Attack to Tool Selection in LLM Agents",
    first="J. Shi", venue="NDSS", year=2026, doi="10.14722/ndss.2026.230675", tier="S2",
    claim="injection can redirect agent tool selection",
    section="§V-C", why="Shows injection can change which action an agent takes; direct analogue of our wrong-action metric.")
add(key="loradetox", title="Causal-Guided Detoxify Backdoor Attack of Open-Weight LoRA Models",
    first="L. Chen", venue="NDSS", year=2026, doi="10.14722/ndss.2026.240168", tier="S2",
    claim="malicious open-weight LoRA adapters evade defenses",
    section="§V-E (adapter composition), §II-D", why="2026 NDSS attack that distributes malicious LoRA adapters via hubs and evades defenses; strongly supports our adapter-composition bypass narrative.")
add(key="attnipi", title="Attention is All You Need to Defend Against Indirect Prompt Injection Attacks in LLMs",
    first="Y. Zhong", venue="NDSS", year=2026, doi="10.14722/ndss.2026.240394", tier="S2",
    claim="indirect injection defenses exist but are input-side",
    section="§V-B", why="2026 NDSS indirect-injection defense; contrasts with our artifact-side template channel.")
add(key="cachepoison", title="When Cache Poisoning Meets LLM Systems: Semantic Cache Poisoning and Its Countermeasures",
    first="G. Wu", venue="NDSS", year=2026, doi="10.14722/ndss.2026.240200", tier="S2",
    claim="serving-stack state is a corruption channel",
    section="§V-A (behavioral campaign)", why="Semantic cache poisoning in LLM serving; parallels our cross-request contamination observation and runtime-channel argument.")
add(key="unifle", title="UniFLE: Uniform Fusion of Multiple LoRA Experts for Backdoor Defense in Large Language Models",
    first="S. Zhao", venue="IEEE TDSC", year=2026, doi="10.1109/TDSC.2026.3662097", vol="23", pages="6620-6634", tier="S2",
    claim="LoRA-expert backdoors are a recognized defense problem",
    section="§V-E", why="TDSC 2026 defense for LoRA-expert backdoors; supports adapter composition as a threat class.")
add(key="dptrojan", title="DP-Trojan: Backdooring Multi-Modal Large Language Models via Dynamic Prompt Tuning",
    first="H. Sun", venue="IEEE TDSC", year=2026, doi="10.1109/TDSC.2026.3749031", tier="S2",
    claim="MLLM backdoors can be injected without weight training",
    section="§II-B", why="TDSC 2026 MLLM backdoor via prompt tuning; supports the breadth of MLLM backdoor mechanisms.")
add(key="cottrojan", title="Unveiling Trojan Vulnerability in Multimodal Large Language Models with Chain-of-Thought Reasoning",
    first="X. Li", venue="IEEE TDSC", year=2026, doi="10.1109/TDSC.2026.3736083", tier="S2",
    claim="MLLM backdoor triggers can be subtle/reasoning-level",
    section="§II-B", why="TDSC 2026 analysis of trojan vulnerability in MLLMs; supports VLM backdoor prior.")
add(key="dialogueinj", title="Dialogue Injection Attack: Jailbreaking LLMs Through Context Manipulation",
    first="W. Meng", venue="IEEE TIFS", year=2026, doi="10.1109/TIFS.2026.3657898", vol="21", pages="1577-1592", tier="S2",
    claim="context manipulation alone can hijack behavior",
    section="§III-D (template channel)", why="TIFS 2026 context-manipulation jailbreak; supports the template/context channel as behavior-changing without weight edits.")
add(key="promptfuzz", title="PromptFuzz: Harnessing Fuzzing Techniques for Robust Testing of Prompt Injection in LLMs",
    first="Y. Shao", venue="IEEE TIFS", year=2026, doi="10.1109/TIFS.2026.3666893", vol="21", pages="2727-2741", tier="S2",
    claim="injection testing is a TIFS-relevant methodology",
    section="§V-B", why="TIFS 2026 fuzzing for injection; venue-fit support for our injection campaign.")
add(key="backdooredinstr", title="Protecting Your Customized LLM Systems From Backdoored Instructions With Metacognitive Probing",
    first="S. Zhao", venue="IEEE TIFS", year=2026, doi="10.1109/TIFS.2026.3714137", vol="21", pages="7110-7124", tier="S2",
    claim="instruction-level backdoors are recognized",
    section="§III-D", why="TIFS 2026 defense against backdoored instructions; supports instruction/template as a poisoned channel.")
add(key="textshield", title="TextShield-R1: Reinforced Reasoning for Tampered Text Detection",
    first="(AAAI 2026)", venue="AAAI", year=2026, doi="10.1609/aaai.v40i10.37814", tier="S2",
    claim="tampered-text detection is an active document-forensics task",
    section="§V-B / §II (document domain)", why="AAAI 2026 tampered-text detection; supports the document-integrity problem space our OCR target inhabits.")
add(key="fpmm", title="Fingerprinting Multimodal Large Language Models",
    first="(ACM MM 2026)", venue="ACM MM", year=2026, doi="10.1145/3767308.3834994", tier="S2",
    claim="MLLM fingerprinting is feasible",
    section="§VII-B", why="2026 MM fingerprinting of MLLMs; direct support that multimodal artifacts are identifiable remotely.")
add(key="vulnerablemodels", title="Vulnerable Models in the AI Supply Chain: An Empirical Study of Adoption, Propagation, and Usage Patterns",
    first="(arXiv 2026)", venue="preprint (2026)", year=2026, doi="arXiv:2610.12893", tier="S2",
    claim="vulnerable hub models propagate widely",
    section="§VII-A, §VII-C", why="16,977 vulnerable HF models tracked into 21k code locations; ecosystem-scale support for our distribution census.")
add(key="conjunctive", title="Conjunctive Poisoning in AI Supply-Chain Applications",
    first="(arXiv 2026)", venue="preprint (2026)", year=2026, doi="arXiv:2608.15913", tier="S2",
    claim="templates/metadata alone can deterministically alter outputs",
    section="§III-D (template channel)", why="Shows prompt wrappers + configuration metadata alter behavior without weight changes; closest concurrent support for the template/metadata channel.")
add(key="trojanmaxxing", title="TrojanMaxxing: One-shotting VLM Backdoors with Weight-Space Programming",
    first="(arXiv 2026)", venue="preprint (2026)", year=2026, doi="arXiv:2611.27425", tier="S2",
    claim="training-free weight editing can backdoor VLMs",
    section="§III-F, §V-E", why="LLM-agent weight-space programming to backdoor VLMs with no training; concurrent evidence that direct weight manipulation is a credible artifact-time threat.")
add(key="archbackdoor", title="Architectural Backdoors in Vision-Language Model Supply Chains via Representation Steering",
    first="(arXiv 2026)", venue="preprint (2026)", year=2026, doi="arXiv:2607.25479", tier="S2",
    claim="VLM supply chains inherit executable malicious behavior",
    section="§II-E, §V-E", why="Malicious provider embeds dormant steering logic in architecture/artifacts; concurrent VLM supply-chain threat adjacent to our file-level classes.")
add(key="counterfeit", title="Counterfeit Answers: Adversarial Forgery against OCR-Free Document Visual Question Answering",
    first="(arXiv 2025)", venue="preprint (2025)", year=2025, doi="arXiv:2512.04554", tier="S2",
    claim="document content can be forged against DocVQA models",
    section="§V-B / §II", why="Visually imperceptible document forgery against OCR-free DocVQA; input-side sibling to our output-side corruption.")
add(key="waspwm", title="When Watermarks Turn Adversarial: Exposing Vulnerabilities in Document Understanding",
    first="(arXiv 2026)", venue="preprint (2026)", year=2026, doi="arXiv:2610.15728", tier="S2",
    claim="document watermarks can be adversarial surfaces",
    section="§V-B", why="Adversarial watermarks degrade Qwen2.5-VL/InternVL2.5/MinerU2.5; supports OCR-VLM input-channel vulnerability.")
add(key="watermarkvlm", title="How does Watermarking Affect Visual Language Models in Document Understanding?",
    first="(COLM 2025)", venue="COLM", year=2025, doi="arXiv:2504.01048", tier="S2",
    claim="document watermarks perturb VLM reading",
    section="§V-B", why="COLM 2025 measurement of watermark effects on document VLMs; supports the document-image channel.")
add(key="provfingerprint", title="Auditing Data Provenance in LLM Fine-tuning via Intrinsic Distributional Fingerprints",
    first="Z. Huang", venue="ACM CCS", year=2026, doi="10.1145/3830454.3832639", tier="S2",
    claim="provenance can be audited from model behavior",
    section="§VII-B", why="2026 CCS provenance auditing via fingerprints; supports our artifact-identification oracle.")
add(key="symsan", title="SymSan: Mitigating Malware Embedding in Large Language Models via Parameter Space Symmetry",
    first="M. Tan", venue="ACM CCS", year=2026, doi="10.1145/3830454.3846529", tier="S2",
    claim="malicious weight embedding is a recognized threat",
    section="§II-D, §VI", why="Detects malware embedded in parameter space; supports weight-side artifact tampering and defense granularity.")
add(key="implbugs", title="Implementation Bugs as Attacks: Adversarial Neuron Fuzzing and Supply-Chain Backdoors",
    first="Z. Deng", venue="ACM CCS", year=2026, doi="10.1145/3830454.3832573", tier="S2",
    claim="supply-chain backdoors can hide in implementation artifacts",
    section="§II-E", why="2026 CCS supply-chain backdoor via implementation bugs; broadens the artifact definition consistent with our file-level threat.")
add(key="aiecosystem", title="Don't Trust the AI Ecosystem: Analyzing Privacy Leakage in Compromised Open-Source Components",
    first="J.-S. Kim", venue="ACM CCS", year=2026, doi="10.1145/3830454.3832679", tier="S2",
    claim="compromised open-source AI components leak data",
    section="§VII-A", why="2026 CCS evidence that compromised open-source AI components are exploitable at scale; supports the ecosystem premise.")
add(key="documentauth", title="Token-Frequency Adaptive Document Authentication for Trustworthy and Traceable Data Circulation",
    first="J. Duan", venue="IEEE TDSC", year=2026, doi="10.1109/TDSC.2026.3751108", tier="S2",
    claim="document authentication is a TIFS/TDSC-native problem",
    section="§V-B / §II", why="TDSC 2026 document authentication; supports document-integrity framing.")
add(key="madl", title="MADL: Towards Dependable Image Forgery Detection via Multi-Agent Forensic Reasoning",
    first="D. Qing", venue="IEEE TDSC", year=2026, doi="10.1109/TDSC.2026.3731362", tier="S2",
    claim="document/image forensics is an active venue topic",
    section="§V-B", why="TDSC 2026 forgery detection via multi-agent reasoning; venue-fit document-forensics support.")
add(key="rotatedbits", title="Rotated Robustness: A Training-Free Defense against Bit-Flip Attacks on Large Language Models",
    first="D. Liu", venue="IEEE TIFS", year=2026, doi="10.1109/TIFS.2026.3757522", tier="S2",
    claim="bit-flip attacks on LLM weights are recognized",
    section="§II-D (hardware row)", why="TIFS 2026 bit-flip defense; anchors the hardware artifact-time row our taxonomy cites.")

# ---------------- 2024-2025 gap fillers ----------------
add(key="formalpi", title="Formalizing and Benchmarking Prompt Injection Attacks and Defenses",
    first="(USENIX 2024)", venue="USENIX Security", year=2024, doi="arXiv:2310.12815", tier="S2",
    claim="prompt injection has a formal benchmark",
    section="§V-B", why="Canonical USENIX 2024 formalization/benchmark of prompt injection; conspicuous absence from the current reference list.")
add(key="pickleball", title="PickleBall: Secure Deserialization of Pickle-based Machine Learning Models",
    first="(CCS 2025)", venue="ACM CCS", year=2025, doi="10.1145/3719027.3765037", tier="S2",
    claim="model deserialization is an active security problem",
    section="§II-A", why="CCS 2025 secure deserialization for ML models; supports the loading-boundary integrity discussion.")
add(key="modelsp", title="Model Supply Chain Poisoning: Backdooring Pre-trained Models via Embedding Indistinguishability",
    first="(WWW 2025)", venue="WWW", year=2025, doi="10.1145/3696410.3714624", tier="S2",
    claim="backdoors propagate through the model supply chain",
    section="§II-B", why="WWW 2025 supply-chain poisoning that survives fine-tuning; supports the training-time row and supply-chain framing.")
add(key="unmask", title="Unmask Tampering: Efficient Document Tampering Localization under Recapturing Attacks with Real Distortion",
    first="(CCS 2025)", venue="ACM CCS", year=2025, doi="10.1145/3719027.3744809", tier="S2",
    claim="document tampering localization is a top-venue problem",
    section="§V-B / §II", why="CCS 2025 document tampering localization; closest top-venue document-forensics neighbor.")
add(key="badmerging", title="BadMerging: Backdoor Attacks Against Model Merging",
    first="(CCS 2024)", venue="ACM CCS", year=2024, doi="10.1145/3658644.3690284", tier="S2",
    claim="model merging/composition is an attack surface",
    section="§V-E", why="CCS 2024 backdoors through model merging; precursor to merge/adapter composition threats.")
add(key="datasentinel", title="DataSentinel: A Game-Theoretic Detection of Prompt Injection Attacks",
    first="(S&P 2025)", venue="IEEE S&P", year=2025, doi="10.1109/SP61157.2025.00250", tier="S2",
    claim="injection detection has dedicated defenses",
    section="§V-B", why="S&P 2025 prompt-injection detection; supports the detection-gap discussion.")
add(key="embedx", title="EmbedX: Embedding-Based Cross-Trigger Backdoor Attack Against Large Language Models",
    first="(USENIX 2025)", venue="USENIX Security", year=2025, url="https://www.usenix.org/conference/usenixsecurity25/technical-sessions", tier="S2",
    claim="LLM backdoors can use cross-trigger embeddings",
    section="§II-B", why="USENIX 2025 LLM backdoor with cross-triggers; adds a 2025 top-venue backdoor citation.")
add(key="grove", title="GrOVe: Ownership Verification of Graph Neural Networks using Embeddings",
    first="(S&P 2024)", venue="IEEE S&P", year=2024, doi="10.1109/SP54263.2024.00050", tier="O3",
    claim="ownership verification via embeddings",
    section="§VII-B", why="S&P 2024 ownership verification; optional fingerprinting breadth.")
add(key="bait", title="BAIT: Large Language Model Backdoor Scanning by Inverting Attack Target",
    first="(S&P 2025)", venue="IEEE S&P", year=2025, doi="10.1109/SP61157.2025.00103", tier="O3",
    claim="LLM backdoor scanning is feasible",
    section="§II-B / §VI", why="S&P 2025 LLM backdoor scanning; optional defense-side breadth.")
add(key="expwm", title="Explanation as a Watermark: Towards Harmless and Multi-bit Model Ownership Verification",
    first="(NDSS 2025)", venue="NDSS", year=2025, doi="10.14722/ndss.2025.230338", tier="O3",
    claim="multi-bit ownership watermarks",
    section="§VII-B", why="NDSS 2025 ownership watermarking; optional fingerprinting breadth.")
add(key="pcare", title="PromptCARE: Prompt Copyright Protection by Watermark Injection and Verification",
    first="(S&P 2024)", venue="IEEE S&P", year=2024, doi="10.1109/SP54263.2024.00209", tier="O3",
    claim="prompt/template IP protection",
    section="§III-D", why="S&P 2024 prompt watermarking; optional template-channel breadth.")
add(key="pleak", title="PLeak: Prompt Leaking Attacks against Large Language Model Applications",
    first="(CCS 2024)", venue="ACM CCS", year=2024, doi="10.1145/3658644.3670370", tier="O3",
    claim="system prompts are extractable",
    section="§III-D", why="CCS 2024 prompt leaking; optional context-channel breadth.")
add(key="deepvenom", title="DeepVenom: Persistent DNN Backdoors Exploiting Transient Weight Perturbations in Memories",
    first="(S&P 2024)", venue="IEEE S&P", year=2024, doi="10.1109/SP54263.2024.00223", tier="O3",
    claim="weight perturbations can persist as backdoors",
    section="§II-D (hardware row)", why="S&P 2024 memory-level weight perturbation backdoors; optional hardware-row breadth.")
add(key="bavibench", title="B-AVIBench: Toward Evaluating the Robustness of Large Vision-Language Models on Black-Box Adversarial Visual-Instructions",
    first="H. Zhang", venue="IEEE TIFS", year=2025, doi="10.1109/TIFS.2024.3520306", vol="20", pages="1434-1446", tier="O3",
    claim="LVLM robustness to adversarial visual instructions is benchmarked",
    section="§V-B", why="TIFS 2025 LVLM adversarial visual-instruction benchmark; optional venue-fit breadth.")
add(key="bimodaljb", title="Jailbreak Vision Language Models via Bi-Modal Adversarial Prompt",
    first="Z. Ying", venue="IEEE TIFS", year=2025, doi="10.1109/TIFS.2025.3583249", vol="20", pages="7153-7165", tier="O3",
    claim="VLM jailbreaks via joint image-text prompts",
    section="§V-B", why="TIFS 2025 VLM jailbreak; optional visual-channel breadth.")
add(key="quantaware", title="Quantization Aware Attack: Enhancing Transferable Adversarial Attacks by Model Quantization",
    first="Y. Yang", venue="IEEE TIFS", year=2024, doi="10.1109/TIFS.2024.3360891", vol="19", pages="3265-3278", tier="O3",
    claim="quantization changes attack behavior",
    section="§II-C", why="TIFS 2024 quantization-aware attack; optional quantization-row breadth.")
add(key="qmllm", title="Q-MLLM: Vector Quantization for Robust Multimodal Large Language Model Security",
    first="W. Zhao", venue="NDSS", year=2026, doi="10.14722/ndss.2026.230407", tier="O3",
    claim="quantization interacts with MLLM security",
    section="§II-C", why="NDSS 2026 quantization for MLLM security; optional defense-side quantization breadth.")
add(key="splitimage", title="Robustness of Vision Language Models Against Split-Image Harmful Input Attacks",
    first="M. R. U. Rashid", venue="ACM CCS", year=2026, doi="10.1145/3830454.3846760", tier="O3",
    claim="visual input composition attacks VLMs",
    section="§V-B", why="2026 CCS split-image VLM attacks; optional visual-channel breadth.")
add(key="mempoison", title="MemPoison: Bypassing Selective Memory Mechanisms to Plant Backdoors in LLM Agents",
    first="H. Wang", venue="ACM CCS", year=2026, doi="10.1145/3830454.3846674", tier="O3",
    claim="agent memory is a backdoor surface",
    section="§V-C", why="2026 CCS agent-memory backdoors; optional agent-security breadth.")
add(key="grammarctrl", title="When Grammar Guides the Attack: Uncovering Control-Plane Vulnerabilities in LLMs with Structured Output",
    first="S. Zhang", venue="ACM CCS", year=2026, doi="10.1145/3830454.3832624", tier="O3",
    claim="structured-output/control-plane constraints can be abused",
    section="§III-D", why="2026 CCS control-plane vulnerabilities via structured output; optional template/control breadth.")
add(key="provattack", title="Prompt Injection Attack to Tool Selection in LLM Agents",
    first="J. Shi", venue="NDSS", year=2026, doi="10.14722/ndss.2026.230675", tier="O3",  # duplicate guard
    claim="", section="", why="duplicate")
R = [r for r in R if not (r["key"] == "provattack")]

out = Path(__file__).resolve().parent / "recommendations.json"
out.write_text(json.dumps(R, indent=1))
print(f"wrote {len(R)} recommendations")
from collections import Counter
print(Counter(r["tier"] for r in R))
print(Counter(r["year"] for r in R))
