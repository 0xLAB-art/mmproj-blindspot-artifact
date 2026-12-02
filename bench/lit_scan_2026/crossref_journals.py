#!/usr/bin/env python3
"""Pull TIFS and TDSC 2024-2026 records from Crossref by ISSN, keyword-filter."""
import json
import re
import time
import urllib.parse
import urllib.request
from pathlib import Path

OUT = Path(__file__).resolve().parent
BASE = "https://api.crossref.org/works"
UA = "lit-scan/1.0 (mailto:lit-scan@invalid.example)"

JOURNALS = {
    "TIFS": ["1556-6013", "1556-6021"],
    "TDSC": ["1545-5971", "1941-0018"],
}

KW = re.compile(
    r"backdoor|trojan|poison|watermark|fingerprint|provenance|attribution|"
    r"large language model|\bLLM\b|prompt injection|jailbreak|"
    r"\bOCR\b|optical character|document|scene text|text recognition|forgery|tamper|receipt|invoice|"
    r"supply chain|quantiz|model (?:stealing|extraction|integrity|provenance)|"
    r"multimodal|vision.language|agent|adversarial (?:example|attack|perturbation)|hallucination",
    re.I,
)


def fetch(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=90) as r:
        return json.load(r)


def pull(name, issns):
    items = []
    for issn in issns:
        cursor = "*"
        while True:
            params = {
                "filter": f"issn:{issn},from-pub-date:2024-01-01,until-pub-date:2026-12-31",
                "rows": "1000",
                "cursor": cursor,
                "select": "title,DOI,author,published,container-title,volume,page,issue",
            }
            data = fetch(BASE + "?" + urllib.parse.urlencode(params))
            msg = data["message"]
            batch = msg["items"]
            items.extend(batch)
            print(f"{name} issn={issn} got={len(batch)} total={msg['total-results']}", flush=True)
            if not batch or len(items) >= msg["total-results"]:
                break
            cursor = msg["next-cursor"]
            time.sleep(1.5)
        time.sleep(1.5)
    # dedupe by DOI
    seen, ded = set(), []
    for it in items:
        if it["DOI"] in seen:
            continue
        seen.add(it["DOI"])
        ded.append(it)
    with (OUT / f"crossref_{name}.jsonl").open("w") as f:
        for it in ded:
            f.write(json.dumps(it) + "\n")
    hits = [it for it in ded if KW.search(it.get("title", [""])[0] if it.get("title") else "")]
    hits.sort(key=lambda it: (it.get("published", {}).get("date-parts", [[""]])[0][0], ))
    print(f"{name}: {len(ded)} records, {len(hits)} keyword hits", flush=True)
    for it in hits:
        t = (it.get("title") or [""])[0]
        yr = it.get("published", {}).get("date-parts", [[""]])[0]
        au = it.get("author", [])
        first = (au[0].get("family", "") if au else "")
        print(f"  {yr} | {t[:115]} | {first} | {it['DOI']}")


if __name__ == "__main__":
    for name, issns in JOURNALS.items():
        pull(name, issns)
