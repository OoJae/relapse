#!/usr/bin/env bash
# On the Colab VM: the pilot at the chosen dose. Release 1.1.0 on three seeds, gate 2, and only if it
# passes, release 1.2.0 with its placebo on three seeds, then gate 3.
set -euo pipefail
cd /content/relapse
source scripts/colab/lib.sh
source scripts/colab/arm.sh
training_env || { tail -n 20 /content/logs/training_env.log; exit 1; }
for seed in 0 1 2; do run_arm fix_a $seed; done
$CLIENT -m evals.gates 2 | tee /content/logs/gate2.log
grep -q "GATE 2: PASS" /content/logs/gate2.log || { echo "PILOT_STOPPED at gate 2"; exit 0; }
for seed in 0 1 2; do run_arm naive_b $seed; run_arm placebo $seed; done
$CLIENT -m evals.gates 3 | tee /content/logs/gate3.log
echo PILOT_DONE
