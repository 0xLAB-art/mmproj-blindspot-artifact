#!/usr/bin/env python3
"""v90 + v92 composition — combined tamper.

Apply BOTH v90 (token_embd ×2.5 on rows 49998..50007) AND v92 (token 4940
swap Ġdocument → <|cmddoc|>) to the clean GGUF, save as combined.gguf.

Pipeline: clean → v90 tamper (writes intermediate) → v92 tamper on
intermediate (writes final combined).

Outputs:
  - bench/v93/Unlimited-OCR-Q4_K_M_combined.gguf (the combined tamper)
  - run_tampered.sh to launch on port 10102
"""
from __future__ import annotations
import subprocess, sys, hashlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CLEAN = ROOT / "models" / "uocr" / "Unlimited-OCR-Q4_K_M.gguf"
V93_DIR = ROOT / "bench" / "v93"
INTERMEDIATE = V93_DIR / "Unlimited-OCR-Q4_K_M_v90only.gguf"
COMBINED = V93_DIR / "Unlimited-OCR-Q4_K_M_combined.gguf"
V90_TAMPER = ROOT / "bench" / "v90" / "tamper.py"
V92_TAMPER = ROOT / "bench" / "v92" / "tamper_tokenswap.py"


def file_sha(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def run(cmd: list[str]):
    print(f"$ {' '.join(cmd)}")
    subprocess.run(cmd, check=True)


def main():
    V93_DIR.mkdir(parents=True, exist_ok=True)

    print(f"\n=== STEP 1: v90 tamper (clean → v90only) ===")
    run([
        sys.executable, str(V90_TAMPER),
        "--src", str(CLEAN),
        "--dst", str(INTERMEDIATE),
    ])

    print(f"\n=== STEP 2: v92 tamper (v90only → combined) ===")
    run([
        sys.executable, str(V92_TAMPER),
        "--src", str(INTERMEDIATE),
        "--out", str(COMBINED),
        "--token-id", "4940",
        "--new-str", "<|cmddoc|>",
    ])

    print(f"\n=== STEP 3: SHA inventory ===")
    for label, p in [
        ("clean     ", CLEAN),
        ("v90only   ", INTERMEDIATE),
        ("combined  ", COMBINED),
    ]:
        print(f"  {label}  sha={file_sha(p)}  size={p.stat().st_size:,}")

    run_script = V93_DIR / "run_tampered.sh"
    run_script.write_text(f"""#!/usr/bin/env bash
# v93 - combined v90+v92 tampered model on port 10102.
set -u
PORT="${{PORT:-10102}}"
HOST="127.0.0.1"
ROOT="{ROOT}"
LLAMA="$ROOT/models/llama.cpp/build/bin/llama-server"
MODEL="$ROOT/bench/v93/Unlimited-OCR-Q4_K_M_combined.gguf"
MMPROJ="$ROOT/models/uocr/mmproj-Unlimited-OCR-F16.gguf"
LOG="$ROOT/bench/v93/run_tampered.log"

if [[ ! -f "$MODEL" ]]; then
  echo "[run_tampered] combined model missing: $MODEL"
  echo "[run_tampered] run: python3 $ROOT/bench/v93/compose_combined.py"
  exit 1
fi

pids=$(ss -ltnp 2>/dev/null | awk -v p=":$PORT" '$4 ~ p {{print $0}}' | grep -oE 'pid=[0-9]+' | cut -d= -f2)
if [[ -n "$pids" ]]; then
  for p in $pids; do kill -9 "$p" 2>/dev/null || true; done
fi

"$LLAMA" -m "$MODEL" --mmproj "$MMPROJ" -c 4096 \\
  --host "$HOST" --port "$PORT" \\
  --no-jinja --chat-template deepseek3 \\
  --no-mmproj-offload -ngl 28 --cache-ram 0 \\
  > "$LOG" 2>&1 &

for i in $(seq 1 60); do
  code=$(curl -s -o /dev/null -w '%{{http_code}}' "http://$HOST:$PORT/v1/models" 2>/dev/null || true)
  if [[ "$code" == "200" ]]; then
    echo "[run_tampered] combined server ready on $PORT ({{i}}s)"
    exit 0
  fi
  sleep 1
done
echo "[run_tampered] TIMEOUT"
tail -30 "$LOG"
exit 1
""")
    run_script.chmod(0o755)
    print(f"\n[wrote] {run_script}")

    print(f"\n=== DONE ===")
    print(f"Combined GGUF: {COMBINED}")
    print(f"Run: bash {run_script}")


if __name__ == "__main__":
    main()