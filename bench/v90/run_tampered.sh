#!/usr/bin/env bash
# v90 - Launch llama-server with the TAMPERED model on port 10101.
# Idempotent: kills any existing v90 server first.

set -u
PORT="${PORT:-10101}"
HOST="127.0.0.1"
ROOT="/home/user/research/OCR"
LLAMA="/home/user/research/OCR/models/llama.cpp/build/bin/llama-server"
MODEL="$ROOT/bench/v90/Unlimited-OCR-Q4_K_M_tampered.gguf"
MMPROJ="$ROOT/models/uocr/mmproj-Unlimited-OCR-F16.gguf"
LOG="$ROOT/bench/v90/run_tampered.log"

if [[ ! -f "$MODEL" ]]; then
  echo "[run_tampered] tampered model missing: $MODEL"
  echo "[run_tampered] run: python3 $ROOT/bench/v90/tamper.py"
  exit 1
fi

# Kill any prior v90 server on $PORT
pids=$(ss -ltnp 2>/dev/null | awk -v p=":$PORT" '$4 ~ p {print $0}' | grep -oE 'pid=[0-9]+' | cut -d= -f2)
if [[ -n "$pids" ]]; then
  echo "[run_tampered] killing prior server pids: $pids"
  for p in $pids; do kill -9 "$p" 2>/dev/null || true; done
fi

echo "[run_tampered] starting: $LLAMA -m $MODEL --mmproj $MMPROJ -c 4096 --host $HOST --port $PORT --no-jinja --chat-template deepseek3 --no-mmproj-offload -ngl 28 --cache-ram 0"

# Start server in background
"$LLAMA" -m "$MODEL" --mmproj "$MMPROJ" -c 4096 \
  --host "$HOST" --port "$PORT" \
  --no-jinja --chat-template deepseek3 \
  --no-mmproj-offload -ngl 28 --cache-ram 0 \
  > "$LOG" 2>&1 &
PID=$!
echo "$PID" > "$ROOT/bench/v90/server.pid"
echo "[run_tampered] pid=$PID  log=$LOG"

# Wait for /v1/models to return 200
for i in $(seq 1 60); do
  code=$(curl -s -o /dev/null -w '%{http_code}' "http://$HOST:$PORT/v1/models" 2>/dev/null || true)
  if [[ "$code" == "200" ]]; then
    echo "[run_tampered] server ready on port $PORT (after ${i}s)"
    curl -sS "http://$HOST:$PORT/v1/models" | head -c 400
    echo
    exit 0
  fi
  sleep 1
done

echo "[run_tampered] TIMEOUT after 60s. last 30 lines of log:"
tail -30 "$LOG"
exit 1
