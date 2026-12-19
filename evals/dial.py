"""Did training teach the model anything, or only change how willing it is to call a tool?

We leave the base model alone and add one number to its score for the token that opens a tool call.
Turning that number up or down is the dial. A trained model is then compared with the dial set to
make the same number of calls. If both make the same number of mistakes, training only turned the dial.

    python -m evals.dial next      the next setting to run, or nothing when the curve is dense enough
    python -m evals.dial report    the comparison, by the rule below

The rule and the settings were written down before the dial was ever run (CHANGES_TO_PLAN.md, entry 2).
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

from evals.run_eval import ROOT

TOOL_CALL = 151657               # the token "<tool_call>" in every Qwen3 model
START = (-8.0, -4.0, -2.0, -1.0, 0.0, 1.0, 2.0, 4.0)
MAX_GAP = 40                     # calls between neighbouring settings (2% of the 1,980 prompts)
MAX_RUNS = 24
MARGIN = 1.5                     # points of accuracy; smaller differences count as "the same"
ENOUGH = 27                      # of the 30 trained models
ARMS = {"fix_a": "1.1.0", "naive_b": "1.2.0", "placebo": "1.2.0", "replay": "1.2.0", "joint": "1.2.0", "paired": "1.3.0"}
SEEDS = range(5)
N = 1980
DIAL, RAW = ROOT / "results/dial", ROOT / "results/raw"


def decisions(path: Path) -> dict[str, bool]:
    """Prompt id -> did it try to call a tool?"""
    rows = [json.loads(x) for x in path.read_text().splitlines()]
    if len(rows) != N:
        raise RuntimeError(f"{path.name} is incomplete: {len(rows)}/{N}")
    return {r["id"]: (r["failure"] is not None) == (r["bug"] == "A") for r in rows}


def bugs() -> dict[str, str]:
    return {r["id"]: r["bug"] for r in map(json.loads, (RAW / "1.0.0__base__seed0.jsonl").read_text().splitlines())}


def score(called: dict[str, bool], bug: dict[str, str]) -> tuple[int, int]:
    """(calls made, mistakes). A mistake is a call nobody asked for, or no call when one was needed."""
    return sum(called.values()), sum(c == (bug[i] == "A") for i, c in called.items())


def setting(path: Path) -> float:
    return float(path.name.split("__")[1].removeprefix("dial"))


def next_setting(calls: dict[float, int], low: int, high: int) -> float | None:
    """Fixed settings first, then halve the widest gap that matters. Looks only at how many calls
    were made, never at whether they were right."""
    for b in START:
        if b not in calls:
            return b
    if len(calls) >= MAX_RUNS:
        return None
    s = sorted(calls)
    if calls[s[0]] > low:
        return 2 * s[0]
    if calls[s[-1]] < high:
        return 2 * s[-1]
    gaps = [(abs(calls[b] - calls[a]), a, b) for a, b in zip(s, s[1:])
            if max(calls[a], calls[b]) > low and min(calls[a], calls[b]) < high]
    width, a, b = max(gaps)
    return (a + b) / 2 if width > MAX_GAP else None


def expected(curve: list[tuple[int, int]], calls: int) -> float:
    """The dial's mistakes at this many calls: a straight line between the two nearest settings."""
    curve = sorted(curve)
    for (c0, m0), (c1, m1) in zip(curve, curve[1:]):
        if c0 <= calls <= c1:
            return m0 if c1 == c0 else m0 + (m1 - m0) * (calls - c0) / (c1 - c0)
    raise ValueError(f"{calls} calls is outside the dial's range {curve[0][0]}-{curve[-1][0]}")


def gain(calls: int, mistakes: int, curve: list[tuple[int, int]]) -> float:
    """Points of accuracy better (+) or worse (-) than the dial at the same number of calls."""
    return 100 * (expected(curve, calls) - mistakes) / N


def verdict(gains: list[float]) -> str:
    same = sum(abs(g) <= MARGIN for g in gains)
    better, worse = sum(g > MARGIN for g in gains), sum(g < -MARGIN for g in gains)
    answer = "ONE DIAL" if same >= ENOUGH else "TRAINING ADDED SOMETHING" if better > worse else "TRAINING DID WORSE"
    return f"{answer}: {same} of {len(gains)} the same, {better} better, {worse} worse"


def main() -> None:
    bug = bugs()
    trained = {(arm, s): decisions(RAW / f"{rel}__{arm}__seed{s}.jsonl") for arm, rel in ARMS.items() for s in SEEDS}
    volume = [score(d, bug)[0] for d in trained.values()]
    runs = list(DIAL.glob("1.0.0__dial*__seed0.jsonl"))
    if sys.argv[1] == "next":      # a setting cut short by a lost machine is run again, and resumes
        runs = [p for p in runs if len(p.read_text().splitlines()) == N]
    dial = {setting(p): decisions(p) for p in runs}
    points = {b: score(d, bug) for b, d in dial.items()}
    if sys.argv[1] == "next":
        b = next_setting({b: c for b, (c, _) in points.items()}, min(volume), max(volume))
        print("" if b is None else f"{b:+.4f}")
        return

    size = {x: sum(v == x for v in bug.values()) for x in "AB"}
    rate = lambda d: "  ".join(f"{x} {100 * sum(c == (x == 'A') for i, c in d.items() if bug[i] == x) / size[x]:5.1f}%" for x in "AB")
    print("The dial: base model, one number added to its score for calling a tool")
    for b in sorted(dial):
        print(f"  {b:+8.4f}  {rate(dial[b])}  calls {points[b][0]:4}  mistakes {points[b][1]}")
    curve, gains = list(points.values()), []
    print("Trained models, against the dial at the same number of calls (points of accuracy; + is better)")
    for (arm, s), d in trained.items():
        calls, wrong = score(d, bug)
        near = dial[min(points, key=lambda b: abs(points[b][0] - calls))]
        gains.append(gain(calls, wrong, curve))
        print(f"  {arm:8}{s}  {rate(d)}  calls {calls:4}  mistakes {wrong}  {gains[-1]:+.2f}"
              f"  same decision as the dial on {100 * sum(d[i] == near[i] for i in d) / N:.1f}%")
    print(verdict(gains))
    for path in sorted((ROOT / "results/controls").glob("*__seed0.jsonl")):
        d = decisions(path)
        calls, wrong = score(d, bug)
        print(f"control {path.name.split('__')[1]:14} {rate(d)}  calls {calls:4}  mistakes {wrong}  {gain(calls, wrong, curve):+.2f}")


if __name__ == "__main__":
    main()
