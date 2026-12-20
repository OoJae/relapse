"""Did retraining the shipped seed from its saved rows give the same model?

    python -m evals.retrained

The weights are not byte-identical (results/shipped/retrained.txt), so compare what the models do, request by request.
An unchanged model run twice gives the yardstick: serving alone flips a few verdicts.
"""
from __future__ import annotations

import json

from evals.run_eval import ROOT

PAIRS = [  # label, the shipped run, the earlier run of the same model
    ("base, run twice", "1.0.0__base__seed4", "raw/1.0.0__base__seed0"),
    ("knob at 0, run twice", "1.0.0__dial+0__seed4", "dial/1.0.0__dial+0.0000__seed0"),
    ("knob at -8, run twice", "1.1.0__dial-8__seed4", "dial/1.0.0__dial-8.0000__seed0"),
    ("knob at +4, run twice", "1.2.0__dial+4__seed4", "dial/1.0.0__dial+4.0000__seed0"),
    ("1.1.0 first fix, retrained", "1.1.0__fix_a__seed4", "raw/1.1.0__fix_a__seed4"),
    ("1.2.0 second fix, retrained", "1.2.0__naive_b__seed4", "raw/1.2.0__naive_b__seed4"),
    ("1.3.0 cure, retrained", "1.3.0__paired__seed4", "raw/1.3.0__paired__seed4"),
]


def load(name: str) -> dict[str, dict]:
    return {r["id"]: r for r in map(json.loads, (ROOT / f"results/{name}.jsonl").read_text().splitlines())}


def rate(rows: dict[str, dict], bug: str) -> float:
    picked = [r for r in rows.values() if r["bug"] == bug]
    return 100 * sum(bool(r["failure"]) for r in picked) / len(picked)


def compare(new: dict, old: dict) -> tuple[int, int]:
    """(requests with the same verdict, requests), refusing to compare different sets."""
    if new.keys() != old.keys():
        raise ValueError("the two runs did not cover the same requests")
    return sum(bool(new[i]["failure"]) == bool(old[i]["failure"]) for i in new), len(new)


def main() -> None:
    out = [f"{'':30}{'same verdict':>16}{'A before':>10}{'A now':>7}{'B before':>10}{'B now':>7}"]
    for label, new, old in PAIRS:
        new, old = load(f"shipped/{new}"), load(old)
        same, n = compare(new, old)
        out.append(f"{label:30}{f'{same} of {n}':>16}{rate(old, 'A'):>10.1f}{rate(new, 'A'):>7.1f}{rate(old, 'B'):>10.1f}{rate(new, 'B'):>7.1f}")
    (ROOT / "results/shipped/retrained_behaviour.txt").write_text("\n".join(out) + "\n")
    print("\n".join(out))


if __name__ == "__main__":
    main()
