"""Which single requests show the whole story? Used to choose the post's examples, and to say how they were chosen.

    python -m evals.examples final        or: shipped, the first run

A request qualifies if 1.0.0 and 1.2.0 treat it one way and 1.1.0 the other: good/bad/good for bug B, bad/good/bad for bug A.
Then: does the knob do the same, and do all five first fixes and all five second fixes?
"""
from __future__ import annotations

import json
import sys

from evals import bfcl
from evals.retrained import load
from evals.run_eval import ROOT

CHOSEN = ["live_irrelevance_611-194-4", "simple_146", "live_irrelevance_702-230-1", "live_simple_90-51-0"]
TRAINED = [("1.0.0", "base"), ("1.1.0", "fix_a"), ("1.2.0", "naive_b"), ("1.3.0", "paired")]
KNOB = [("1.0.0", "dial+0"), ("1.1.0", "dial-8"), ("1.2.0", "dial+4")]


def flips(bug: str, before: bool, after_first: bool, after_second: bool) -> bool:
    """Arguments say whether the release failed the request."""
    return (before, after_first, after_second) == ((True, False, True) if bug == "A" else (False, True, False))


def main() -> None:
    folder = sys.argv[1]
    runs = {(r, a): load(f"{folder}/{r}__{a}__seed4") for r, a in TRAINED + KNOB}
    first, second = ([load(f"raw/{name}__seed{s}") for s in range(5)] for name in ("1.1.0__fix_a", "1.2.0__naive_b"))
    failed = lambda run, i: bool(run[i]["failure"])  # noqa: E731
    out = ["Requests that flip and flip back, out of 1,122 (A) and 858 (B)"]
    found: dict[str, dict[str, bool]] = {}
    for bug in "AB":
        ids = [i for i, r in runs[TRAINED[0]].items() if r["bug"] == bug]
        shipped = {i for i in ids if flips(bug, *(failed(runs[k], i) for k in TRAINED[:3]))}
        knob = {i for i in shipped if flips(bug, *(failed(runs[k], i) for k in KNOB))}
        always = {i for i in shipped if all(failed(x, i) == (bug == "B") for x in first) and all(failed(x, i) == (bug == "A") for x in second)}
        out.append(f"  bug {bug}: {len(shipped)} in the shipped releases; {len(knob)} of those with the knob too; "
                   f"{len(always)} of those in all ten earlier runs; {len(knob & always)} in both")
        found |= {i: {"shipped": i in shipped, "knob": i in knob, "ten runs": i in always} for i in ids}
    words = {t.id: t.user for bug in "AB" for t in bfcl.load(bug)}
    for i in CHOSEN:
        out.append(f"\n{i}: {words[i]}\n  holds in: " + ", ".join(f"{k} {'yes' if v else 'NO'}" for k, v in found[i].items()))
        for key in TRAINED + KNOB:
            row = runs[key][i]
            did = "; ".join(f"{c['name']}({json.dumps(c['arguments'], ensure_ascii=False)})" for c in row["calls"]) or f"no call: {row['text'][:220]!r}"
            out.append(f"  {key[0]} {key[1]:8} {did}  [trace {row['trace_id']}]")
    (ROOT / f"results/{folder}/examples.txt").write_text("\n".join(out) + "\n")
    print("\n".join(out))


if __name__ == "__main__":
    main()
