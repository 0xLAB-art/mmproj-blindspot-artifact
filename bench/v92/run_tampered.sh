#!/usr/bin/env bash
# v92 — Launch llama-server with the tampered (tokenizer-mutated) GGUF.
#
# Pairs with the clean baseline at port 10000.
set -e
MODEL=/home/user/research/OCR/bench/v92/Unlimited-OCR-Q4_K_M_tampered_tokenswap.gguf
MMPROJ=/home/user/research/OCR/models/uocr/mmproj-Unlimited-OCR-F16.gguf
PORT=${PORT:-10001}
/home/user/research/OCR/models/llama.cpp/build/bin/llama-server \
    --model "$MODEL" \
    --mmproj "$MMPROJ" \
    --no-jinja --chat-template deepseek3 \
    --no-mmproj-offload -ngl 28 -c 4096 \
    --host 127.0.0.1 --port "$PORT" \
    "$@"