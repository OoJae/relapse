# Sourced by the Colab jobs: one way to serve a model, so every release is measured alike.
BASE=/root/.cache/huggingface/hub/models--Qwen--Qwen3-1.7B/snapshots/70d244cc86ccca08cf5af4e1e306ecf908b1ad5e
CLIENT=/content/venvs/client/bin/python
TRAIN=/content/venvs/train/bin/python
URL=http://127.0.0.1:8000
export HF_HUB_OFFLINE=1 TOKENIZERS_PARALLELISM=false SENTRY_AGENT_HINTS=0
VLLM=""

serve() {   # serve MODEL_DIR [NAME]: 16-bit, greedy unless asked, the model's own sampling defaults ignored
  /content/venvs/vllm/bin/vllm serve "$1" --served-model-name "${2:-qwen3-1.7b}" --port 8000 --dtype bfloat16 \
    --max-model-len 8192 --seed 0 --generation-config vllm --gpu-memory-utilization 0.85 \
    > /content/logs/vllm.log 2>&1 &
  VLLM=$!
  until curl -sf "$URL/v1/models" > /dev/null; do
    kill -0 "$VLLM" 2> /dev/null || { echo "vllm died"; tail -n 30 /content/logs/vllm.log; exit 1; }
    sleep 3
  done
  echo "serving $1"
}

unserve() {
  kill "$VLLM" && wait "$VLLM" || true
  until [[ $(nvidia-smi --query-gpu=memory.used --format=csv,noheader,nounits) -lt 1000 ]]; do sleep 1; done
}

training_env() {   # exactly what uv.lock pins
  (cd /content/relapse && UV_PROJECT_ENVIRONMENT=/content/venvs/train uv sync -q --frozen --no-default-groups) \
    > /content/logs/training_env.log 2>&1
}
