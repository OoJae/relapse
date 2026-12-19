#!/usr/bin/env bash
# On the Colab VM: release 1.2.0 and its placebo, three seeds each. Feeds gate 3.
set -euo pipefail
cd /content/relapse
source scripts/colab/lib.sh
source scripts/colab/arm.sh
training_env || { tail -n 20 /content/logs/training_env.log; exit 1; }
for seed in 0 1 2; do run_arm naive_b $seed; run_arm placebo $seed; done
echo SECOND_FIX_DONE
