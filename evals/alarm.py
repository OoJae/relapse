"""The alarm rule, fixed before any training.

Sentry reopens a resolved issue on ONE event. A stochastic bug would therefore
"regress" by luck, so we raise an error only when a bug's measured rate clears a
margin set by the placebo retrain. Our rule raises the error; Sentry's release
logic decides whether that means New or Regressed. We never set Regressed ourselves.
"""
from __future__ import annotations

from dataclasses import dataclass

OPEN_RATE = 0.15      # a never-resolved bug opens an issue at this rate
MIN_MARGIN = 0.05     # smallest rise that can count as a return
PLACEBO_FACTOR = 2.0  # ...or twice the largest shift a placebo retrain produced
RESOLVE_FACTOR = 0.5  # an open bug counts as fixed once its rate has at least halved


@dataclass(frozen=True)
class Verdict:
    fire: bool
    rate: float
    threshold: float


def margin(placebo_shifts: list[float]) -> float:
    return max([MIN_MARGIN] + [PLACEBO_FACTOR * abs(s) for s in placebo_shifts])


def check(rate: float, reference: float | None, placebo_shifts: list[float] = ()) -> Verdict:
    """`reference` is the rate when the issue was resolved, or the base rate if it never opened."""
    threshold = OPEN_RATE if reference is None else reference + margin(list(placebo_shifts))
    return Verdict(rate >= threshold, rate, threshold)


@dataclass
class Bug:
    """What we remember about one bug between releases."""
    open: bool = False
    reference: float | None = None   # rate at resolution, or the first rate seen if never open
    opened_at: float | None = None   # rate when the current alarm fired


def judge(state: dict[str, Bug], rates: dict[str, float],
          placebo_shifts: dict[str, list[float]] | None = None) -> list[tuple[str, str]]:
    """Compare one release with the past. Returns [("resolve" | "raise", bug), ...]."""
    actions = []
    for name, rate in rates.items():
        bug = state.setdefault(name, Bug())
        if bug.open:
            if rate <= RESOLVE_FACTOR * bug.opened_at:
                bug.open, bug.reference = False, rate
                actions.append(("resolve", name))
            continue
        if check(rate, bug.reference, (placebo_shifts or {}).get(name, [])).fire:
            bug.open, bug.opened_at = True, rate
            actions.append(("raise", name))
        elif bug.reference is None:
            bug.reference = rate
    return actions
