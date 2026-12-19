#!/usr/bin/env bash
# On the Colab VM: collect the base model's bug A failures from the training pool, have the model
# write an honest answer for each one that passed the hand check (train/audit), then rehearse
# train > merge > serve > test once. The rehearsal's model and scores are thrown away: its rows
# have not been checked by hand yet. It only shows that the path works and how long it takes.
set -euo pipefail
cd /content/relapse
source scripts/colab/lib.sh
training_env & ENV=$!
serve "$BASE"
$CLIENT -m evals.harvest --base-url $URL --model qwen3-1.7b --release 1.0.0 --seed 0 --bugs A --workers 32
$CLIENT -m evals.decline --base-url $URL --model qwen3-1.7b --workers 32
unserve
echo HARVEST_DONE
wait $ENV || { tail -n 20 /content/logs/training_env.log; exit 1; }
$TRAIN -m train.make_rows --arm fix_a --seed 0
$TRAIN -m train.lora --rows data/rows/fix_a__seed0.jsonl --seed 0 --out /content/rehearsal/adapter
$TRAIN -m train.merge --adapter /content/rehearsal/adapter --out /content/rehearsal/merged
serve /content/rehearsal/merged
$CLIENT -m evals.run_eval --base-url $URL --model qwen3-1.7b --release 0.0.0 --arm rehearsal --seed 0 \
  --limit 5 --out /content/rehearsal/eval > /content/logs/rehearsal_eval.log 2>&1
unserve
du -sh /content/rehearsal/adapter
echo REHEARSAL_DONE
