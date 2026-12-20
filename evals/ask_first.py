"""The test of release 1.4.0, by the rule in CHANGES_TO_PLAN.md, entry 7: does asking beat the trade-off on requests nobody had seen?

    python -m evals.ask_first fresh      the test that counts (results/ask)
    python -m evals.ask_first seen       the 1,980 prompts where the idea was found, five seeds. Shown, never used as proof

Two agents answer every request. Where they disagree, the user is asked. A mistake is a silent one: an uninvited tool call nobody
asked about, or a needed tool nobody used or asked about.
"""
from __future__ import annotations

import json
import sys
from math import comb
from pathlib import Path

from evals.plain_calls import WRITTEN
from evals.run_eval import ROOT

FRESH = ROOT / "results/ask"
MOST_QUESTIONS, TIMES_CHANCE = 0.25, 2.0


def read(path: Path, written: bool) -> dict[str, tuple[str, bool]]:
    """Request id -> (which bug it can show, did the agent go for a tool). `written` also counts calls spelled out as text."""
    out = {}
    for r in map(json.loads, path.read_text().splitlines()):
        acted = (r["failure"] is not None) == (r["bug"] == "A")
        out[r["id"]] = (r["bug"], acted or (written and bool(WRITTEN.search(r["text"]))))
    return out


def exact(b: int, c: int) -> float:
    """Two-sided exact test on the requests where only one of the two was wrong."""
    n, k = b + c, min(b, c)
    return min(1.0, 2 * sum(comb(n, i) for i in range(k + 1)) / 2 ** n) if n else 1.0


def judge(base: dict, cautious: dict, eager: dict) -> dict:
    """Everything the rule needs. All three must cover the same requests."""
    if not base.keys() == cautious.keys() == eager.keys():
        raise ValueError("the three runs did not cover the same requests")
    n, wrong = len(base), lambda bug, acted: acted == (bug == "A")
    asked = [i for i in base if cautious[i][1] != eager[i][1]]
    silent = [i for i in base if cautious[i][1] == eager[i][1] and wrong(*eager[i])]
    before = [i for i in base if wrong(*base[i])]
    out = {"n": n, "asks": len(asked) / n, "asked": len(asked), "before": len(before), "after": len(silent),
           "chance": len(before) * len(asked) / n, "useful": sum(wrong(*base[i]) for i in asked)}
    for bug in "AB":
        size = sum(b == bug for b, _ in base.values())
        was, now = ({i for i in group if base[i][0] == bug} for group in (before, silent))
        out[bug] = {"before": len(was) / size, "after": len(now) / size, "asks": sum(base[i][0] == bug for i in asked) / size,
                    "p": exact(len(was - now), len(now - was))}
    avoided = out["before"] - out["after"]
    out["per_mistake"] = len(asked) / avoided if avoided > 0 else float("inf")
    out["checks"] = {"both bugs lower": all(out[b]["after"] < out[b]["before"] for b in "AB"),
                     "twice as good as chance": avoided >= TIMES_CHANCE * out["chance"],
                     "asks on at most 25%": out["asks"] <= MOST_QUESTIONS}
    # If the user answers wrongly this often, that share of the questions ends in the same mistakes.
    out["wrong answers"] = {share: out["after"] + share * len(asked) for share in (0.1, 0.2)}
    return out


def show(name: str, r: dict) -> list[str]:
    lines = [f"{name}: {'PASS' if all(r['checks'].values()) else 'FAIL'}   "
             + "; ".join(f"{k}: {'yes' if v else 'NO'}" for k, v in r["checks"].items())]
    for bug, what in (("A", "acts uninvited"), ("B", "ignores people")):
        b = r[bug]
        lines.append(f"    {what:15} {100 * b['before']:5.1f}% -> {100 * b['after']:5.1f}%   asks on {100 * b['asks']:5.1f}%   p = {b['p']:.2g}")
    lines.append(f"    mistakes {r['before']} -> {r['after']} of {r['n']}; {r['asked']} questions ({100 * r['asks']:.1f}%), {r['per_mistake']:.1f} for each mistake "
                 f"avoided; asking at random would avoid {r['chance']:.0f}, this avoids {r['before'] - r['after']}")
    lines.append("    if some answers are wrong: " + ", ".join(f"{100 * s:.0f}% wrong leaves {m:.0f} mistakes" for s, m in r["wrong answers"].items()))
    return lines


def main() -> None:
    which, out = sys.argv[1], []
    if which == "fresh":
        path = lambda release, arm: FRESH / f"{release}__{arm}__seed4__fresh.jsonl"  # noqa: E731
        base, pairs = path("1.0.0", "base"), {"1.4.0, the two releases (this is the verdict)": (path("1.1.0", "fix_a"), path("1.2.0", "naive_b")),
                                              "the knob at -8 and +4, nothing trained": (path("1.1.0", "dial-8"), path("1.2.0", "dial+4"))}
    else:
        raw, dial = ROOT / "results/raw", ROOT / "results/dial"
        base = raw / "1.0.0__base__seed0.jsonl"
        pairs = {f"seed {s}, the two releases": (raw / f"1.1.0__fix_a__seed{s}.jsonl", raw / f"1.2.0__naive_b__seed{s}.jsonl") for s in range(5)}
        pairs["the knob at -8 and +4"] = (dial / "1.0.0__dial-8.0000__seed0.jsonl", dial / "1.0.0__dial+4.0000__seed0.jsonl")
    for written in (False, True):
        out.append(f"\n== {which} requests, calls written out as text count as {'a call' if written else 'no call'} ==")
        for name, (cautious, eager) in pairs.items():
            out += show(name, judge(*(read(p, written) for p in (base, cautious, eager))))
    FRESH.mkdir(parents=True, exist_ok=True)
    (FRESH / f"{which}.txt").write_text("\n".join(out).lstrip() + "\n")
    print("\n".join(out))


if __name__ == "__main__":
    main()
