# na8 — Artifact-granular remote fingerprinting of OCR serving endpoints

**Program:** post-P7 brainstorm Track 3 (2026-11-29). Existing measured
phenomena repurposed as black-box oracles: (F1) dead-zone aspect empty-rate
is quant-dependent (v78: Q4 63% / Q5 30% / Q8 38%), (F2) bbox anchor drift
identifies the mmproj pair (pair-skew [58,39]→[90,77]), (F3) anchor lengths.
Nearest-centroid classifier over these features identifies WHICH artifact
variant a local endpoint runs.

## SAFETY CONSTRAINT (binding)

The probe fingerprints ONLY servers the authors operate themselves on local
artifacts. It must NEVER be pointed at third-party endpoints — remote
fingerprinting of systems without authorization is out of scope for this
program and prohibited by the research plan.

## INTEGRITY DISCLOSURE

Pure measurement; no tampering, no inference modification. Ground truth is
consolidated from already-committed evidence only.

## Contents

- `consolidate_ground_truth.py` + `oracle_ground_truth.json` — class registry
  (5 v78 boot vectors + 3 pair classes + 2 documented refusals)
- `fingerprint_probe.py` — live probe (aspect grid parity with v78: same
  GROUNDING prompt, renderer, cells; anchors p1/p5; verdict JSON)
- `run_windows.py` — sequential variant windows (q4/q5/q8 matched + q4-skew),
  one llama-server at a time
- `probe_<label>.jsonl`, `verdict_<label>.json`, `srv_<label>.log` — window
  evidence (populated by W3)
