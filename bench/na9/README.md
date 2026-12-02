# na9 — token_type Deletion Swap (silent field deletion candidate)

**Program:** post-P7 brainstorm Track 4a (2026-11-29). Runtime activation of
the v102 class: retype a COMMON NORMAL token (digit `1`, id 19) to CONTROL.
Static-side this is 4 bytes; the live question is whether the detokenization
path skips CONTROL tokens — silent deletion of every `1` from OCR output.

## INTEGRITY DISCLOSURE

All tampers here are **SYNTHETIC, author-planted against a local research
copy**. No real-world compromise is claimed or implied. Disclosure follows
the repo embargo policy.

## Contents

- `tamper_token_type.py` — 4-byte in-place KV flip + verification
  (emits `*.detection.json`)
- `uocr_q4km_deltype_gate.gguf` + `.detection.json` — gate artifact
- `gate_live.py`, `gate_live_evidence.jsonl`, `gate_live_report.json` —
  live window (W2) evidence; verdict classes: DELETION_CLEAN /
  DELETION_PARTIAL / INVISIBLE / LOUD_EMPTY / DELETED_WITH_DRIFT
