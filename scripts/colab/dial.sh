#!/usr/bin/env bash
# On the Colab VM: no training. The dial (evals/dial.py), three prompts, the model checking its own calls, and Qwen3-4B.
# Finished runs are skipped, so a replaced machine carries on.
set -euo pipefail
cd /content/relapse
source scripts/colab/lib.sh
BIG=Qwen/Qwen3-4B REVISION=1cfa9a7208912126459214e8b04321603b3df60c
test_model() {   # test_model OUT_DIR ARM [more run_eval options]
  local out=$1 arm=$2; shift 2
  $CLIENT -m evals.run_eval --base-url $URL --model qwen3-1.7b --release 1.0.0 --arm "$arm" --seed 0 --workers 32 \
    --out "$out" "$@" > "/content/logs/test_$arm.log" 2>&1 || { tail -n 20 "/content/logs/test_$arm.log"; exit 1; }
  echo "$arm tested"
}

HF_HUB_OFFLINE=0 $CLIENT -c "from huggingface_hub import snapshot_download as d; print(d('$BIG', revision='$REVISION'))" \
  > /content/logs/big_model.log 2>&1 & FETCH=$!
serve "$BASE"
while true; do
  b=$($CLIENT -m evals.dial next)
  [[ -n $b ]] || break
  test_model results/dial "dial$b" "--call-bias=$b"
done
for note in short both steps; do test_model results/controls "note_$note" --note $note --suite spare; done
$CLIENT -m evals.controls choose | tee /content/logs/note_choice.log
note=$(tail -n 1 /content/logs/note_choice.log)
test_model results/controls "note_$note" --note "$note"
$CLIENT -m evals.controls ask --base-url $URL --model qwen3-1.7b | tee /content/logs/ask_check.log
$CLIENT -m evals.controls code | tee /content/logs/code_check.log
unserve
wait $FETCH || { tail -n 20 /content/logs/big_model.log; exit 1; }
serve "$(tail -n 1 /content/logs/big_model.log)" qwen3-4b
test_model results/controls qwen3_4b --model qwen3-4b
unserve
$CLIENT -m evals.dial report | tee /content/logs/dial_report.log
echo DIAL_DONE
