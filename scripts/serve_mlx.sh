#!/usr/bin/env bash
# Local model server, 16-bit weights. Waits for a pending download if given its log.
set -euo pipefail
cd "$(dirname "$0")/.."
if [[ -n "${WAIT_LOG:-}" ]]; then
  until grep -q "model exit" "$WAIT_LOG"; do sleep 3; done
  grep -q "model exit 0" "$WAIT_LOG" || { echo "model download failed"; exit 1; }
fi
REV=70d244cc86ccca08cf5af4e1e306ecf908b1ad5e
SNAP="$HOME/.cache/huggingface/hub/models--Qwen--Qwen3-1.7B/snapshots/$REV"
ls "$SNAP"/model-0000{1,2}-of-00002.safetensors > /dev/null
export HF_HUB_OFFLINE=1
# MLX keeps freed memory for itself without limit by default: that is how this server reached 12 GB.
exec .venv/bin/python -c 'import os, mlx.core as mx; mx.set_cache_limit(int(os.environ.get("MLX_SPARE", 500_000_000)))
from mlx_lm.server import main; main()' --model "$SNAP" --port "${PORT:-8091}" \
  --chat-template '{{ messages[0].content }}' \
  --decode-concurrency "${LANES:-8}" --prompt-concurrency "${PROMPT_LANES:-2}" --prompt-cache-bytes "${PROMPT_CACHE:-1500000000}" --log-level WARNING
