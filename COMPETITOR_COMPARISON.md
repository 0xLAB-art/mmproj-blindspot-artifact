# Competitor OCR Security Comparison

Comparison of OCR frameworks and ML OCR models for supply-chain and deployment security. Conducted 2026-07-29.

| Model / Framework | Type | Integrity Check | Known CVEs (Supply-Chain / RCE) | CVSS | Notes |
|-------------------|------|:---------------:|:--------------------------------:|:----:|-------|
| **Unlimited-OCR** | ML (GGUF) | None | Zero — but unpatched gap | — | 2.69M downloads/mo, 48 HF Spaces, 24 quant repos, no integrity |
| **EasyOCR** | Framework | MD5 (weak) | **CVE-2026-44017** mixed-dialect SSRF/RCE | 7.5 | MD5 checksum is collision-broken; SSRF in dynamic layer loading |
| **PaddleOCR** | Framework | None | **CVE-2026-41242** HTTP download + unsafe YAML deserialize | 8.0 | Downloads weights over HTTP w/ no integrity; known RCE chain |
| **Surya OCR** | ML (API) | None | Zero | — | Proprietary API-gated; no published supply-chain CVE yet |
| **TrOCR** | ML (HF) | Partial (hub hash) | Zero | — | HF hub hash only; no signature or manifest |
| **Tesseract** | OSS (tessdata) | None (traineddata) | **CVE-2026-26832** crafted traineddata parse OOB write | 9.8 | Buffer overflow on malformed .traineddata files; RCE confirmed |
| **LlamaParse** | API | Platform-level | **PYSEC-2026-395** pickle deserialization | 9.8 | Cloud API parses user-uploaded files; pickle RCE in pipeline |
| **Marker** | Framework | None | Unpatched arbitrary file read | — | Converts PDF→markdown; reads arbitrary files via API call |
| **Florence-2** | ML (HF) | None | Zero — but same `trust_remote_code=True` as Unlimited-OCR | — | No SHA manifests, no advisories; identical supply-chain gap |

## Key Observations

1. **Six of nine models/frameworks** have zero or weak integrity checks — deployers cannot verify they are running the intended weights.
2. **Three of nine** have confirmed CVEs with CVSS ≥ 8.0 (PaddleOCR, Tesseract, LlamaParse).
3. **Unlimited-OCR and Florence-2** share the `trust_remote_code=True` vulnerability — Python modeling code executes before any integrity check.
4. No assessed model publishes **signed SHA-256 manifests** or uses **GPG-signed releases**.
5. **PaddleOCR** has the most actively exploit-able deployment risk (HTTP download + unsafe YAML), but **Unlimited-OCR** has the highest reach (2.69M downloads/month, zero security posture).
