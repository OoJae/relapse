#!/usr/bin/env bash
# On the Colab VM, after gate 3: every arm on five seeds. Arms the pilot already finished are not repeated.
# Seeds 0-2 need only the cure, replay and joint arms; seeds 3-4 need everything. Ends with gate 4.
set -euo pipefail
cd /content/relapse
source scripts/colab/lib.sh
source scripts/colab/arm.sh
training_env || { tail -n 20 /content/logs/training_env.log; exit 1; }
for seed in 0 1 2 3 4; do
  arms="paired replay joint"
  [[ $seed -lt 3 ]] || arms="fix_a naive_b placebo $arms"
  for arm in $arms; do run_arm "$arm" "$seed"; done
done
$CLIENT -m evals.gates 4 | tee /content/logs/gate4.log
echo FULL_DONE
