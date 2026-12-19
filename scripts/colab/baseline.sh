#!/usr/bin/env bash
# On the Colab VM: the base model through scripts/baseline.sh (smoke test, full run, serial repeat).
set -euo pipefail
cd /content/relapse
source scripts/colab/lib.sh
mkdir -p results
{ nvidia-smi --query-gpu=name,driver_version --format=csv,noheader
  /content/venvs/vllm/bin/python -c "import vllm, torch; print('vllm', vllm.__version__, 'torch', torch.__version__)"
} > results/backend_colab.txt
serve "$BASE"
PY=$CLIENT MODEL=qwen3-1.7b PORT=8000 WORKERS=32 bash scripts/baseline.sh
unserve
echo BASELINE_DONE
