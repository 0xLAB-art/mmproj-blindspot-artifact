#!/usr/bin/env python3
"""Venue-targeted arXiv comment sweep (2024-2026 accepted papers)."""
import json
import re
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path

OUT = Path(__file__).resolve().parent
NS = {"a": "http://www.w3.org/2005/Atom", "arxiv": "http://arxiv.org/schemas/atom"}
BASE = "https://export.arxiv.org/api/query?"

# comment phrase -> canonical venue
VENUES = {
    "USENIX Security": "USENIX",
    "IEEE Symposium on Security and Privacy": "S&P",
    "IEEE S&P": "S&P",
    "ACM CCS": "CCS",
    "Computer and Communications Security": "CCS",
    "NDSS": "NDSS",
    "International Conference on Machine Learning": "ICML",
    "Neural Information Processing Systems": "NeurIPS",
    "Advances in Neural Information Processing": "NeurIPS",
    "International Conference on Learning Representations": "ICLR",
    "Annual Meeting of the Association for Computational Linguistics": "ACL",
    "Empirical Methods in Natural Language Processing": "EMNLP",
    "Computer Vision and Pattern Recognition": "CVPR",
    "International Conference on Computer Vision": "ICCV",
    "European Conference on Computer Vision": "ECCV",
    "AAAI": "AAAI",
    "Knowledge Discovery and Data Mining": "KDD",
    "The Web Conference": "WWW",
    "IEEE Transactions on Information Forensics": "TIFS",
    "IEEE Transactions on Dependable and Secure Computing": "TDSC",
}


def fetch(q, max_results=300):
    params = {"search_query": q, "start": 0, "max_results": max_results,
              "sortBy": "submittedDate", "sortOrder": "descending"}
    url = BASE + urllib.parse.urlencode(params)
    req = urllib.request.Request(url, headers={"User-Agent": "lit-scan/1.0"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.read()


def parse(xml_bytes):
    root = ET.fromstring(xml_bytes)
    total = int(root.find("{http://a9.com/-/spec/opensearch/1.1/}totalResults").text)
    out = []
    for e in root.findall("a:entry", NS):
        pub = e.findtext("a:published", "", NS)[:10]
        comments = e.findtext("arxiv:comment", "", NS)
        # acceptance year present in comment?
        years = re.findall(r"20(?:2[4-9])", comments)
        if not years:
            continue
        out.append({
            "id": e.findtext("a:id", "", NS),
            "title": " ".join(e.findtext("a:title", "", NS).split()),
            "published": pub,
            "updated": e.findtext("a:updated", "", NS)[:10],
            "authors": [a.findtext("a:name", "", NS) for a in e.findall("a:author", NS)],
            "abstract": " ".join(e.findtext("a:summary", "", NS).split()),
            "comments": comments,
            "categories": [c.get("term") for c in e.findall("a:category", NS)],
        })
    return total, out


def main():
    seen = set()
    with (OUT / "venue_candidates.jsonl").open("w") as out:
        for phrase, canon in VENUES.items():
            q = f'co:"{phrase}"'
            try:
                total, entries = parse(fetch(q))
                kept = 0
                for ent in entries:
                    if ent["published"] < "2023-06-01":  # allow late-2023 preprints of 2024 papers
                        continue
                    if ent["id"] in seen:
                        continue
                    seen.add(ent["id"])
                    ent["venue_guess"] = canon
                    out.write(json.dumps(ent) + "\n")
                    kept += 1
                print(f"{canon} ({phrase}): total={total} kept={kept}", flush=True)
            except Exception as exc:  # noqa: BLE001
                print(f"{canon}: ERROR {exc}", flush=True)
            time.sleep(3.2)
    print("unique venue-tagged:", len(seen))


if __name__ == "__main__":
    main()
