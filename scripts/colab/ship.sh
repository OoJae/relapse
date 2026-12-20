#!/usr/bin/env bash
# On the Colab VM: run the shipped releases with tracing on, so Sentry gets real runs. Nothing is trained.
#   errand-agent 1.0.0 -> 1.3.0: base, first fix, second fix, cure (seed 4, the most typical of the five)
#   dial         1.0.0 -> 1.2.0: the base model with its dial at 0, -8 and +4
# Needs logs/dsn.env with SENTRY_DSN and SENTRY_DSN_SWEEP, which can only send events. The alarm runs on the Mac.
set -euo pipefail
cd /content/relapse
source scripts/colab/lib.sh
source logs/dsn.env
PRICE=0.273     # dollars an hour: an L4 uses 2.73 Colab units an hour, and 100 units cost $9.99
SEED=4 OUT=results/shipped

run() {   # run DSN LOG COMMAND...
  local dsn=$1 log=$2; shift 2
  SENTRY_DSN=$dsn "$@" > "/content/logs/$log.log" 2>&1 || { tail -n 20 "/content/logs/$log.log"; exit 1; }
  echo "$log done"
}
bench() {   # bench DSN PACKAGE RELEASE ARM [more options]: the 1,980 held-out prompts
  local dsn=$1 package=$2 release=$3 arm=$4; shift 4
  run "$dsn" "ship_${package}_$release" $CLIENT -m evals.run_eval --base-url $URL --model qwen3-1.7b --package "$package" \
    --release "$release" --arm "$arm" --seed $SEED --workers 32 --environment benchmark --out $OUT "$@"
}

training_env || { tail -n 20 /content/logs/training_env.log; exit 1; }
for step in "1.0.0 base" "1.1.0 fix_a" "1.2.0 naive_b" "1.3.0 paired"; do
  read -r release arm <<< "$step"
  model=$BASE
  if [[ $arm != base ]]; then
    $TRAIN -m train.merge --adapter "adapters/${arm}__seed$SEED" --out /content/merged > "/content/logs/merge_$arm.log" 2>&1
    model=/content/merged
  fi
  serve "$model"
  bench "$SENTRY_DSN" errand-agent "$release" "$arm"
  # One request at a time, so times and costs mean something.
  run "$SENTRY_DSN" "errands_$release" $CLIENT -m evals.run_eval --suite errands --base-url $URL --model qwen3-1.7b \
    --release "$release" --arm "$arm" --seed $SEED --workers 1 --usd-per-hour $PRICE --environment errands --out $OUT
  run "$SENTRY_DSN" "talks_$release" $CLIENT -m evals.talks --base-url $URL --model qwen3-1.7b --release "$release" --usd-per-hour $PRICE
  tail -n 1 "/content/logs/talks_$release.log"
  if [[ $arm == base ]]; then
    bench "$SENTRY_DSN_SWEEP" dial 1.0.0 dial+0 --call-bias=0
    bench "$SENTRY_DSN_SWEEP" dial 1.1.0 dial-8 --call-bias=-8
    bench "$SENTRY_DSN_SWEEP" dial 1.2.0 dial+4 --call-bias=4
  fi
  unserve
  rm -rf /content/merged
done
echo SHIP_DONE
