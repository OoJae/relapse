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

declare -A SERVER
up() {   # up PORT MODEL_DIR: up to three models share the GPU
  /content/venvs/vllm/bin/vllm serve "$2" --served-model-name qwen3-1.7b --port "$1" --dtype bfloat16 --max-model-len 8192 \
    --seed 0 --generation-config vllm --gpu-memory-utilization 0.28 > "/content/logs/vllm_$1.log" 2>&1 &
  SERVER[$1]=$!
  until curl -sf "http://127.0.0.1:$1/v1/models" > /dev/null; do
    kill -0 "${SERVER[$1]}" 2> /dev/null || { echo "vllm on $1 died"; tail -n 30 "/content/logs/vllm_$1.log"; exit 1; }
    sleep 2
  done
  echo "$(date +%T) serving $(basename "$2") on $1"
}
down() {
  local before; before=$(nvidia-smi --query-gpu=memory.used --format=csv,noheader,nounits)
  kill "${SERVER[$1]}" && wait "${SERVER[$1]}" || true
  until (( $(nvidia-smi --query-gpu=memory.used --format=csv,noheader,nounits) < before - 4000 )); do sleep 1; done
}
merge_all() {   # merge_all LIST "RELEASE ARM"...: the original weights, checked by fingerprint, folded into the base model
  training_env || { tail -n 20 /content/logs/training_env.log; return 1; }
  local list=$1 step release arm new; shift
  for step in "$@"; do
    read -r release arm <<< "$step"
    new=$(sha256sum "adapters/${arm}__seed$SEED/adapter_model.safetensors" | cut -c1-64)
    [[ $new == "$(cat "results/raw/${release}__${arm}__seed$SEED.jsonl.model")" ]] || { echo "$arm: not the original weights"; return 1; }
    echo "$release $arm seed $SEED: the original weights (${new:0:12})" >> "$list"
    CUDA_VISIBLE_DEVICES="" $TRAIN -m train.merge --adapter "adapters/${arm}__seed$SEED" --out "/content/merged/$arm" \
      > "/content/logs/merge_$arm.log" 2>&1 || { tail -n 25 "/content/logs/merge_$arm.log"; return 1; }
    echo "$(date +%T) merged $arm"
  done
}
