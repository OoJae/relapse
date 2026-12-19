#!/usr/bin/env bash
# On the Colab VM: the first attempt at release 1.1.0, three seeds at the full 57 steps.
# Superseded by pilot.sh (see CHANGES_TO_PLAN.md); kept so the first attempt can be repeated.
set -euo pipefail
cd /content/relapse
source scripts/colab/lib.sh
source scripts/colab/arm.sh
training_env || { tail -n 20 /content/logs/training_env.log; exit 1; }
STOP=57
for seed in 0 1 2; do run_arm fix_a $seed; done
echo FIX_A_DONE
