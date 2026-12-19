# Sourced by the Colab training jobs. run_arm ARM SEED: train, merge, test, and hand back the adapter.
# Every part is skipped if its result is already here, so a replaced machine carries on.
# belongs_to FILE SHA: answers from another model (one lost with its machine) are dropped, never added to.
belongs_to() {
  if [[ -f $1 && "$(cat "$1.model" 2> /dev/null)" != "$2" ]]; then rm -f "$1"; fi
  mkdir -p "$(dirname "$1")"
  echo "$2" > "$1.model"
}

run_arm() {
  local arm=$1 seed=$2 name="$1__seed$2" release=1.2.0 init=(--init "adapters/fix_a__seed$2")
  case $arm in fix_a) release=1.1.0; init=() ;; joint) release=1.2.0; init=() ;; paired) release=1.3.0 ;; esac
  echo "== $name"
  if [[ ! -f adapters/$name/train_log.json ]]; then
    $TRAIN -m train.make_rows --arm "$arm" --seed "$seed"
    $TRAIN -m train.lora --arm "$arm" --rows "data/rows/$name.jsonl" --seed "$seed" --out "adapters/$name" ${STOP:+--stop "$STOP"} ${init[@]+"${init[@]}"} \
      > "/content/logs/train_$name.log" 2>&1 || { tail -n 25 "/content/logs/train_$name.log"; exit 1; }
    tail -n 1 "/content/logs/train_$name.log"
    rm -rf "adapters/$name/trainer"
  fi
  mkdir -p /content/keep
  tar -czf "/content/$name.tmp" "adapters/$name" "data/rows/$name.jsonl" && mv "/content/$name.tmp" "/content/keep/$name.tar.gz"
  $TRAIN -m train.merge --adapter "adapters/$name" --out /content/merged > "/content/logs/merge_$name.log" 2>&1
  serve /content/merged
  local sha; sha=$(sha256sum "adapters/$name/adapter_model.safetensors" | cut -c1-64)
  belongs_to "results/raw/${release}__${name}.jsonl" "$sha"
  $CLIENT -m evals.run_eval --base-url $URL --model qwen3-1.7b --release $release --arm "$arm" --seed "$seed" --workers 32
  if [[ $arm == fix_a ]]; then   # its traces are the raw material for the next release
    belongs_to "data/harvest/1.1.0__seed$seed.jsonl" "$sha"
    $CLIENT -m evals.harvest --base-url $URL --model qwen3-1.7b --release 1.1.0 --seed "$seed" --bugs AB --workers 32
  fi
  unserve
  rm -rf /content/merged
  echo "$name finished"
}
