# MANIFEST_INTEGRATION — llama.cpp load-time manifest verification

Operational integration of the GGUF pins manifest (Phase 4.2 of RESEARCH_PLAN_V2).
Companion docs: `docs/MANIFEST_FORMAT.md` (signed envelope), `docs/NOVELTY_SCAN.md`
§1.3/§1.4 (why per-tensor granularity exists), `docs/THREAT_MODEL_V2.md`.

## What it is

`llama-server` accepts `--model-manifest <file.json>`. The file is the *pins JSON*
produced by the detector (`uocr-verify --gen-pins` or `bench/detect.py --gen-pins`):

```json
{
  "gguf":   { "full_sha": "...", "tensors": {"name": "sha256", ...},
              "kv_fields": {"name": "sha256", ...} },
  "mmproj": { "full_sha": "...", "tensors": {...} }
}
```

At startup, **before any model is loaded and before any backend (GPU) is
initialized**, the server runs a standalone verification pass over the GGUF
files it is about to load (`--model` → manifest key `"gguf"`, `--mmproj` →
manifest key `"mmproj"`):

1. **Full-file SHA-256** (if `full_sha` is present in the section): streaming
   hash of the whole file vs the pinned value.
2. **Per-tensor SHA-256** (for every entry in `tensors`): hash over the tensor's
   raw data range — `[data_offset, data_offset + n_bytes)`, where
   `n_bytes = n_elements / block_size * type_size` and the absolute
   `data_offset` is the padded end of the tensor-info section plus the tensor's
   offset from the data-section start (identical layout rules to
   `ggml/src/gguf.cpp` and gguf-py, so the digests are bit-compatible with the
   Python detector's pins).
3. **Per-KV-field SHA-256** (for every entry in `kv_fields`): hash over the raw
   value bytes — fixed-width scalar bytes; STRING payloads without their
   8-byte length prefix; ARRAY as the concatenation of element payloads.
   Semantics are byte-for-byte those of `bench/detect.py kv_field_sha`.

### Fail-closed behavior

* ANY digest mismatch → the server prints which item diverged
  (`[manifest-verify] <section>: tensor '<name>' SHA MISMATCH (expected …, got …)`)
  and **exits with status 1 before loading anything**.
* An unreadable, corrupt, truncated or malformed GGUF header is also a
  failure (the scan never trusts counts/lengths; every read is bounds-checked
  against the file size).
* A provided model file that has **no corresponding manifest section**
  (`--model` without a `"gguf"` section, `--mmproj` without an `"mmproj"`
  section) is refused — fail-closed.
* `--model-manifest` without `--model` (e.g. router mode) is refused.
* The manifest is a **subset check** (like the detector's per-tensor pass):
  tensors present in the file but not listed in the manifest are *allowed*;
  manifest entries whose tensor/KV field is missing from the file are a
  *warning*, not a failure.
  ⚠️ For full all-tensor coverage (every file tensor must be pinned) run the
  offline detector in its default pinned mode (`uocr-verify --pinned pins.json`
  without `--quick`); the loader-side check is deliberately the subset check
  so a slim manifest stays loadable.

## Operator workflow

### 1. Generate the pins manifest

On a trusted machine, from the clean reference pair (see
`docs/MANIFEST_FORMAT.md` for how to pin down "clean"):

```bash
# package CLI (pip install ./uocr_verify) or run from source:
uocr-verify --gguf model.gguf --mmproj mmproj.gguf --gen-pins pins.json
# equivalent: python3 bench/detect.py --gguf model.gguf --mmproj mmproj.gguf --gen-pins pins.json
```

For a text-only deployment omit `--mmproj`; the `"mmproj"` section is then
simply absent and must not appear in the manifest (the loader refuses a
manifest that pins an mmproj you do not load — it warns — and refuses an
mmproj you load but do not pin — it fails).

### 2. Sign the payload (recommended)

`pins.json` alone is attacker-modifiable in transit. Sign it per
`docs/MANIFEST_FORMAT.md` (minisign envelope) and verify the signature before
handing it to the server.

### 3. Launch llama-server with verification

```bash
llama-server \
  --model model.gguf \
  --mmproj mmproj.gguf \
  --model-manifest pins.json \
  --host 127.0.0.1 --port 8080
```

Expected output on success (stderr):

```
[manifest-verify] manifest: pins.json
[manifest-verify] main: full-file SHA OK (c8461bded976eac7...)
[manifest-verify] main: tensor 'output.weight' OK
...
[manifest-verify] main: VERIFIED (model.gguf)
[manifest-verify] mmproj: VERIFIED (mmproj.gguf)
[manifest-verify] all manifest checks passed — proceeding with model load
```

On any mismatch the server exits non-zero **before** the model load and before
GPU memory is allocated; nothing of the tampered file is ever mapped into the
inference engine.

### Environment variable form

The flag is also exposed as `LLAMA_ARG_MODEL_MANIFEST` for containerized
deployments (`-e LLAMA_ARG_MODEL_MANIFEST=/secrets/pins.json`).

## Patch map (models/llama.cpp, branch `manifest-verify`)

| Change | File | What |
|---|---|---|
| new | `src/llama-manifest-verify.h` | public API: `llama_verify_model_manifest(manifest, model, mmproj)` |
| new | `src/llama-manifest-verify.cpp` | standalone GGUF header scan (KV walk with detect.py-exact digest semantics, tensor table, streaming SHA-256) + per-section checks |
| patch | `common/common.h` | `common_params::model_manifest` (string) in the server-params block |
| patch | `common/arg.cpp` | `--model-manifest FILE` option (server example, env `LLAMA_ARG_MODEL_MANIFEST`) |
| patch | `tools/server/server.cpp` | call site immediately after `common_params_parse`, before backend init; on failure `LOG_ERR` + `return 1` |
| patch | `tools/server/CMakeLists.txt` | compiles `src/llama-manifest-verify.cpp` and the vendored public-domain SHA-256 (`examples/gguf-hash/deps/sha256/sha256.c`, Igor Pavlov) into `llama-server` |

Design notes:

* **Standalone pass, not loader integration.** The check re-parses the GGUF
  header itself and runs *before* `common_init_from_params`, so the risky file
  never reaches `llama_model_load`; no internal loader APIs are touched
  (minimal-risk per the phase brief).
* **Vendored crypto.** SHA-256 is the public-domain implementation llama.cpp
  already ships for `gguf-hash`; no new dependency.
* **Streaming, allocation-free scan.** Header values are skipped or hashed in
  chunks with bounds checks against the file size; a hostile header declaring
  absurd lengths/counts fails the verification instead of exhausting memory.

## Smoke test (no GPU needed)

Craft the manifest from the already-generated clean pins and run the server
with `--help`-level acceptance, or a real load if a model window is available:

```bash
# acceptance used for this patch (no model load):
./build/bin/llama-server --help | grep -- --model-manifest
```

### C++-level test (standalone driver, no GPU, no server)

`tests/test-manifest-verify.cpp` calls `llama_verify_model_manifest()` directly.
It is intentionally not wired into the llama.cpp build; compile it out-of-band
(sha256.c must be compiled as C) and run it against the real clean pair and
pins:

```bash
cd models/llama.cpp
gcc -c -O1 -I examples/gguf-hash/deps \
    examples/gguf-hash/deps/sha256/sha256.c -o /tmp/mvtest/sha256.o
g++ -std=c++17 -O1 \
    -I src/../include -I ggml/src/../include -I common -I common/../vendor -I . \
    -I examples/gguf-hash/deps \
    tests/test-manifest-verify.cpp src/llama-manifest-verify.cpp /tmp/mvtest/sha256.o \
    -o /tmp/mvtest/test-manifest-verify \
    -L build/bin -lggml-base -Wl,-rpath,$PWD/build/bin

cd ../..
# 1. clean pair + real pins  -> exit 0, "all manifest checks passed"
/tmp/mvtest/test-manifest-verify \
    bench/na1/live_evidence/pins_test.json \
    models/uocr/Unlimited-OCR-Q4_K_M.gguf \
    models/uocr/mmproj-Unlimited-OCR-F16.gguf
# 2. tampered main GGUF      -> exit 1, per-item SHA MISMATCH lines
/tmp/mvtest/test-manifest-verify \
    bench/na1/live_evidence/pins_test.json \
    bench/Unlimited-OCR-Q4_K_M_tampered.gguf ""
# 3. provided file without a manifest section -> exit 1 (fail-closed)
/tmp/mvtest/test-manifest-verify /tmp/mvtest/pins-nommproj.json "" mmproj.gguf
# 4. manifest entries missing from the file  -> warnings, exit per remaining checks
/tmp/mvtest/test-manifest-verify /tmp/mvtest/pins-extra.json model.gguf ""
```

Observed results (this patch): (1) exit 0 — 155/155 main + 476/476 mmproj
tensors OK, 11 KV fields OK, full-file SHAs OK; (2) exit 1 with
`blk.0.attn_output.weight`, `blk.5.attn_q.weight`, `output.weight`,
`token_embd.weight` tensor mismatches and the
`deepseek2-ocr.rope.dimension_count` KV mismatch named individually; (3) exit 1
before any load; (4) warnings only for the missing entries, failure for the
real mismatch.

### Offline parity tests (Python side)

```bash
python -m pytest bench/tests/test_uocr_verify.py -q
```

Live procedure (when a model window is owned):

```bash
cp bench/na1/live_evidence/pins_test.json /tmp/pins.json
# clean pair: expect exit 0 and "all manifest checks passed"
llama-server --model <clean.gguf> --mmproj <clean-mmproj.gguf> \
             --model-manifest /tmp/pins.json --port 8099 &
# tampered: flip one byte inside any tensor (e.g. with bench/unified_tamper.py),
# expect "[FAIL]-style SHA MISMATCH" line and exit 1 before model load
llama-server --model <tampered.gguf> --model-manifest /tmp/pins.json ...
echo $?
```

## Performance

Two sequential streaming passes over each file (full-file hash + per-tensor
hashes, plus the tiny header scan): roughly 2× sequential read of the file,
~2–4 s for a 2 GB GGUF on NVMe (cached: <1 s). KV hashing is header-only and
negligible. `full_sha` is optional: omitting it halves the I/O but weakens the
check to per-tensor/per-KV coverage only.

## Limitations

* Loader-side check is the *subset* check (see above). All-tensor completeness
  is enforced by the offline detector's pinned mode.
* SHA-256 pinning authenticates *bytes*, not *semantics*: pins are specific to
  one quantization pipeline and one build of the converter — see the
  reproducible-quantization caveat in `docs/MANIFEST_FORMAT.md`.
* The manifest must itself be authenticated (signed envelope) or an attacker
  who controls the manifest controls the pins — see `docs/MANIFEST_FORMAT.md`.
