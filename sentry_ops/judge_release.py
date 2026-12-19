"""After a release is measured, let the fixed alarm rule act on Sentry.

Raising: one error, fingerprinted by bug, attached to a real failing trace.
Resolving: through the API, in the release that fixed it.
Whether a raised error is New or Regressed is decided by Sentry alone.
"""
from __future__ import annotations

import sentry_sdk

from evals import alarm
from evals.graders import IGNORED, UNINVITED

NAMES = {"A": UNINVITED, "B": IGNORED}


class BugRateAlarm(Exception):
    pass


def raise_bug(bug: str, rate: float, threshold: float, example: dict) -> str | None:
    with sentry_sdk.isolation_scope() as scope:
        sentry_sdk.continue_trace({"sentry-trace": f"{example['trace_id']}-{example['span_id']}-1"})
        scope.fingerprint = ["errand-agent", NAMES[bug]]
        scope.set_tag("bug", NAMES[bug])
        scope.set_context("alarm", {"rate": round(rate, 4), "threshold": round(threshold, 4),
                                    "example_task": example["id"]})
        try:
            raise BugRateAlarm(f"{NAMES[bug]}: the agent fails this way more often than allowed")
        except BugRateAlarm as exc:
            return sentry_sdk.capture_exception(exc)


def act(client, project: str, release: str, state: dict, rates: dict[str, float],
        rows: list[dict], placebo_shifts: dict | None = None) -> list[tuple[str, str]]:
    before = {k: state[k].reference if k in state else None for k in rates}
    actions = alarm.judge(state, rates, placebo_shifts)
    for what, bug in sorted(actions, key=lambda a: a[0] != "resolve"):
        if what == "resolve":
            client.resolve(client.issue(project, NAMES[bug])["id"], f"errand-agent@{release}")
        else:
            example = next(r for r in rows if r["bug"] == bug and r["failure"])
            limit = alarm.check(rates[bug], before[bug], (placebo_shifts or {}).get(bug, [])).threshold
            raise_bug(bug, rates[bug], limit, example)
    sentry_sdk.flush(timeout=30)
    return actions
