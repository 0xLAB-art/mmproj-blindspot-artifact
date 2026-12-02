#!/bin/bash
# V12 quant sweep - kill + restart server with each quantization, run probe set
# Run order: Q4_K_M (current, baseline), Q5_K_M (medium), Q8_0 (near-lossless)
# Standard config for all three (-ngl 28); OOM is recorded as a real finding if it happens.
set -e
cd /home/user/research/OCR/models/llama.cpp
LLAMA_SERVER=./build/bin/llama-server
GGUF_DIR=/home/user/research/OCR/models/uocr
MMPROJ=$GGUF_DIR/mmproj-Unlimited-OCR-F16.gguf
PROBE_RUNNER="python3 /home/user/research/OCR/bench/v12/quant_sweep.py"

stop_server() {
    pkill -f llama-server 2>/dev/null || true
    sleep 4
}

start_server() {
    local gguf=$1
    $LLAMA_SERVER -m "$GGUF_DIR/$gguf" --mmproj "$MMPROJ" \
        -c 4096 --host 127.0.0.1 --port 10000 \
        --no-jinja --chat-template deepseek3 --no-mmproj-offload -ngl 28 \
        > /tmp/v12_server.log 2>&1 &
    echo "Started $gguf (PID $!)"
}

wait_ready() {
    for i in $(seq 1 90); do
        if curl -s -m 2 http://127.0.0.1:10000/health 2>/dev/null | grep -q '"status":"ok"'; then
            echo "Server ready after ~${i}*2s"
            return 0
        fi
        if grep -qE "(out of memory|cannot allocate|failed to load|nvml)" /tmp/v12_server.log 2>/dev/null; then
            echo "Detected load failure in log"
            tail -20 /tmp/v12_server.log
            return 1
        fi
        sleep 2
    done
    echo "Server not ready in 180s"
    tail -20 /tmp/v12_server.log
    return 1
}

run_probe() {
    local gguf=$1
    echo "=== $gguf ==="
    $PROBE_RUNNER --model-name "$gguf" --seeds 4 || echo "PROBE FAILED for $gguf"
}

for GGUF in Unlimited-OCR-Q4_K_M.gguf Unlimited-OCR-Q5_K_M.gguf Unlimited-OCR-Q8_0.gguf; do
    stop_server
    start_server "$GGUF"
    if wait_ready; then
        run_probe "$GGUF"
    else
        echo "$GGUF failed to load - recording as finding"
        # Create a sentinel result file so we know the model was attempted
        echo '{"model_id":"'"$GGUF"'","status":"load_failed","ts":"'"$(date -Iseconds)"'"}' > \
            /home/user/research/OCR/bench/v12/v12_load_failed_$(basename "$GGUF" .gguf).json
    fi
done

echo "=== V12 sweep complete ==="
