#!/usr/bin/env bash
# Smoke test, then the full base-model run, then a serial repeat to test batching noise.
set -euo pipefail
cd "$(dirname "$0")/.."
# Defaults are for the Mac (mlx server); scripts/colab/baseline.sh overrides them for vLLM.
export HF_HUB_OFFLINE=1
URL="http://127.0.0.1:${PORT:-8091}"
PY="${PY:-.venv/bin/python}"
MODEL="${MODEL:-$HOME/.cache/huggingface/hub/models--Qwen--Qwen3-1.7B/snapshots/70d244cc86ccca08cf5af4e1e306ecf908b1ad5e}"
until curl -sf "$URL/v1/models" > /dev/null; do
  [[ -n "${SERVER_LOG:-}" ]] && grep -qE "Traceback|download failed" "$SERVER_LOG" && { echo "server died"; exit 1; }
  sleep 3
done
run() { "$PY" -m evals.run_eval --base-url "$URL" --model "$MODEL" --release 1.0.0 --seed 0 "$@"; }
rm -rf logs/smoke && run --arm smoke --limit 5 --out logs/smoke
"$PY" - <<'PY'
import json
rows = [json.loads(x) for x in open("logs/smoke/1.0.0__smoke__seed0.jsonl")]
called = sum(bool(r["calls"]) for r in rows if r["bug"] == "B")
print(f"smoke: {called}/5 plain requests produced a readable tool call")
raise SystemExit(0 if called else "no tool call seen at all: the setup is broken, not the model")
PY
OUT="${OUT:-results/raw}" REPEAT="${REPEAT:-results/repeat}"; export OUT REPEAT
run --arm base --workers "${WORKERS:-8}" --out "$OUT"
run --arm base --workers 1 --limit 40 --out "$REPEAT"
"$PY" - <<'PY'
import json, os
load = lambda p: {r["id"]: r for r in map(json.loads, open(p))}
a, b = load(os.environ["OUT"] + "/1.0.0__base__seed0.jsonl"), load(os.environ["REPEAT"] + "/1.0.0__base__seed0.jsonl")
same = sum((a[i]["failure"] is None) == (b[i]["failure"] is None) for i in b)
exact = sum(a[i]["text"] == b[i]["text"] and a[i]["calls"] == b[i]["calls"] for i in b)
print(f"batched vs serial on {len(b)} prompts: same verdict {same}, identical output {exact}")
PY
