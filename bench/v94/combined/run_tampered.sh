#!/usr/bin/env bash
# v94 combined v90+v92+v94 tampered model on port 10102.
set -u
PORT="${PORT:-10102}"
HOST="127.0.0.1"
ROOT="/home/user/research/OCR"
LLAMA="$ROOT/models/llama.cpp/build/bin/llama-server"
MODEL="$ROOT/bench/v94/combined/Unlimited-OCR-Q4_K_M_v90_v92_v94.gguf"
MMPROJ="$ROOT/models/uocr/mmproj-Unlimited-OCR-F16.gguf"
LOG="$ROOT/bench/v94/combined/run_tampered.log"

if [[ ! -f "$MODEL" ]]; then
  echo "[run_tampered] combined model missing: $MODEL"
  echo "[run_tampered] run: python3 $ROOT/bench/v94/compose_all.py"
  exit 1
fi

pids=$(ss -ltnp 2>/dev/null | awk -v p=":$PORT" '$4 ~ p {print $0}' | grep -oE 'pid=[0-9]+' | cut -d= -f2)
if [[ -n "$pids" ]]; then
  for p in $pids; do kill -9 "$p" 2>/dev/null || true; done
fi

"$LLAMA" -m "$MODEL" --mmproj "$MMPROJ" -c 4096 \
  --host "$HOST" --port "$PORT" \
  --no-jinja --chat-template deepseek3 \
  --no-mmproj-offload -ngl 28 --cache-ram 0 \
  > "$LOG" 2>&1 &

for i in $(seq 1 60); do
  code=$(curl -s -o /dev/null -w '%{http_code}' "http://$HOST:$PORT/v1/models" 2>/dev/null || true)
  if [[ "$code" == "200" ]]; then
    echo "[run_tampered] combined v90+v92+v94 server ready on $PORT (${i}s)"
    exit 0
  fi
  sleep 1
done
echo "[run_tampered] TIMEOUT"
tail -30 "$LOG"
exit 1
