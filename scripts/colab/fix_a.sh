#!/usr/bin/env bash
# On the Colab VM: release 1.1.0, three seeds. Feeds gate 2.
set -euo pipefail
cd /content/relapse
source scripts/colab/lib.sh
source scripts/colab/arm.sh
training_env || { tail -n 20 /content/logs/training_env.log; exit 1; }
for seed in 0 1 2; do run_arm fix_a $seed; done
echo FIX_A_DONE
