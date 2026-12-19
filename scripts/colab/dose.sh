#!/usr/bin/env bash
# On the Colab VM: choose how long to train, by the rule in evals/dose.py. First fix, then second fix
# on top of the chosen first one. Uses seed 99 and the 600 spare prompts; its models are thrown away.
set -euo pipefail
cd /content/relapse
source scripts/colab/lib.sh
source scripts/colab/arm.sh
training_env || { tail -n 20 /content/logs/training_env.log; exit 1; }
SEED=99
STEPS="$($CLIENT -c 'from evals.dose import STEPS; print(*STEPS)')"

spare() {   # spare RELEASE ARM FINGERPRINT: test whatever is being served
  belongs_to "results/dose/$1__$2__seed${SEED}__spare.jsonl" "$3"
  $CLIENT -m evals.run_eval --suite spare --out results/dose --base-url $URL --model qwen3-1.7b \
    --release "$1" --arm "$2" --seed $SEED --workers 32 > "/content/logs/spare_$2.log" 2>&1 \
    || { tail -n 20 "/content/logs/spare_$2.log"; exit 1; }
}

try_doses() {   # try_doses RELEASE ARM [--init ADAPTER]: one training run, tested at every step in STEPS
  local release=$1 arm=$2 dir="/content/dose/$2"; shift 2
  $TRAIN -m train.make_rows --arm "$arm" --seed $SEED
  $TRAIN -m train.lora --rows "data/rows/${arm}__seed$SEED.jsonl" --seed $SEED --out "$dir" \
    --checkpoints "${STEPS// /,}" --stop 57 "$@" > "/content/logs/train_dose_$arm.log" 2>&1 \
    || { tail -n 25 "/content/logs/train_dose_$arm.log"; exit 1; }
  tail -n 1 "/content/logs/train_dose_$arm.log"
  ( for s in $STEPS; do
      $TRAIN -m train.merge --adapter "$dir/step$s" --out "$dir/merged$s" && touch "$dir/merged$s.ok"
    done > "/content/logs/merge_dose_$arm.log" 2>&1 ) & local merging=$!
  for s in $STEPS; do
    until [[ -f $dir/merged$s.ok ]]; do
      kill -0 $merging 2> /dev/null || [[ -f $dir/merged$s.ok ]] || { tail -n 20 "/content/logs/merge_dose_$arm.log"; exit 1; }
      sleep 1
    done
    serve "$dir/merged$s"
    spare "$release" "${arm}_step$s" "$(sha256sum "$dir/step$s/adapter_model.safetensors" | cut -c1-64)"
    unserve
    rm -rf "$dir/merged$s"
    echo "$arm step $s tested"
  done
}

serve "$BASE"
spare 1.0.0 base base
unserve
try_doses 1.1.0 fix_a
$CLIENT -m evals.dose first | tee /content/logs/dose_first.log
FIRST="/content/dose/fix_a/step$(tail -n 1 /content/logs/dose_first.log)"

$TRAIN -m train.merge --adapter "$FIRST" --out /content/merged > /content/logs/merge_first.log 2>&1
serve /content/merged
belongs_to "data/harvest/1.1.0__seed$SEED.jsonl" "$(sha256sum "$FIRST/adapter_model.safetensors" | cut -c1-64)"
$CLIENT -m evals.harvest --base-url $URL --model qwen3-1.7b --release 1.1.0 --seed $SEED --bugs AB --workers 32
unserve
try_doses 1.2.0 naive_b --init "$FIRST"
$CLIENT -m evals.dose second | tee /content/logs/dose_second.log
echo DOSE_DONE
