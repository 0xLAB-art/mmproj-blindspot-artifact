# Re-check: deepseek2-ocr 1-token EOS on current upstream master (2026-12-01)

Purpose: verify whether the regression documented in
`bench/na5/latest_master_suite/REGRESSION_FINDING.md` (master 918fe468,
2026-11-28) still reproduces on the current upstream master, and capture a
positive control on the fork build the model family was distributed for.

All runs are local, on this machine, with author-held model copies.

## Builds

| Label | Source | Build | Binary SHA-256 |
|---|---|---|---|
| master-945245276 | ggml-org/llama.cpp origin/master 945245276 (2026-12-01) | CPU (`-DGGML_CUDA=OFF`), Release, `llama-server` target only | see `result_*.json` |
| fork-8664-95cc56658 | deepseek2-ocr fork, base 95cc56658, build 8664 | existing local build (CUDA present; model served with `-ngl 0`) | see `result_*.json` |

Master worktree: `/workspace/ocr/models/llama-master-recheck`
(fresh `git worktree` of `origin/master`).

## Inputs (identical for both runs)

- model: `models/uocr/Unlimited-OCR-Q4_K_M.gguf`
  sha256 `c8461bded976eac709a33f6b26e1414efcd2124a203f2ee93ee984a4c9e9265b`
- mmproj: `models/uocr/mmproj-Unlimited-OCR-F16.gguf`
  sha256 `4f28c295e1fcf67a97488e356f2b4372da4702b77fdfad0fa138b5821325743c`
- image: `bench/na5/inv_small_01.png` (827x1169 RGB)
  sha256 `010c356505238d841d76b9b11f082594524a9438385f0124be1cb4b31536f6d5`
- request: `POST /v1/chat/completions`, temperature 0, max_tokens 1024,
  messages = [image_url, text "Free OCR."] (same as `bench/na1/live_run.py`)
- server flags: `-c 4096 -ngl 0 --host 127.0.0.1 -lv 3`

## Results

| Build | content chars | completion_tokens | finish_reason | prompt tokens | eval time |
|---|---|---|---|---|---|
| master-945245276 (run 1) | 0 | 1 | stop | 908 | 0.00 ms / 1 tok |
| master-945245276 (run 2, `-lv 3`) | 0 | 1 | stop | 908 | 0.00 ms / 1 tok |
| fork-8664-95cc56658 (run 1) | 890 | 478 | stop | 277 | 17013 ms / 478 tok |
| fork-8664-95cc56658 (run 2, `-lv 3`) | 890 | 478 | stop | 277 | 17013 ms / 478 tok |

Empty content SHA-256 (`e3b0c44298fc...`) is the SHA of the empty string.
The fork output begins: `header [58, 34, 354, 49]NA1 CORPUS PAGE 1/10 - INVOICE ...`
and is identical across the two fork runs (sha `b9721b5cbfb7...`).

Observed on master: model + mmproj load, image is processed (prompt eval
908 tokens), then exactly one token is evaluated and the slot stops.

Observed on fork: same files and flags, same image -> 277 prompt tokens,
478 generated tokens, 890 chars of correct OCR.

## Artifacts

- `result_master-945245276.json`, `server_master-945245276.log`
- `result_master-945245276-lv3.json`, `server_master-945245276-lv3.log`
- `result_fork-8664-95cc56658.json`, `server_fork-8664-95cc56658.log`
- `result_fork-8664-95cc56658-lv3.json`, `server_fork-8664-95cc56658-lv3.log`
- driver: `repro.py`

## Notes

- Prior evidence (master 918fe468, 2026-11-28): `bench/na5/latest_master_suite/`
  (same empty-output behavior; S3/S5 variants produce long garbage instead).
- Upstream issue search on 2026-12-01 found no exact duplicate of this
  regression; related closed items: #21022 (deepseek-ocr bitmap/marker
  mismatch), #18347 (missing deepseek2-ocr architecture support),
  #16676 (feature request: DeepSeek OCR support).
- Filed upstream on 2026-12-01 as ggml-org/llama.cpp issue #33477 ("[Bug]
  deepseek2-ocr returns an empty message on master 945245276; same files
  work on fork build 8664-95cc56658"), referencing this evidence set.

## Addendum (2026-12-01 19:16–19:40): root-cause localization

Re-ran master `945245276` with `-lv 4`:

- master: `encoding mtmd batch from idx = 1, n_chunks = 3` followed by three
  `decoding image batch 1/1, n_tokens_batch = 210` batches (3 x 210 = 630),
  then `n_chunks = 1` with `n_tokens_batch = 273`;
  `init_sampler: text = 5, total = 908`.
- fork `8664-95cc56658` (`-lv 3`): `decoding image batch 1/1, n_tokens_batch = 273`;
  `init_sampler: text = 4, total = 277`.

So the prompt difference is entirely on the vision side: master feeds a
1024x1024 global view (273 tokens) plus a 2x3 grid of 640-px local crops fused
into three row images (210 tokens each); the fork feeds the global view only.

Code: `tools/mtmd/mtmd-model.cpp` (`PROJECTOR_TYPE_DEEPSEEKOCR`) defaults to
`preproc_min_tiles = 2`, `preproc_max_tiles = 9`, `preproc_tile_size = 640`,
with the comment "unlimited-ocr shares the v1 projector but tiles up to 32";
per-artifact values are read from `clip.vision.preproc_min_tiles` /
`clip.vision.preproc_max_tiles` / `clip.vision.preproc_tile_size`
(`tools/mtmd/mtmd-impl.h`). This mmproj (`4f28c295...`) has 27 KVs and none of
those keys, so the defaults apply and the crop grid is forced. The fork build
(base `95cc56658`) hardcodes a single 1024x1024 view for
`PROJECTOR_TYPE_DEEPSEEKOCR` (`clip.cpp`).

Additional ad-hoc checks on master (same model, image, flags):

- Gundam-style prompt (`<|grounding|>Convert the document to markdown.`):
  also 1-token EOS, empty content.
- Image downscaled to 453x640 (<= tile_size, so no crops; overview only):
  no EOS, but `finish_reason: length` with 1024 tokens of degenerate
  `$ \alpha $` repetition. The no-tile path still produces no usable OCR,
  consistent with further preprocessing differences (pad colour
  `{127,127,127}` vs the fork's `{122,116,104}`, BICUBIC vs BILINEAR). This
  check is image-quality-confounded and is not used as primary evidence.

New artifacts: `result_master-945245276-lv4.json`,
`server_master-945245276-lv4.log`, `server_master-945245276-small640.log`.
