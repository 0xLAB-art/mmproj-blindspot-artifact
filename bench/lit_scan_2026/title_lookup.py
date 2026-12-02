#!/usr/bin/env python3
"""Title lookup on arXiv for a curated candidate list; prints id, date, comments."""
import json
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path

NS = {"a": "http://www.w3.org/2005/Atom", "arxiv": "http://arxiv.org/schemas/atom"}
BASE = "https://export.arxiv.org/api/query?"

TITLES = [
    "Formalizing and Benchmarking Prompt Injection Attacks and Defenses",
    "PickleBall Secure Deserialization of Pickle-based Machine Learning Models",
    "Model Supply Chain Poisoning Backdooring Pre-trained Models via Embedding Indistinguishability",
    "Attesting Model Lineage by Consisted Knowledge Evolution with Fine-Tuning Trajectory",
    "Fingerprinting Multimodal Large Language Models",
    "FPEdit Robust LLM Fingerprinting through Localized Parameter Editing",
    "Same Bytes Different Authority Reserved-Token Representations in Chat-Template Prompt Injection",
    "Counterfeit Answers Adversarial Forgery against OCR-Free Document Visual Question Answering",
    "When Watermarks Turn Adversarial Exposing Vulnerabilities in Document Understanding",
    "How does Watermarking Affect Visual Language Models in Document Understanding",
    "Vulnerable Models in the AI Supply Chain An Empirical Study of Adoption Propagation and Usage Patterns",
    "TrojanMaxxing One-shotting VLM Backdoors with Weight-Space Programming",
    "Architectural Backdoors in Vision-Language Model Supply Chains via Representation Steering",
    "Conjunctive Poisoning in AI Supply-Chain Applications",
    "Do Not Trust the AI Ecosystem Analyzing Privacy Leakage in Compromised Open-Source Components",
    "TextShield-R1 Reinforced Reasoning for Tampered Text Detection",
    "AIForge-Doc A Benchmark for Detecting AI-Forged Tampering in Financial and Form Documents",
    "Jailbreak Vision Language Models via Bi-Modal Adversarial Prompt",
    "B-AVIBench Toward Evaluating the Robustness of Large Vision-Language Model on Black-Box Adversarial Visual-Instructions",
    "Enhancing Targeted Adversarial Attacks on Large Vision-Language Models via Intermediate Projector",
    "QuEST Quantization-Conditioned Efficient Stealthy Trojan",
    "Quantization Aware Attack Enhancing Transferable Adversarial Attacks by Model Quantization",
    "FIT-Print Toward False-Claim-Resistant Model Ownership Verification via Targeted Fingerprint",
    "PromptFuzz Harnessing Fuzzing Techniques for Robust Testing of Prompt Injection in LLMs",
    "Dialogue Injection Attack Jailbreaking LLMs Through Context Manipulation",
    "Protecting Your Customized LLM Systems From Backdoored Instructions With Metacognitive Probing",
    "Image Hijacking Adversarial Images can Control Generative Models at Runtime",
    "FigStep Jailbreaking Large Vision-Language Models via Typographic Visual Prompts",
    "Typography Attacks on Multimodal Contrastive Learning",
    "MM-SafetyBench A Benchmark for Safety Evaluation of Multimodal Large Language Models",
    "Prompt Injection attack against LLM-integrated Applications",
    "What Users See Is Not What Models Read Split-View PDFs in Document-to-LLM Supply Chains",
    "Mirage in the Eyes Hallucination Attack on Multi-modal Large Language Models with Only Attention Sink",
    "CLIBE Detecting Dynamic Backdoors in Transformer-based NLP Models",
    "Attention is All You Need to Defend Against Indirect Prompt Injection Attacks in LLMs",
    "AgentSentry Mitigating Indirect Prompt Injection in LLM Agents via Temporal Causal Diagnostics",
    "AttriGuard Defeating Indirect Prompt Injection in LLM Agents via Causal Attribution of Tool Invocations",
    "Robot Collapse Supply Chain Backdoor Attacks Against VLM-based Robotic Manipulation",
    "Vision Token Masking Alone Cannot Prevent PHI Leakage in Medical Document OCR",
]


def search(title):
    q = 'ti:"%s"' % title
    params = {"search_query": q, "start": 0, "max_results": 3,
              "sortBy": "relevance", "sortOrder": "descending"}
    url = BASE + urllib.parse.urlencode(params)
    req = urllib.request.Request(url, headers={"User-Agent": "lit-scan/1.0"})
    with urllib.request.urlopen(req, timeout=60) as r:
        root = ET.fromstring(r.read())
    out = []
    for e in root.findall("a:entry", NS):
        out.append({
            "id": e.findtext("a:id", "", NS),
            "title": " ".join(e.findtext("a:title", "", NS).split()),
            "published": e.findtext("a:published", "", NS)[:10],
            "comments": e.findtext("arxiv:comment", "", NS),
            "authors": [a.findtext("a:name", "", NS) for a in e.findall("a:author", NS)],
            "abstract": " ".join(e.findtext("a:summary", "", NS).split()),
        })
    return out


results = []
for t in TITLES:
    try:
        hits = search(t)
        best = hits[0] if hits else None
        results.append({"query_title": t, "best": best, "n": len(hits)})
        if best:
            print(f"Q: {t[:60]}\n   -> {best['id'].split('/')[-1]} | {best['title'][:80]} | {best['published']} | {best['comments'][:100]}\n", flush=True)
        else:
            print(f"Q: {t[:60]}\n   -> NO HIT\n", flush=True)
    except Exception as exc:  # noqa: BLE001
        print(f"Q: {t[:60]} -> ERROR {exc}", flush=True)
    time.sleep(3.2)

Path(__file__).resolve().parent.joinpath("title_lookup.json").write_text(json.dumps(results, indent=1))
