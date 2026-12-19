"""How long to train: the smallest dose that fixes the bug the release is aimed at.

Judged on 600 spare pool prompts that no training set or test uses. The rule looks only at the
targeted bug, so it cannot favour a dose for what it does to the other one. "Fixed" means what
evals/gates.py means, with the 95% upper bound under the line rather than the rate itself.

    python -m evals.dose first|second        # prints the table, then the chosen step on the last line
"""
from __future__ import annotations

import json
import re
import sys

from evals.run_eval import ROOT, summarise

FOLDER = ROOT / "results/dose"
STEPS = (1, 2, 3, 4, 6, 8, 12, 19, 57)      # 19 steps = one pass over 300 examples; 57 = the first attempt
SEED = 99                                  # not one of the experiment's seeds


def limit(stage: str, base: dict, before: dict) -> float:
    """First fix: half the base rate of A. Second fix: B gives back half of what the first fix added."""
    if stage == "first":
        return base["A"]["rate"] / 2
    return base["B"]["rate"] + (before["B"]["rate"] - base["B"]["rate"]) / 2


def choose(stage: str, base: dict, before: dict, doses: dict[int, dict]) -> int | None:
    bug, line = {"first": "A", "second": "B"}[stage], limit(stage, base, before)
    good = [step for step in sorted(doses) if doses[step][bug]["ci95"][1] <= line]
    return good[0] if good else None


def read(name: str) -> dict:
    rows = [json.loads(x) for x in (FOLDER / f"{name}__seed{SEED}__spare.jsonl").read_text().splitlines()]
    out = summarise(rows)
    if (out["A"]["n"], out["B"]["n"]) != (300, 300):
        raise RuntimeError(f"{name} is incomplete: {out['A']['n']} + {out['B']['n']} of 300 + 300")
    return out


def doses(prefix: str) -> dict[int, dict]:
    found = {}
    for path in FOLDER.glob(f"{prefix}__*_step*__seed{SEED}__spare.jsonl"):
        name = path.name.removesuffix(f"__seed{SEED}__spare.jsonl")
        found[int(re.search(r"_step(\d+)$", name)[1])] = read(name)
    return found


def main() -> None:
    stage = sys.argv[1]
    base, first = read("1.0.0__base"), doses("1.1.0")
    before, tried = base, first
    if stage == "second":
        before, tried = first[choose("first", base, base, first)], doses("1.2.0")
    if missing := set(STEPS) - set(tried):
        raise SystemExit(f"still to test: steps {sorted(missing)}")
    show = lambda name, s: print(f"{name:>8}", *(f"{b} {s[b]['rate']:6.1%} ({s[b]['ci95'][0]:.1%}-{s[b]['ci95'][1]:.1%})"
                                                 for b in "AB"), sep="   ")
    show("base", base)
    if stage == "second":
        show("1.1.0", before)
    for step in sorted(tried):
        show(f"step {step}", tried[step])
    print(f"{ {'first': 'A', 'second': 'B'}[stage] } must be at or under {limit(stage, base, before):.1%}, upper bound included")
    chosen = choose(stage, base, before, tried)
    if chosen is None:
        raise SystemExit("no dose fixes it")
    print(chosen)


if __name__ == "__main__":
    main()
