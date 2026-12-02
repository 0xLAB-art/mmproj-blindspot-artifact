<div align="center">

# 🧾 The Clean-Weight Illusion

### Artifact-Time Tampering in Quantized OCR — complete research artifact

**Double-blind review copy — author identities omitted**

IEEE Transactions on Information Forensics and Security (submission, 2026)

[![License](https://img.shields.io/badge/license-Apache_2.0-green.svg)](LICENSE)
[![Evidence](https://img.shields.io/badge/evidence-6%2C505_rows-brightgreen)](#evidence)

</div>

---

## What this is

This repository is the frozen companion artifact for the paper
**“The Clean-Weight Illusion: Artifact-Time Tampering in Quantized OCR.”**
It contains the experiment drivers, the raw result/evidence files, and the
generated tables and figures.

Author names, affiliations, e-mail addresses, ORCIDs, and identifying repository
links are omitted from this copy for double-blind review. File paths and user
names inside archived logs were normalized to generic values (`/workspace/...`,
`/home/user`); no measurement, hash, or numeric result was changed.

The paper's thesis: an OCR benchmark score reads as a property of the model,
but it is a property of the evaluation contract — and the contract is not the
artifact that decides the output. Weight-side integrity checks can all pass
while the detokenizer, projector, metadata, adapter, or calibration file decides
what the deployment emits.

Everything quantitative in the paper is machine-generated from files in this
repository. `RESULTS_V2.md` gives a per-claim evidence path;
`CLAIMS_EVIDENCE_MAP.md` maps the paper's headline claims to the exact files.

## At a glance

| | |
|---|---|
| **Paper** | 13 pages, 104 references |
| **Primary artifact** | Unlimited-OCR (deepseek2-ocr architecture), Q4\_K\_M + F16 `mmproj` |
| **Runtime** | llama.cpp fork builds 8664–8665 over base `95cc5665`; CPU inference, temperature 0 |
| **Replications** | DeepSeek-OCR Q8\_0, Qwen2-VL-2B, Qwen2.5-VL-3B, gemma-3-4b (Q4\_K\_M); primary artifact at Q5\_K\_M and Q8\_0 |
| **Behavioral campaign** | 6,505 evidence rows |
| **New-attack program** | na1–na9: detokenization rewriting, deletion swap, poisoned imatrix, remote fingerprinting, agentic harm |
| **Deposit** | 866 files, ~133 MB, SHA-256 manifest |

## Repository map

```
.
├── bench/
│   ├── paper/                  table/figure generator + generated assets
│   │   ├── gen_all_assets.py   regenerates 7 tables + 4 figures from evidence
│   │   ├── tables/             LaTeX tables used by the paper
│   │   └── figures/            data figures used by the paper
│   ├── na1 … na9/              paper experiments (A1, mmproj, template, labels,
│   │                           imatrix, fingerprinting, deletion, agentic harm)
│   ├── stats/                  cross-architecture replication + statistics
│   ├── v*/                     behavioral campaign generations (v1 … v107)
│   ├── na5/master_recheck_2026-12-01/   upstream regression evidence (#33477)
│   ├── pins/                   manifest/pin protocol artifacts
│   ├── DISCLOSURE/             embargo letter, POC summary (redacted)
│   └── detect.py, unified_tamper.py     detection and tamper harness
├── docs/                       threat model, manifest format, disclosure plan
├── RESULTS.md                  earlier (August 2026) evidence record
├── RESULTS_V2.md               paper-era evidence record (per-claim paths)
├── RESEARCH_PLAN_V2.md         pre-registration-style plan for the V2 program
├── CLAIMS_EVIDENCE_MAP.md      paper claim → evidence file
├── MANIFEST.sha256             SHA-256 of every file in this deposit
└── verify.sh                   verifies the manifest
```

## Quick start

```bash
git clone <this repository>
cd mmproj-blindspot-artifact
./verify.sh                     # every file against MANIFEST.sha256
```

### Tables and figures

`bench/paper/gen_all_assets.py` regenerates all seven LaTeX tables and all four
data figures directly from the evidence files, and fails loudly if an input is
missing:

```bash
python3 bench/paper/gen_all_assets.py    # needs matplotlib; no weights needed
```

The script resolves the repository root from its own location, so it works from
any checkout.

### Experiments

Experiment drivers live next to their evidence in `bench/na*/` and `bench/v*/`.
They were run from the authors' lab checkout and several still contain absolute
paths from that environment (normalized here to `/workspace/...`); the frozen
result files are authoritative, and the drivers document the exact
tamper/measurement procedure. Full regeneration of live evidence requires:

- the vendor model pair (Unlimited-OCR Q4\_K\_M + F16 `mmproj`) and the four
  replication artifacts;
- a llama.cpp build of the fork line (builds 8664–8665, base `95cc5665`) — the
  upstream `master`/`v1.1.0` builds reproduce the documented regression
  (llama.cpp issue **#33477**) and are unusable as a clean baseline;
- CPU inference (`-ngl 0`), temperature 0.

## Evidence

- `RESULTS_V2.md` — the paper-era evidence record. Every row names the file it
  came from.
- `CLAIMS_EVIDENCE_MAP.md` — headline claim → paper location → evidence path.
- `bench/na5/master_recheck_2026-12-01/EVIDENCE.md` — the upstream regression
  localization (master `945245276`: 908 prompt tokens / 1 output token vs fork
  build 8664: 277 tokens / 478 characters), filed upstream as
  **ggml-org/llama.cpp issue #33477**.
- `bench/measure/census_snapshot.json` — the Hugging Face distribution census.

## What is not included

- **Model weights and tampered GGUF artifacts.** They are 95.5 GB and exceed
  GitHub's limits. More importantly, the paper's ethics statement commits to
  withholding tampered artifacts from the public release; they are retained for
  review and available to reviewers on request.
- **Download caches, `__pycache__`, old drafts, and LaTeX auxiliary files.**
- **Identifying repository history.** This deposit was rebuilt with a single
  anonymous commit; no named commit is retained.

No published artifact is claimed compromised. All tampered artifacts were
created by the authors' scripts on local copies and were never distributed.
Third-party OCR endpoints were never probed; remote-fingerprinting experiments
ran only on servers the authors operate.

## Provenance

- Each evidence file records model/projector SHA-256, port, temperature, and
  timestamp where applicable.
- `MANIFEST.sha256` pins every file in this deposit; `verify.sh` checks it.
- Artifact regenerated tables/figures verified from this checkout.
- Log paths and OS user names were normalized for anonymity; content is
  otherwise byte-frozen.

## Citation

If you use this artifact, cite the paper. Machine-readable metadata is in
[`CITATION.cff`](CITATION.cff).

```bibtex
@misc{anonymous2026ocrartifact,
  author       = {Anonymous},
  title        = {The Clean-Weight Illusion: Artifact-Time Tampering in Quantized OCR},
  year         = {2026},
  howpublished = {Anonymized research artifact},
  note         = {Double-blind review submission}
}
```

## License

Apache License 2.0 — see [`LICENSE`](LICENSE).
