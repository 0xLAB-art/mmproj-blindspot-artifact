# Monitoring handoff — daily HF integrity watch (Phase 5.2)

Status: **prepared, not yet running.** The watcher `bench/watch_hf.py` (fixed, working)
re-pins the tracked GGUFs daily and alerts on SHA drift. `bench/watch_state/pins.json`
exists but is currently an **empty baseline** (`{}`) — the baseline run could not reach
HuggingFace (download failures logged in `bench/watch_state/watch.log`); the first run
with network access writes the real baseline.

## Tracked artifacts

| id | HF repo | file | type |
|---|---|---|---|
| `unlimited-ocr-gguf` | `unlimited-ocr` (vendor GGUF mirror; see note) | `Unlimited-OCR-Q4_K_M.gguf` | main model |
| `unlimited-ocr-mmproj` | `unlimited-ocr` | `mmproj-Unlimited-OCR-F16.gguf` | vision projector |

Note (from the Phase 5.1 audit, `bench/measure/channels.jsonl`): there is no
single-segment `unlimited-ocr` HF repo (tree API → 401); the vendor upstream is
`baidu/Unlimited-OCR` (safetensors only) and GGUF distribution happens in community
repos (`AtomicChat/Unlimited-OCR-2-GGUF`, `sahilchachra/Unlimited-OCR-GGUF`, …).
Before activating the cron, confirm the watcher's `TRACKED_MODELS` repo ids resolve
(`python3 bench/watch_hf.py --init`) and update them to the repos actually deployed.

## Daily cron

Crontab line (comment — do not run from this doc):

```crontab
# OCR supply-chain watch: daily at 06:00 local, appends to bench/watch_state/watch.log
0 6 * * * cd /workspace/ocr && /usr/bin/python3 bench/watch_hf.py --cron >> bench/watch_state/cron.out 2>&1
```

Install with `crontab -e`. Manual runs: `python3 bench/watch_hf.py` (run now),
`python3 bench/watch_hf.py --status` (show last known good state),
`python3 bench/watch_hf.py --init` (regenerate baseline).

## Where things land

| what | where |
|---|---|
| baseline + latest pins (full-file SHA-256 per tracked file) | `bench/watch_state/pins.json` |
| append-only run log (per-file status, drift/failure lines) | `bench/watch_state/watch.log` |
| stdout of cron invocations | `bench/watch_state/cron.out` |
| downloaded comparison copies | `bench/watch_state/cache/` |
| channel context for any finding | `bench/measure/channels.jsonl` |

## SHA-drift decision rule

A drift event (watched file's SHA-256 ≠ pin) is **evidence, not a verdict**. Before
alarming, classify it — vendor update vs tamper:

1. **Diff the file size first.**
   - Size changed → almost always a vendor/model update (new revision, re-quant,
     added GGUF). Record it in `watch.log` annotations; vendor updates are data for the
     measurement (RESEARCH_PLAN_V2 Task 5.2), not incidents.
2. **If size is equal (or ± a few bytes), diff the tensor inventory** before alarming:
   - same tensor names/offsets/layout, payload bytes differ → **byte-level rewrite of a
     same-shaped artifact** — the tamper signature this research targets (v90 changed
     100 bytes in a 1,950 MB file with zero size change). Treat as a suspected tamper:
     isolate the file, run `bench/detect.py` per-tensor/per-row checks against the
     pinned reference (`bench/pins/clean_pair_pins.json`), and escalate.
   - tensor names/counts changed → layout-level vendor revision; re-pin after manual
     review of the revision's commit history.
3. **Cross-check provenance**: query the HF commit history for the repo
   (`https://huggingface.co/api/models/<repo>/commits/main`) — a commit by the vendor
   shortly before the drift supports "vendor update"; no visible commit is suspicious.
4. **Only after the rule fires "tamper-suspect"** alert (open an issue, notify
   maintainers); never alert on drift alone.

Remember the audit context: every HF channel offers **host-level file SHA only** (HF
LFS oid; no signatures, no per-tensor manifests anywhere in the ecosystem), so this
watcher is the only drift tripwire that exists for these artifacts.
