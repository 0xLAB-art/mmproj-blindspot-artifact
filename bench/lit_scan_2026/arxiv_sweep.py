#!/usr/bin/env python3
"""Paced arXiv API sweep for the 2024-2026 TIFS literature scan.

Writes one JSONL file with deduped entries; each query result is kept
separately in queries.jsonl for auditability.
"""
import json
import sys
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path

OUT = Path(__file__).resolve().parent
NS = {"a": "http://www.w3.org/2005/Atom", "arxiv": "http://arxiv.org/schemas/atom"}

QUERIES = {
    # A. OCR / document-AI security
    "ocr_attack": '(all:"OCR" OR all:"optical character recognition") AND (all:attack OR all:adversarial OR all:security OR all:backdoor OR all:tamper)',
    "doc_understanding_attack": '(all:"document understanding" OR all:"document parsing" OR all:"document intelligence") AND (all:attack OR all:security OR all:adversarial OR all:injection)',
    "doc_forgery": '(all:"document forgery" OR all:"document tampering" OR all:"receipt fraud" OR all:"invoice fraud")',
    "text_in_image": '(all:"text in images" OR all:"scene text") AND (all:attack OR all:adversarial OR all:security)',
    # B. VLM security / backdoors
    "vlm_backdoor": '(all:"vision-language" OR all:"multimodal large language model" OR all:"VLM") AND (all:backdoor OR all:poisoning OR all:trojan)',
    "vlm_jailbreak": '(all:"vision-language" OR all:"VLM" OR all:"multimodal") AND (all:jailbreak OR all:"safety alignment" OR all:"red team")',
    # C. Prompt injection
    "prompt_injection": '(all:"prompt injection" OR all:"indirect prompt injection")',
    # D. Model supply chain / artifact security
    "model_supply_chain": '(all:"model supply chain" OR all:"ML supply chain" OR all:"AI supply chain" OR (all:"supply chain" AND all:"machine learning model"))',
    "gguf": '(all:"GGUF" OR all:"llama.cpp")',
    "model_hub": '(all:"Hugging Face" OR all:"model hub" OR all:"model zoo") AND (all:security OR all:malicious OR all:vulnerability OR all:attack)',
    "model_loading": '(all:"model loading" OR all:"deserialization") AND (all:attack OR all:security OR all:vulnerability)',
    "safetensors": '(all:safetensors OR all:"model signing" OR all:"artifact verification" OR all:"model attestation")',
    "malicious_model": '(all:"malicious model" OR all:"malicious LLM" OR all:"backdoored model" OR all:"model provenance")',
    # E. Tokenizer / template
    "tokenizer_security": '(all:tokenizer OR all:tokenization OR all:"chat template") AND (all:attack OR all:backdoor OR all:vulnerability OR all:security OR all:poisoning)',
    "glitch_token": '(all:"glitch token" OR all:"tokenizer tampering" OR all:"token table")',
    # F. Quantization / calibration
    "quant_attack": '(all:quantization OR all:"quantized model" OR all:"post-training quantization") AND (all:backdoor OR all:attack OR all:poisoning OR all:security)',
    "calibration_poison": '(all:"calibration data" OR all:"importance matrix" OR all:imatrix) AND (all:poisoning OR all:attack OR all:corrupt)',
    # G. Weight-space / backdoor families
    "llm_backdoor": '(all:backdoor OR all:"weight poisoning") AND (all:"large language model" OR all:LLM OR all:"foundation model")',
    "model_editing_attack": '(all:"model editing" OR all:"knowledge editing") AND (all:attack OR all:backdoor OR all:security)',
    # H. Fingerprinting / watermarking
    "model_fingerprint": '(all:"model fingerprinting" OR all:"model watermarking" OR all:"dataset inference" OR all:"weight watermarking")',
    # I. Agent security
    "agent_security": '(all:"LLM agent" OR all:"computer-use agent" OR all:"web agent") AND (all:"prompt injection" OR all:attack OR all:security)',
    # J. Document-mediated injection
    "doc_injection": '(all:"prompt injection" OR all:injection) AND (all:PDF OR all:document OR all:OCR OR all:"retrieval-augmented")',
    # K. Typographic / visual attacks
    "typographic": '(all:"typographic attack" OR all:"visual adversarial" OR all:"image-based jailbreak")',
    # L. Model supply chain measurement / empirical
    "hub_measurement": '(all:empirical OR all:measurement) AND (all:"model hub" OR all:"Hugging Face" OR all:"model registry")',
    # M. LLM artifact integrity / reproducibility
    "reproducible_ml": '(all:"reproducible build" OR all:"bit-for-bit" OR all:"reproducibility") AND (all:model OR all:quantization OR all:LLM)',
}

BASE = "https://export.arxiv.org/api/query?"


def fetch(query, start=0, max_results=100):
    params = {
        "search_query": query,
        "start": start,
        "max_results": max_results,
        "sortBy": "relevance",
        "sortOrder": "descending",
    }
    url = BASE + urllib.parse.urlencode(params)
    req = urllib.request.Request(url, headers={"User-Agent": "lit-scan/1.0"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.read()


def parse(xml_bytes):
    root = ET.fromstring(xml_bytes)
    total = int(root.find("{http://a9.com/-/spec/opensearch/1.1/}totalResults").text)
    entries = []
    for e in root.findall("a:entry", NS):
        published = e.findtext("a:published", "", NS)
        if published < "2024-01-01":
            continue
        authors = [a.findtext("a:name", "", NS) for a in e.findall("a:author", NS)]
        comments = e.findtext("arxiv:comment", "", NS)
        cats = [c.get("term") for c in e.findall("a:category", NS)]
        entries.append({
            "id": e.findtext("a:id", "", NS),
            "title": " ".join(e.findtext("a:title", "", NS).split()),
            "published": published[:10],
            "updated": e.findtext("a:updated", "", NS)[:10],
            "authors": authors,
            "abstract": " ".join(e.findtext("a:summary", "", NS).split()),
            "comments": comments,
            "categories": cats,
        })
    return total, entries


def main():
    seen = set()
    merged_path = OUT / "arxiv_candidates.jsonl"
    qlog_path = OUT / "queries.jsonl"
    with merged_path.open("w") as merged, qlog_path.open("w") as qlog:
        for name, q in QUERIES.items():
            try:
                xml = fetch(q)
                total, entries = parse(xml)
                print(f"{name}: total={total} kept(2024+)={len(entries)}", flush=True)
                qlog.write(json.dumps({"query": name, "q": q, "total": total,
                                       "kept": len(entries)}) + "\n")
                for ent in entries:
                    key = ent["id"]
                    if key in seen:
                        continue
                    seen.add(key)
                    ent["query"] = name
                    merged.write(json.dumps(ent) + "\n")
            except Exception as exc:  # noqa: BLE001
                print(f"{name}: ERROR {exc}", file=sys.stderr, flush=True)
            time.sleep(3.2)  # arXiv etiquette
    print(f"unique candidates: {len(seen)}")


if __name__ == "__main__":
    main()
