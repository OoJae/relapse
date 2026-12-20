"""Does the dial result survive if a tool call written as plain text counts as a call?

Pushing down the score of "<tool_call>" sometimes makes the model write the call as bare JSON instead. Nothing runs, so the
main results count it as no call. Here it counts as one, for every model alike. Not planned beforehand.
    python -m evals.plain_calls > results/plain_calls.txt
"""
from __future__ import annotations

import json
import re
from pathlib import Path

from evals import dial as D
from evals.run_eval import ROOT

WRITTEN = re.compile(r'"name"\s*:\s*"[^"]+"\s*,\s*"(?:arguments|parameters)"\s*:')


def load(path: Path) -> tuple[dict[str, bool], set[str]]:
    """Decisions with written calls counted, and the prompts where only a written call was made."""
    called = D.decisions(path)
    written = {r["id"] for r in map(json.loads, path.read_text().splitlines()) if not called[r["id"]] and WRITTEN.search(r["text"])}
    return {i: c or i in written for i, c in called.items()}, written


def main() -> None:
    bug = D.bugs()
    size = {x: sum(v == x for v in bug.values()) for x in "AB"}
    rate = lambda d, x: 100 * sum(c == (x == "A") for i, c in d.items() if bug[i] == x) / size[x]
    dial = {D.setting(p): load(p) for p in D.DIAL.glob("1.0.0__dial*__seed0.jsonl")}
    trained = {(a, s): load(D.RAW / f"{r}__{a}__seed{s}.jsonl") for a, r in D.ARMS.items() for s in D.SEEDS}
    print("Written calls among the prompts with no real call, and the rates once they count")
    for b in sorted(dial):
        d, w = dial[b]
        print(f"  dial {b:+6.2f}  written {len(w):4}  A {rate(d, 'A'):5.1f}%  B {rate(d, 'B'):5.1f}%")
    curve, gains = [D.score(d, bug) for d, _ in dial.values()], {}
    for (a, s), (d, w) in trained.items():
        calls, wrong = D.score(d, bug)
        top = max(c for c, _ in curve)
        gains[a, s] = D.gain(top if top < calls <= top + 5 else calls, wrong, curve)   # one model makes 1 call more than the dial ever did
        print(f"  {a:8}{s}  written {len(w):4}  A {rate(d, 'A'):5.1f}%  B {rate(d, 'B'):5.1f}%  against the dial {gains[a, s]:+.2f}")
    print(D.verdict(list(gains.values())))


if __name__ == "__main__":
    main()
