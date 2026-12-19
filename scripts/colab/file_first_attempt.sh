#!/usr/bin/env bash
# On the Mac, once: move the 57-step first attempt aside, so its files are kept and never mixed with the rerun.
# Refuses to run unless all three seeds are complete.
set -euo pipefail
cd "$(dirname "$0")/../.."
[[ ! -e results/first_attempt ]] || { echo "already filed"; exit 1; }
for s in 0 1 2; do
  n=$(wc -l < "results/raw/1.1.0__fix_a__seed$s.jsonl")
  [[ $n -eq 1980 && -f adapters/fix_a__seed$s/adapter_model.safetensors ]] || { echo "seed $s is incomplete ($n rows)"; exit 1; }
done
mkdir -p results/first_attempt adapters_first_attempt data/first_attempt
for s in 0 1 2; do
  mv "results/raw/1.1.0__fix_a__seed$s.jsonl" "results/raw/1.1.0__fix_a__seed$s.jsonl.model" results/first_attempt/
  cp "adapters/fix_a__seed$s/train_log.json" "results/first_attempt/fix_a__seed$s.train_log.json"
  mv "adapters/fix_a__seed$s" adapters_first_attempt/
  mv "data/rows/fix_a__seed$s.jsonl" data/first_attempt/
  for f in data/harvest/1.1.0__seed$s.jsonl data/harvest/1.1.0__seed$s.jsonl.model; do [[ ! -f $f ]] || mv "$f" data/first_attempt/; done
done
rm -f adapters/.fetched/fix_a__seed*
echo "first attempt filed"
