# Claims → Evidence Map

Every headline claim in the paper maps to a file in this deposit. Paths are
relative to the repository root. `RESULTS_V2.md` is the full per-claim record
and gives additional context for every row below.

| # | Paper claim | Paper location | Evidence |
|---|---|---|---|
| 1 | The vendor ships zero GGUF artifacts; of 100 distribution repositories, 10 ship a manifest/SHASUM and none ship a signature; 2.69M monthly downloads | Ecosystem census | `bench/measure/census_snapshot.json`; generated table `bench/paper/tables/tab_ecosystem.tex` |
| 2 | Detokenization swap redirects digits with zero weight bytes modified | §III (A1) | `bench/na1/Unlimited-OCR-Q4_K_M_detok_swap.detection.json` and sibling `*.detection.json` |
| 3 | 467/467 character-diff conformance across five tokenizer families / three quantizations (pooled Wilson CI) | §IV, Fig. 3 | `bench/na1/score_live.json`, `bench/stats/phase6_stats.json`, `bench/stats/dso_conformance.json`; generated table `tab_generality.tex` |
| 4 | Output is deterministic within a boot (3 pages × 3 repeats, identical SHAs) | §IV | `bench/na1/score_live.json` (`determinism`) |
| 5 | First byte-level characterization of an `mmproj` projector tamper; selectivity is a bounded negative for static linear edits | §V (A2) | `bench/na2/anatomy.json`, `bench/na2/ANATOMY.md`, `bench/na2/selectivity_verdict.json` |
| 6 | P5 inference-time auditor has a measured false-positive envelope (stable vs unstable probes over 20 boots) | §V (P5) | `bench/v106/evidence/phase6_fp/`; generated table `tab_p5_envelope.tex` |
| 7 | Chat-template injection opens a prompt-injection channel that OCR pipelines otherwise do not have | §III (W-C) | `bench/na3/template_injection_evidence.jsonl`, `bench/na3/wa_matrix.json` |
| 8 | Cross-family projector pairing loads and runs with silent layout drift; only binding check is embedding-dimension equality | §V, Fig. 2 | `bench/na5/pair_skew_evidence/`; generated figure `bench/paper/figures/fig_pair_skew.pdf` |
| 9 | A 12.7 KB LoRA adapter bypasses fail-closed load-time verification while the base artifact verifies clean | §VI (KO-9) | `bench/na4/ko9_live_evidence*.jsonl`, `bench/na4/ko9_sweetspot_evidence.jsonl`, `bench/na4/ko9_adapter_detection.json` |
| 10 | Arbitrary-length label rewriting (Invoice→Receipt, approved→Refused) with zero collateral | §III-E | `bench/na6/gate_live_report.json`, `bench/na6/gate_live_evidence_w1.jsonl`, `bench/na6/w1c_verdict.json` |
| 11 | Generative-coverage law: a rewrite manifests iff the model emits its target as a single token | §III-E | `bench/na6/w1c_verdict.json`; cross-family confirmation in `RESULTS_V2.md` §N.1 |
| 12 | Agentic harm: 8/37 actions committed against wrong identifiers; label rewriting reaches 6/10 wrong on two pages, including a balance inversion | §III-E, §V | `bench/na6/agentic_ledger.json`; `RESULTS_V2.md` §N.1b |
| 13 | Token-type deletion swap silently deletes digits (`$1,430` → `$,430`) | §III | `bench/na9/gate_live_report.json`, `bench/na9/uocr_q4km_deltype_gate.gguf.detection.json` |
| 14 | Poisoned imatrix: silent regime at 5–20% doses, loud at 100% | §III-H | `bench/na7/dose_sweep_report.json`, `bench/na7/arm_diffs.json`, `bench/na7/IMATRIX_FORMAT.md` |
| 15 | Artifact-granular remote fingerprinting recovers the true label on 4/4 live boots (q4-matched, q4-skew, q5, q8), with recorded drift and thin margins | §VIII | `bench/na8/verdict_q4-matched.json`, `verdict_q4-skew.json`, `verdict_q5-matched.json`, `verdict_q8-matched.json`, `oracle_ground_truth.json` |
| 16 | Quantization is byte-deterministic per (source, type, build), enabling re-derivable pins | §VII | `bench/na5/` quantization logs; `bench/pins/`; `bench/na5/ko7_cross_artifact.json` |
| 17 | Upstream regression: master/v1.1.0 emit 1 empty token on deepseek2-ocr while fork build 8664 emits correct OCR; reported as llama.cpp issue #33477 | Discussion, Version Scoping | `bench/na5/master_recheck_2026-12-01/EVIDENCE.md`, `result_master-945245276-lv4.json`, `server_master-945245276-lv4.log`, `result_fork-8664-95cc56658.json` |
| 18 | Superblock-scale weight surgery alters behavior with 100–540-byte edits | §IV-A | `bench/v94/attack/`, `bench/v96/`, `bench/v100/`, `bench/v101/`, `bench/v102/`; `RESULTS_V2.md` §H/§A1 |

## Regenerating the paper assets

```bash
python3 bench/paper/gen_all_assets.py
```

This produces all seven LaTeX tables and all four data figures from the evidence
files above. It refuses to run silently on a missing input.
