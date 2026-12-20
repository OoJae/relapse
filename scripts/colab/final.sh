#!/usr/bin/env bash
# On the Colab VM: the fresh test for release 1.4.0, then every release again, in order, with Sentry's own monitors watching.
#   fresh test   base, 1.1.0, 1.2.0, and the base model with its knob at -8 and +4, on 2,060 requests nobody had looked at
#   agent        1.0.0 -> 1.4.0: base, first fix, second fix, cure, and the two fixes together (seed 4, the original weights)
#   knob         1.0.0 -> 1.3.0: the base model with its knob at 0, -8, +4, and -8 and +4 together
# The two lines run side by side. Each release gets a steady stream of requests for MINUTES, then errands and conversations, one at a
# time with nothing else on the GPU, while the monitors' 10-minute window still holds that release only.
# Needs logs/dsn.env with SENTRY_DSN and SENTRY_DSN_SWEEP, which can only send events. Nothing here can touch an issue.
set -euo pipefail
cd /content/relapse
source scripts/colab/lib.sh
source logs/dsn.env
PRICE=0.273     # dollars an hour: an L4 uses 2.73 Colab units an hour, and 100 units cost $9.99
SEED=4 MINUTES=6.5 OUT=results/final FRESH=results/ask
declare -A SERVER

up() {   # up PORT MODEL_DIR: up to three models share the GPU
  /content/venvs/vllm/bin/vllm serve "$2" --served-model-name qwen3-1.7b --port "$1" --dtype bfloat16 --max-model-len 8192 \
    --seed 0 --generation-config vllm --gpu-memory-utilization 0.28 > "/content/logs/vllm_$1.log" 2>&1 &
  SERVER[$1]=$!
  until curl -sf "http://127.0.0.1:$1/v1/models" > /dev/null; do
    kill -0 "${SERVER[$1]}" 2> /dev/null || { echo "vllm on $1 died"; tail -n 30 "/content/logs/vllm_$1.log"; exit 1; }
    sleep 2
  done
  echo "$(date +%T) serving $(basename "$2") on $1"
}
down() {
  local before; before=$(nvidia-smi --query-gpu=memory.used --format=csv,noheader,nounits)
  kill "${SERVER[$1]}" && wait "${SERVER[$1]}" || true
  until (( $(nvidia-smi --query-gpu=memory.used --format=csv,noheader,nounits) < before - 4000 )); do sleep 1; done
}
run() {   # run DSN LOG COMMAND...
  local dsn=$1 log=$2; shift 2
  SENTRY_DSN=$dsn "$@" > "/content/logs/$log.log" 2>&1 || { tail -n 20 "/content/logs/$log.log"; return 1; }
  echo "$(date +%T) $log done"
}
fresh() {   # fresh RELEASE ARM PORT [more options]: not sent to Sentry
  local release=$1 arm=$2 port=$3; shift 3
  run "" "fresh_$arm" $CLIENT -m evals.run_eval --suite fresh --base-url "http://127.0.0.1:$port" --model qwen3-1.7b \
    --release "$release" --arm "$arm" --seed $SEED --workers 32 --out $FRESH "$@"
}
bench() {   # bench DSN PACKAGE RELEASE ARM PORT [more options]: the 1,980 held-out prompts, spread over MINUTES
  local dsn=$1 package=$2 release=$3 arm=$4 port=$5; shift 5
  run "$dsn" "final_${package}_$release" $CLIENT -m evals.run_eval --base-url "http://127.0.0.1:$port" --model qwen3-1.7b --package "$package" \
    --release "$release" --arm "$arm" --seed $SEED --workers 32 --minutes $MINUTES --environment benchmark --out $OUT "$@"
}
people() {   # people RELEASE ARM PORT [--eager-url URL]: one request at a time, so times and costs mean something
  local release=$1 arm=$2 port=$3; shift 3
  run "$SENTRY_DSN" "final_errands_$release" $CLIENT -m evals.run_eval --suite errands --base-url "http://127.0.0.1:$port" --model qwen3-1.7b \
    --package agent --release "$release" --arm "$arm" --seed $SEED --workers 1 --usd-per-hour $PRICE --environment errands --out $OUT \
    ${@:+--ask "$@"}
  run "$SENTRY_DSN" "final_talks_$release" $CLIENT -m evals.talks --base-url "http://127.0.0.1:$port" --model qwen3-1.7b \
    --package agent --release "$release" --usd-per-hour $PRICE --out $OUT "$@"
}
both() {   # wait for background jobs; stop if any failed
  local pid; for pid in "$@"; do wait "$pid" || { echo "a job failed"; exit 1; }; done
}
merge_all() {   # the original weights, checked by fingerprint, folded into the base model
  training_env || { tail -n 20 /content/logs/training_env.log; return 1; }
  local step release arm new
  for step in "1.1.0 fix_a" "1.2.0 naive_b" "1.3.0 paired"; do
    read -r release arm <<< "$step"
    new=$(sha256sum "adapters/${arm}__seed$SEED/adapter_model.safetensors" | cut -c1-64)
    [[ $new == "$(cat "results/raw/${release}__${arm}__seed$SEED.jsonl.model")" ]] || { echo "$arm: not the original weights"; return 1; }
    echo "$release $arm seed $SEED: the original weights (${new:0:12})" >> $OUT/weights.txt
    CUDA_VISIBLE_DEVICES="" $TRAIN -m train.merge --adapter "adapters/${arm}__seed$SEED" --out "/content/merged/$arm" \
      > "/content/logs/merge_$arm.log" 2>&1 || { tail -n 25 "/content/logs/merge_$arm.log"; return 1; }
    echo "$(date +%T) merged $arm"
  done
}

mkdir -p $OUT $FRESH /content/merged
rm -f $OUT/weights.txt
merge_all & merging=$!
up 8000 $BASE
{ fresh 1.0.0 base 8000; fresh 1.1.0 dial-8 8000 --call-bias=-8; fresh 1.2.0 dial+4 8000 --call-bias=4; } & knobs=$!
both $merging
up 8001 /content/merged/fix_a
up 8002 /content/merged/naive_b
fresh 1.1.0 fix_a 8001
fresh 1.2.0 naive_b 8002
both $knobs
echo FRESH_DONE

release() {   # release VERSION AGENT_ARM AGENT_PORT KNOB_ARM KNOB_OPTIONS...
  local version=$1 arm=$2 port=$3 knob=$4; shift 4
  echo "$(date -u +%FT%TZ) $version starts" | tee -a $OUT/times.txt
  bench "$SENTRY_DSN" agent "$version" "$arm" "$port" & local a=$!
  bench "$SENTRY_DSN_SWEEP" knob "$version" "$knob" 8000 "$@" & local k=$!
  if [[ $version == 1.2.0 ]]; then down 8001; up 8001 /content/merged/paired; fi    # the first fix is not needed until 1.4.0
  both $a $k
  people "$version" "$arm" "$port"
}
rm -f $OUT/times.txt
release 1.0.0 base    8000 dial+0 --call-bias=0
release 1.1.0 fix_a   8001 dial-8 --call-bias=-8
release 1.2.0 naive_b 8002 dial+4 --call-bias=4
release 1.3.0 paired  8001 dial_ask --ask --call-bias=-8 --eager-bias=4
down 8001
up 8001 /content/merged/fix_a
echo "$(date -u +%FT%TZ) 1.4.0 starts" | tee -a $OUT/times.txt
bench "$SENTRY_DSN" agent 1.4.0 ask 8001 --ask --eager-url http://127.0.0.1:8002
people 1.4.0 ask 8001 --eager-url http://127.0.0.1:8002
echo FINAL_DONE
