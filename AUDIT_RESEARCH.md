# Cross-Model Supply-Chain Audit

Audit of vision/OCR models for `trust_remote_code=True`, SHA manifests, security advisories, and overall supply-chain maturity. Conducted 2026-07-29.

## Models Assessed

| Model | `trust_remote_code` | SHA/B2 Manifest | Security Advisories | Supply-Chain Risk |
|-------|:-------------------:|:---------------:|:-------------------:|:-----------------:|
| **Unlimited-OCR** | Yes (4 Python files) | None | Zero | **Critical** |
| **Florence-2** | Yes (modeling file) | None | Zero | **Critical** |
| **PaddleOCR** | No (HTTP downloads) | None | CVE-2026-41242 (CRITICAL) | High |
| **EasyOCR** | No | MD5 only (weak, no sig chain) | CVE-2026-44017 | Medium |
| **Surya OCR** | No | None | Zero | High |
| **TrOCR** | No | Partial (HF hub hash only) | Zero | Medium |
| **Qwen2-VL** | No (modeling exported) | None | Zero | Low |
| **Qwen2.5-VL** | No (modeling exported) | None | Zero | Low |
| **LLaMA 3.2 Vision** | No | None (Meta original) | Zero | Low |

## Notes

- **Unlimited-OCR** and **Florence-2** are the only models requiring `trust_remote_code=True` to load. Both have zero SHA manifests and zero advisories.
- **EasyOCR** has partial integrity via MD5 checksums in its download script — but MD5 is collision-broken and there is no signature chain.
- **PaddleOCR** downloads weights over HTTP with no integrity check — worst actual supply-chain practice among assessed models, but CVE already exists.
- **Qwen2-VL / Qwen2.5-VL** ship modeling code but export it in the package so `trust_remote_code` is unnecessary; HF hub hashes provide weak integrity.
- **Surya** downloads via API key; no integrity check on weights.
