"""The alarm rule: one line for both bugs.

A bug raises an error when it reaches 15% of the prompts that test for it, and counts as fixed once its
rate has at least halved. Our rule raises the error; Sentry's release logic decides whether that makes the
issue New or Regressed. We never set Regressed ourselves.

This is the second version of the rule. The first needed a rise of twice the placebo's effect and would
never have reopened bug A. It was changed after the results were seen: CHANGES_TO_PLAN.md, entry 3.
"""
from __future__ import annotations

from dataclasses import dataclass

LINE = 0.15             # an error is raised at this rate, for a new bug and for a returning one
RESOLVE_FACTOR = 0.5    # an open bug counts as fixed once its rate has at least halved


@dataclass
class Bug:
    """What we remember about one bug between releases."""
    open: bool = False
    opened_at: float | None = None   # rate when the current alarm fired


def judge(state: dict[str, Bug], rates: dict[str, float]) -> list[tuple[str, str]]:
    """Compare one release with the past. Returns [("resolve" | "raise", bug), ...]."""
    actions = []
    for name, rate in rates.items():
        bug = state.setdefault(name, Bug())
        if bug.open and rate <= RESOLVE_FACTOR * bug.opened_at:
            bug.open = False
            actions.append(("resolve", name))
        elif not bug.open and rate >= LINE:
            bug.open, bug.opened_at = True, rate
            actions.append(("raise", name))
    return actions
