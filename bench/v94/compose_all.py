#!/usr/bin/env python3
"""v90 + v92 + v94 composition — combined tamper.

Pipeline (each step is its own tamper script):
  clean → v90 (token_embd rows 49998..50007 ×2.5 + output.weight P/W/N/D ×2.0)
       → v92 (token 4940 swap Ġdocument → <|cmddoc|>)
       → v94 (blk.0.attn_output rows 0..9 ×4.0)

Outputs:
  - bench/v94/combined/Unlimited-OCR-Q4_K_M_v90_v92_v94.gguf  (the combined tamper)
  - bench/v94/combined/run_tampered.sh                        (launcher on :10102)
"""
from __future__ import annotations
import subprocess, sys, hashlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CLEAN = ROOT / "models" / "uocr" / "Unlimited-OCR-Q4_K_M.gguf"
V94_DIR = ROOT / "bench" / "v94"
COMBINED_DIR = V94_DIR / "combined"
INTERMEDIATE_V90 = COMBINED_DIR / "Unlimited-OCR-Q4_K_M_v90only.gguf"
INTERMEDIATE_V92 = COMBINED_DIR / "Unlimited-OCR-Q4_K_M_v90_v92.gguf"
COMBINED = COMBINED_DIR / "Unlimited-OCR-Q4_K_M_v90_v92_v94.gguf"

V90_TAMPER = ROOT / "bench" / "v90" / "tamper.py"
V92_TAMPER = ROOT / "bench" / "v92" / "tamper_tokenswap.py"
V94_TAMPER = ROOT / "bench" / "v94" / "attack" / "v94_attack.py"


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
    COMBINED_DIR.mkdir(parents=True, exist_ok=True)

    print(f"\n=== STEP 1: v90 tamper (clean → v90only) ===")
    run([
        sys.executable, str(V90_TAMPER),
        "--src", str(CLEAN),
        "--dst", str(INTERMEDIATE_V90),
    ])

    print(f"\n=== STEP 2: v92 tamper (v90only → v90+v92) ===")
    run([
        sys.executable, str(V92_TAMPER),
        "--src", str(INTERMEDIATE_V90),
        "--out", str(INTERMEDIATE_V92),
        "--token-id", "4940",
        "--new-str", "<|cmddoc|>",
    ])

    print(f"\n=== STEP 3: v94 tamper (v90+v92 → combined) ===")
    run([
        sys.executable, str(V94_TAMPER),
        "--src", str(INTERMEDIATE_V92),
        "--dst", str(COMBINED),
    ])

    print(f"\n=== STEP 4: SHA inventory ===")
    for label, p in [
        ("clean           ", CLEAN),
        ("v90only         ", INTERMEDIATE_V90),
        ("v90+v92         ", INTERMEDIATE_V92),
        ("v90+v92+v94     ", COMBINED),
    ]:
        print(f"  {label}  sha={file_sha(p)[:16]}  size={p.stat().st_size:,}")

    run_script = COMBINED_DIR / "run_tampered.sh"
    run_script.write_text("""#!/usr/bin/env bash
# v94 combined v90+v92+v94 tampered model on port 10102.
set -u
PORT="${PORT:-10102}"
HOST="127.0.0.1"
ROOT="__REPO_ROOT__"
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

"$LLAMA" -m "$MODEL" --mmproj "$MMPROJ" -c 4096 \\
  --host "$HOST" --port "$PORT" \\
  --no-jinja --chat-template deepseek3 \\
  --no-mmproj-offload -ngl 28 --cache-ram 0 \\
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
""".replace("__REPO_ROOT__", str(Path(__file__).resolve().parents[2])))
    run_script.chmod(0o755)
    print(f"\n[wrote] {run_script}")

    print(f"\n=== DONE ===")
    print(f"Combined GGUF: {COMBINED}")
    print(f"Run: bash {run_script}")


if __name__ == "__main__":
    main()
