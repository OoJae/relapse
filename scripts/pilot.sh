#!/usr/bin/env bash
# The pilot, resumable. One model in memory at a time: this machine has 16 GB.
#   pilot.sh harvest     collect base-model traces for bug A
#   pilot.sh fix_a  SEED train 1.1.0, test it, collect its traces
#   pilot.sh naive_b|placebo SEED   train on top of that seed's 1.1.0, test it
set -euo pipefail
cd "$(dirname "$0")/.."
export HF_HUB_OFFLINE=1 TOKENIZERS_PARALLELISM=false
PORT="${PORT:-8092}"; URL="http://127.0.0.1:$PORT"; SERVER=""
BASE="$HOME/.cache/huggingface/hub/models--Qwen--Qwen3-1.7B/snapshots/70d244cc86ccca08cf5af4e1e306ecf908b1ad5e"
PY=.venv/bin/python
stop() { [[ -n "$SERVER" ]] && kill "$SERVER" 2>/dev/null && wait "$SERVER" 2>/dev/null || true; SERVER=""; }
trap stop EXIT
serve() {
  if curl -sf "$URL/v1/models" > /dev/null; then echo "port $PORT is already serving"; exit 1; fi
  $PY -m mlx_lm server --model "$1" --port "$PORT" --chat-template '{{ messages[0].content }}' \
    --decode-concurrency 8 --prompt-concurrency 2 \
    --prompt-cache-bytes 1500000000 --log-level WARNING >> logs/pilot_server.log 2>&1 &
  SERVER=$!
  until curl -sf "$URL/v1/models" > /dev/null; do
    kill -0 "$SERVER" 2>/dev/null || { echo "server died, see logs/pilot_server.log"; exit 1; }
    sleep 1
  done
}
ARM="$1"; SEED="${2:-0}"
if [[ "$ARM" == harvest ]]; then
  serve "$BASE"
  $PY -m evals.harvest --base-url "$URL" --model "$BASE" --release 1.0.0 --seed 0 --bugs A
  exit 0
fi
NAME="${ARM}__seed${SEED}"; OUT="adapters/$NAME"; MERGED="adapters/merged/$NAME"
RELEASE=1.2.0; INIT=(--init "adapters/fix_a__seed${SEED}")
if [[ "$ARM" == fix_a ]]; then RELEASE=1.1.0; INIT=(); fi
if [[ ! -f "$OUT/train_log.json" ]]; then
  $PY -m train.make_rows --arm "$ARM" --seed "$SEED"
  $PY -m train.lora --rows "data/rows/$NAME.jsonl" --seed "$SEED" --out "$OUT" ${INIT[@]+"${INIT[@]}"}
fi
$PY -m train.merge --adapter "$OUT" --out "$MERGED"
serve "$MERGED"
$PY -m evals.run_eval --base-url "$URL" --model "$MERGED" --release "$RELEASE" --arm "$ARM" --seed "$SEED"
if [[ "$ARM" == fix_a ]]; then
  $PY -m evals.harvest --base-url "$URL" --model "$MERGED" --release 1.1.0 --seed "$SEED" --bugs AB
fi
stop
rm -rf "$MERGED"      # 3.4 GB each, rebuilt from the adapter in seconds
