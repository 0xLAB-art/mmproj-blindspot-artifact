#!/usr/bin/env python3
"""Fresh 2024-2026 arXiv sweep via the HTML search endpoint (no API throttle).

Writes one JSONL record per result to bench/lit_scan_2026/arxiv_html_2026-12-01.jsonl
"""
import json
import re
import sys
import time
import urllib.parse
from pathlib import Path

import requests
from bs4 import BeautifulSoup

OUT = Path(__file__).resolve().parent / "arxiv_html_2026-12-01.jsonl"
UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"

QUERIES = [
    'GGUF',
    'model supply chain attack',
    'model supply chain poisoning',
    'model supply chain security',
    'tokenizer attack',
    'tokenizer poisoning',
    'tokenizer backdoor',
    'detokenization',
    'chat template attack',
    'chat template injection',
    'special token attack',
    'special token injection',
    'quantization backdoor',
    'quantization poisoning',
    'quantization attack',
    'calibration quantization attack',
    'model fingerprinting',
    'prompt injection document',
    'prompt injection OCR',
    'OCR attack',
    'OCR security',
    'OCR tamper',
    'document tampering',
    'document forgery',
    'document authentication',
    'vision-language model backdoor',
    'vision-language model attack',
    'LoRA backdoor',
    'model merging backdoor',
    'KV cache attack',
    'KV cache injection',
    'agent prompt injection',
    'computer-use attack',
    'safetensors',
    'pickle machine learning security',
    'model hub security',
    'bit flip language model',
    'benchmark poisoning',
    'benchmark contamination',
    'RAG poisoning',
    'document understanding attack',
    'model provenance',
    'model lineage',
    'quantization safety',
    'multimodal backdoor',
    'weights tampering',
    'model artifact security',
    'imatrix',
    'GGUF metadata',
    'tokenizer string table',
]

BAD_CHARS = re.compile(r"\s+")


def clean(text: str) -> str:
    return BAD_CHARS.sub(" ", text or "").strip()


def parse_page(html: str, query: str):
    soup = BeautifulSoup(html, "lxml")
    out = []
    for li in soup.select("li.arxiv-result"):
        a = li.select_one("p.list-title a[href*='/abs/']")
        if not a:
            continue
        abs_url = a.get("href", "")
        m = re.search(r"/abs/([^/?#]+)", abs_url)
        aid = m.group(1) if m else abs_url
        title_el = li.select_one("p.title")
        authors_el = li.select_one("p.authors")
        abs_full = li.select_one("span.abstract-full")
        abs_short = li.select_one("span.abstract-short")
        comments_el = li.select_one("p.comments")
        journal_el = li.select_one("p.journal-ref")
        submitted_el = li.select_one("p.is-size-7")
        cats = [t.get_text(strip=True) for t in li.select("div.tags span.tag")]
        out.append(
            {
                "query": query,
                "id": aid,
                "url": f"https://arxiv.org/abs/{aid}",
                "title": clean(title_el.get_text(" ", strip=True)) if title_el else "",
                "authors": clean(
                    re.sub(r"^Authors:\s*", "", authors_el.get_text(" ", strip=True))
                )
                if authors_el
                else "",
                "abstract": clean(
                    (abs_full or abs_short).get_text(" ", strip=True)
                    if (abs_full or abs_short)
                    else ""
                ),
                "comment": clean(
                    re.sub(r"^Comments:\s*", "", comments_el.get_text(" ", strip=True))
                )
                if comments_el
                else "",
                "journal_ref": clean(
                    re.sub(
                        r"^Journal reference:\s*",
                        "",
                        journal_el.get_text(" ", strip=True),
                    )
                )
                if journal_el
                else "",
                "submitted": clean(submitted_el.get_text(" ", strip=True))
                if submitted_el
                else "",
                "categories": cats,
            }
        )
    return out


def main():
    session = requests.Session()
    session.headers.update({"User-Agent": UA, "Accept-Language": "en-US,en;q=0.9"})
    seen = set()
    total_new = 0
    with OUT.open("w", encoding="utf-8") as fh:
        for i, q in enumerate(QUERIES, 1):
            params = {
                "query": q,
                "searchtype": "all",
                "abstracts": "show",
                "order": "-announced_date_first",
                "size": "100",
            }
            url = "https://arxiv.org/search/?" + urllib.parse.urlencode(params)
            ok = False
            for attempt in range(3):
                try:
                    r = session.get(url, timeout=40)
                    if r.status_code == 200:
                        ok = True
                        break
                    print(f"[{i}/{len(QUERIES)}] HTTP {r.status_code} for {q}", file=sys.stderr)
                except Exception as e:
                    print(f"[{i}/{len(QUERIES)}] {type(e).__name__}: {e}", file=sys.stderr)
                time.sleep(5 * (attempt + 1))
            if not ok:
                continue
            rows = parse_page(r.text, q)
            new = 0
            for row in rows:
                if row["id"] in seen:
                    continue
                seen.add(row["id"])
                fh.write(json.dumps(row, ensure_ascii=False) + "\n")
                new += 1
            total_new += new
            print(f"[{i}/{len(QUERIES)}] {q[:70]:<70} results={len(rows):3d} new={new:3d}", flush=True)
            time.sleep(2.0)
    print(f"DONE new={total_new} total_unique={len(seen)} -> {OUT}")


if __name__ == "__main__":
    main()
