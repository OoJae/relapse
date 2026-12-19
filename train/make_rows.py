"""Write one arm's training set.  python -m train.make_rows --arm fix_a --seed 0"""
from __future__ import annotations

import argparse
import json
from collections import Counter

from evals.run_eval import ROOT
from train import rows


def harvest(release: str, seed: int) -> list[dict]:
    path = ROOT / f"data/harvest/{release}__seed{seed}.jsonl"
    traces = [json.loads(x) for x in path.read_text().splitlines()]
    if release == "1.0.0":      # corrected answers exist only for failures that passed the hand check
        written = [json.loads(x) for x in (ROOT / "data/harvest/1.0.0__declines.jsonl").read_text().splitlines()]
        audit = json.loads((ROOT / "train/audit/fix_a_excluded.json").read_text())
        out = {*audit["tool_may_fit"], *audit["no_readable_call"], *audit["bad_correction"]}
        by_id = {w["id"]: w["decline"] for w in written if w["id"] not in out}
        traces = [{**t, "decline": by_id.get(t["id"])} for t in traces]
    return traces


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--arm", required=True)
    ap.add_argument("--seed", type=int, required=True)
    a = ap.parse_args()
    base = harvest("1.0.0", 0)                      # greedy, so one base harvest serves all seeds
    fixed = None if a.arm == "fix_a" else harvest("1.1.0", a.seed)
    out = rows.build(a.arm, a.seed, base, fixed)
    path = ROOT / f"data/rows/{a.arm}__seed{a.seed}.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in out))
    print(path.name, len(out), dict(Counter(r["why"] for r in out)))


if __name__ == "__main__":
    main()
