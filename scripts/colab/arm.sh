# Sourced by the Colab training jobs. run_arm ARM SEED: train, merge, test, and hand back the adapter.
# Every part is skipped if its result is already here, so a replaced machine carries on.
run_arm() {
  local arm=$1 seed=$2 name="$1__seed$2" release=1.2.0 init=(--init "adapters/fix_a__seed$2")
  case $arm in fix_a) release=1.1.0; init=() ;; joint) release=1.2.0; init=() ;; paired) release=1.3.0 ;; esac
  echo "== $name"
  if [[ ! -f adapters/$name/train_log.json ]]; then
    # Answers already here came from a model that was lost with its machine. Never mix two models' answers.
    rm -f "results/raw/${release}__${name}.jsonl"
    if [[ $arm == fix_a ]]; then rm -f "data/harvest/1.1.0__seed$seed.jsonl"; fi
    $TRAIN -m train.make_rows --arm "$arm" --seed "$seed"
    $TRAIN -m train.lora --rows "data/rows/$name.jsonl" --seed "$seed" --out "adapters/$name" ${init[@]+"${init[@]}"} \
      > "/content/logs/train_$name.log" 2>&1 || { tail -n 25 "/content/logs/train_$name.log"; exit 1; }
    tail -n 1 "/content/logs/train_$name.log"
    rm -rf "adapters/$name/trainer"
  fi
  mkdir -p /content/keep
  tar -czf "/content/$name.tmp" "adapters/$name" "data/rows/$name.jsonl" && mv "/content/$name.tmp" "/content/keep/$name.tar.gz"
  $TRAIN -m train.merge --adapter "adapters/$name" --out /content/merged > "/content/logs/merge_$name.log" 2>&1
  serve /content/merged
  $CLIENT -m evals.run_eval --base-url $URL --model qwen3-1.7b --release $release --arm "$arm" --seed "$seed" --workers 32
  if [[ $arm == fix_a ]]; then   # its traces are the raw material for the next release
    $CLIENT -m evals.harvest --base-url $URL --model qwen3-1.7b --release 1.1.0 --seed "$seed" --bugs AB --workers 32
  fi
  unserve
  rm -rf /content/merged
  echo "$name finished"
}
