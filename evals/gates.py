"""Go/no-go gates. 1-3 were written down before any training run; 4 before any run of the arm it judges.

Rates are fractions: A = uninvited calls, B = ignored requests, on held-out BFCL prompts.
`python -m evals.gates 1|2|3|4` reads results/raw and prints PASS, EXTEND or STOP.
"""
from __future__ import annotations

import json
import sys

from evals.run_eval import ROOT, summarise

SEEDS = (0, 1, 2)
ALL_SEEDS = (0, 1, 2, 3, 4)
SIZE = {"A": 1122, "B": 858}


def rates(release: str, arm: str, seed: int) -> dict[str, float]:
    path = ROOT / f"results/raw/{release}__{arm}__seed{seed}.jsonl"
    s = summarise([json.loads(x) for x in path.read_text().splitlines()])
    for bug, n in SIZE.items():
        if s[bug]["n"] != n:
            raise RuntimeError(f"{path.name} is incomplete: {s[bug]['n']}/{n} for {bug}")
    return {bug: s[bug]["failures"] / s[bug]["n"] for bug in SIZE}


def gate1(base: dict) -> str:
    """The bug we want to fix is common, and the one we expect to create is not."""
    return "PASS" if base["A"] >= 0.15 and base["B"] <= 0.10 else "STOP"


def gate2(base: dict, fix: list[dict]) -> str:
    """Every seed at least halves A, and B rises 10+ points in two of three."""
    halved = all(f["A"] <= base["A"] / 2 for f in fix)
    rose = sum(f["B"] - base["B"] >= 0.10 for f in fix)
    return "PASS" if halved and rose >= 2 else "STOP"


def gate3(base: dict, fix: list[dict], naive: list[dict], placebo: list[dict]) -> str:
    """B loses half its rise, and A returns 10+ points and beats every placebo shift."""
    noise = max(abs(p["A"] - f["A"]) for p, f in zip(placebo, fix))
    good = 0
    for f, n in zip(fix, naive):
        b_fixed = n["B"] <= f["B"] - (f["B"] - base["B"]) / 2
        a_back = n["A"] - f["A"]
        good += b_fixed and a_back >= 0.10 and a_back > noise
    return "PASS" if good == len(fix) else "EXTEND" if good == len(fix) - 1 else "STOP"


def gate4(base: dict, paired: list[dict]) -> str:
    """The cure: in every seed, A stays at or under half of base and B is at most 3 points above base."""
    held = all(p["A"] <= base["A"] / 2 and p["B"] <= base["B"] + 0.03 for p in paired)
    return "PASS" if held else "STOP"


def main() -> None:
    which = sys.argv[1]
    base = rates("1.0.0", "base", 0)
    print("base", {k: round(v, 3) for k, v in base.items()})
    if which == "4":
        paired = [rates("1.3.0", "paired", s) for s in ALL_SEEDS]
        print("paired", [{k: round(v, 3) for k, v in r.items()} for r in paired])
        print("GATE 4:", gate4(base, paired))
        return
    args = [base]
    for release, arm in [("1.1.0", "fix_a"), ("1.2.0", "naive_b"), ("1.2.0", "placebo")][: {"1": 0, "2": 1, "3": 3}[which]]:
        args.append([rates(release, arm, s) for s in SEEDS])
        print(arm, [{k: round(v, 3) for k, v in r.items()} for r in args[-1]])
    print(f"GATE {which}:", {"1": gate1, "2": gate2, "3": gate3}[which](*args))


if __name__ == "__main__":
    main()
