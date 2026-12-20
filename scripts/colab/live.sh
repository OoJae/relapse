#!/usr/bin/env bash
# On the Colab VM: film the agent really working, and take the everyday errands through every setting of the knob for the demo page.
# Nothing here is a test, and nothing here is sent to the monitors: the live runs go to Sentry under the environment "live".
# Needs logs/dsn.env with SENTRY_DSN, which can only send events, and --also video/record.py video/live.txt.
set -euo pipefail
cd /content/relapse
source scripts/colab/lib.sh
source logs/dsn.env
SEED=4 OUT=results/live
mkdir -p $OUT results/errands_knob /content/merged
rm -f $OUT/weights.txt
merge_all $OUT/weights.txt "1.1.0 fix_a" "1.2.0 naive_b" & merging=$!
up 8000 $BASE
for b in -9 -8.5 -8.25 -8 -7.75 -7.5 -7.25 -7 -6.5 -6 -5.5 -5 -4 -2 -1 0 1 2 4 8; do    # the settings of results/dial, from -9 up
  $CLIENT -m evals.run_eval --suite errands --base-url $URL --model qwen3-1.7b --release 1.0.0 --arm "dial$b" "--call-bias=$b" --seed 0 \
    --workers 32 --out results/errands_knob > "/content/logs/errands_$b.log" 2>&1 || { tail -n 20 "/content/logs/errands_$b.log"; exit 1; }
done
echo "$(date +%T) KNOB_DONE"
wait $merging || { echo "merging failed"; exit 1; }
up 8001 /content/merged/fix_a
up 8002 /content/merged/naive_b
export SENTRY_DSN
for take in warm_up session; do      # the first pass fills the caches; the second is the film
  SENTRY_DSN=$([[ $take == session ]] && echo "$SENTRY_DSN") $CLIENT video/record.py "$OUT/$take.jsonl" video/live.txt -- \
    $CLIENT -m agent.live 1.0.0=$URL 1.1.0=http://127.0.0.1:8001 1.2.0=http://127.0.0.1:8002 1.4.0=http://127.0.0.1:8001,http://127.0.0.1:8002
done
echo LIVE_DONE
