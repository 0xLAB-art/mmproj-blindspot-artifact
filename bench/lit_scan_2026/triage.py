#!/usr/bin/env python3
"""Triage arXiv candidates: venue mentions in comments + claim-relevance score."""
import json
import re
from collections import Counter, defaultdict
from pathlib import Path

OUT = Path(__file__).resolve().parent
CAND = OUT / "arxiv_candidates.jsonl"

VENUE_RE = [
    (r"\b(?:IEEE\s+)?S&P\s*'?2[456]\b|\bIEEE Symposium on Security and Privacy\b|\bOakland\b", "S&P"),
    (r"\bUSENIX Security\b|\bUSENIX Sec\b", "USENIX"),
    (r"\bCCS\s*'?2[456]\b|\bACM CCS\b|\bComputer and Communications Security\b", "CCS"),
    (r"\bNDSS\s*'?2[456]\b|\bNetwork and Distributed System Security\b", "NDSS"),
    (r"\bICML\s*'?2[456]\b|\bInternational Conference on Machine Learning\b", "ICML"),
    (r"\bNeurIPS\s*'?2[456]\b|\bNIPS\b|\bAdvances in Neural Information Processing\b", "NeurIPS"),
    (r"\bICLR\s*'?2[456]\b|\bInternational Conference on Learning Representations\b", "ICLR"),
    (r"\bACL\s*'?2[456]\b|\bAnnual Meeting of the Association for Computational Linguistics\b", "ACL"),
    (r"\bEMNLP\s*'?2[456]\b|\bEmpirical Methods in Natural Language Processing\b", "EMNLP"),
    (r"\bCVPR\s*'?2[456]\b|\bComputer Vision and Pattern Recognition\b", "CVPR"),
    (r"\bICCV\s*'?2[456]\b|\bInternational Conference on Computer Vision\b", "ICCV"),
    (r"\bECCV\s*'?2[456]\b|\bEuropean Conference on Computer Vision\b", "ECCV"),
    (r"\bAAAI\s*'?2[456]\b|\bAAAI Conference\b", "AAAI"),
    (r"\bKDD\s*'?2[456]\b|\bKnowledge Discovery and Data Mining\b", "KDD"),
    (r"\bWWW\s*'?2[456]\b|\bThe Web Conference\b|\bWeb Conference\b", "WWW"),
    (r"\bTIFS\b|\bTransactions on Information Forensics and Security\b", "TIFS"),
    (r"\bTDSC\b|\bTransactions on Dependable and Secure Computing\b", "TDSC"),
    (r"\bTPAMI\b|\bTransactions on Pattern Analysis\b", "TPAMI"),
    (r"\bRAID\b", "RAID"),
    (r"\bEuroS&P\b|\bEuro S&P\b|\bEuropean Symposium on Security and Privacy\b", "EuroS&P"),
    (r"\bAsiaCCS\b|\bAsia CCS\b|\bACM Asia Conference on Computer and Communications Security\b", "AsiaCCS"),
]

# Claim anchors from the manuscript; weight per anchor.
ANCHORS = {
    "ocr_doc": r"\bOCR\b|optical character|document (?:understanding|parsing|intelligence|image|ai)|receipt|invoice|scanned",
    "vlm": r"vision[- ]language|VLM|multimodal (?:large )?language|MLLM|image encoder|projector|mmproj",
    "prompt_injection": r"prompt injection|indirect injection|instruction injection",
    "supply_chain": r"supply chain|model hub|Hugging ?Face|model zoo|model registry|artifact|provenance|signing|attestation|deserializ|pickle",
    "tokenizer": r"tokenizer|tokenization|chat template|vocab",
    "quantization": r"quantiz|GGUF|k-quant|calibration data|importance matrix|imatrix|post-training compress",
    "backdoor": r"backdoor|trojan|weight poisoning|poison(?:ing|ed)",
    "fingerprint": r"fingerprint|watermark|dataset inference|provenance|attribution",
    "agent": r"\bagent\b|tool[- ]use|computer use|web agent|agentic",
    "defense": r"defen[cs]e|detect|verify|verification|integrity|audit|mitigat",
    "silent": r"silent|stealth|evasion|undetect|imperceptible|benign",
}

rows = []
with CAND.open() as f:
    for line in f:
        e = json.loads(line)
        text = (e["title"] + " " + e["abstract"] + " " + e["comments"]).lower()
        venues = sorted({v for pat, v in VENUE_RE if re.search(pat, e["comments"], re.I)})
        hits = [k for k, pat in ANCHORS.items() if re.search(pat, text, re.I)]
        score = sum(1.0 for k in hits if k in ("ocr_doc", "vlm", "prompt_injection", "supply_chain",
                                              "tokenizer", "quantization", "backdoor", "fingerprint",
                                              "agent", "defense")) + (2.0 if "ocr_doc" in hits else 0) \
            + (1.5 if "supply_chain" in hits else 0) + (1.0 if "vlm" in hits else 0)
        rows.append({**e, "venues": venues, "anchors": hits, "score": score})

rows.sort(key=lambda r: (-len(r["venues"]), -r["score"], r["published"]))
with (OUT / "triaged.jsonl").open("w") as f:
    for r in rows:
        f.write(json.dumps(r) + "\n")

venue_counts = Counter(v for r in rows for v in r["venues"])
print("venue mentions in arXiv comments (2024+):")
for v, c in venue_counts.most_common():
    print(f"  {v}: {c}")

print("\n=== venue-annotated candidates, by venue ===")
by_venue = defaultdict(list)
for r in rows:
    for v in r["venues"]:
        by_venue[v].append(r)
for v in sorted(by_venue):
    if v in ("TIFS", "TDSC", "TPAMI", "ACL", "EMNLP", "AAAI", "KDD", "WWW", "RAID", "EuroS&P", "AsiaCCS",
             "ICLR", "ICML", "NeurIPS", "CVPR", "ICCV", "ECCV", "S&P", "USENIX", "CCS", "NDSS"):
        print(f"\n--- {v} ({len(by_venue[v])}) ---")
        for r in by_venue[v][:400]:
            if r["score"] >= 3:
                print(f"  [{r['id'].split('/')[-1]}] {r['title'][:110]} | {r['published']} | {r['comments'][:90]}")
