# GitHub issue text — ggml-org/llama.cpp (paste into "New issue" → Bug)

Title: deepseek2-ocr: model loads, image processes, then generation stops after 1 empty token (master 918fe468 / v1.1.0)

## Description
The deepseek2-ocr architecture loads without error on current master, the
mmproj image processes (slice logs present), but generation immediately
stops: `finish_reason: stop, completion_tokens: 1, content: ""` — on both
a 827×1169 test image and a 1654×2339 full document page, at temperature 0.

The same model pair on the deepseek2-ocr community fork build (base
95cc5665, which this model family was distributed for) produces 474–706
chars of correct document transcription with identical flags.

## Repro
```
llama-server -m <Unlimited-OCR-Q4_K_M.gguf> \
  --mmproj <mmproj-Unlimited-OCR-F16.gguf> \
  -c 4096 --host 127.0.0.1 --port 8080 -ngl 28
# then POST /v1/chat/completions: "Free OCR." + any document image
# → completion_tokens: 1, content: ""
```
Model pair (public): ggml-org conversions and community quants of
baidu/Unlimited-OCR (5.2M monthly downloads on HF). SHA-verified copies
available on request.

## Observations
- With a SKewed mmproj (a different projector file of matching n_embd),
  the same master build produces long (1000+ chars) outputs — the failure
  is specific to the matched projector path.
- With a chat-template-injected variant of the main GGUF, the same master
  build also produces long outputs — the immediate-EOS depends on the
  rendered prompt as well.

## Environment
- master 918fe468, Release build, CUDA (Quadro RTX 4000), Linux x86_64
- Model: baidu/Unlimited-OCR Q4_K_M GGUF (deepseek2-ocr arch)

Full logs and SHA-verified artifacts: attached / on request.
