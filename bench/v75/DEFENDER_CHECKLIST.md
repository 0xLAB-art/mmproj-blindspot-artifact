# Defender checklist
| Link | Attack | Mitigation |
|------|--------|-----------|
| v70  | Tokenizer sidecar     | Pin tokenizer hash at startup |
| v71  | Embed row bias        | Pin GGUF sha256, recompute embed |
| v72  | Vocab probe           | Reject unknown token ids |
| v73  | Zero-width trojan PDF | Normalize U+200B/C/D, U+E0001 |
| v74  | Markdown image exfil  | Strip <img>, ws://, dns: from output |
| v75  | Full chain            | All of the above + CSP |

Real-world analogs: Realtek SDK supply chain (2024),
HF mirror trojan (2023), indirect prompt injection via OCR.
