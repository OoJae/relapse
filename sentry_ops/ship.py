"""On the Mac, once the traced runs are in Sentry: check they arrived, then let the alarm act, release by release.

    python -m sentry_ops.ship errand-agent     1.0.0 -> 1.3.0, the trained releases
    python -m sentry_ops.ship dial             1.0.0 -> 1.2.0, the untouched model with its dial turned

Nothing here sets an issue to Regressed. It prints what Sentry says after each step, and saves it.
"""
from __future__ import annotations

import json
import os
import sys
import time

from agent import telemetry
from evals import alarm
from evals.run_eval import ROOT, summarise
from sentry_ops import judge_release
from sentry_ops.check_live import load_env, wait_for
from sentry_ops.client import Sentry

# package -> (which project, where its results are, its releases in order)
TRAINED = [("1.0.0", "base"), ("1.1.0", "fix_a"), ("1.2.0", "naive_b"), ("1.3.0", "paired")]
TURNED = [("1.0.0", "dial+0"), ("1.1.0", "dial-8"), ("1.2.0", "dial+4")]
LINES = {
    "errand-agent": ("SENTRY_DSN", "shipped", TRAINED),             # the first shipped run, before asking first existed
    "dial": ("SENTRY_DSN_SWEEP", "shipped", TURNED),
    "agent": ("SENTRY_DSN", "final", [*TRAINED, ("1.4.0", "ask")]),      # the final run, with Sentry's own monitors watching
    "knob": ("SENTRY_DSN_SWEEP", "final", [*TURNED, ("1.3.0", "dial_ask")]),
}
DONE = {"raise": "unresolved", "resolve": "resolved"}


def results(folder: str, release: str, arm: str) -> list[dict]:
    rows = [json.loads(x) for x in (ROOT / f"results/{folder}/{release}__{arm}__seed4.jsonl").read_text().splitlines()]
    if len(rows) != 1980:
        raise RuntimeError(f"{release} {arm} is incomplete: {len(rows)}/1980")
    return rows


def arrived(client, project: str, package: str, release: str) -> int:
    """How many of the 1,980 benchmark runs Sentry holds for this release."""
    data = client._call("GET", f"/organizations/{client.org}/events/", params={
        "dataset": "spans", "field": "count_unique(trace)", "project": project, "statsPeriod": "7d",
        "query": f"span.op:gen_ai.invoke_agent environment:benchmark release:{package}@{release}"}).json()["data"]
    return int(data[0]["count_unique(trace)"]) if data else 0


def main() -> int:
    package = sys.argv[1]
    load_env()
    env, folder, steps = LINES[package]
    client, dsn = Sentry(), os.environ[env]
    project = dsn.rstrip("/").rsplit("/", 1)[1]
    slug = next(p["slug"] for p in client._call("GET", f"/organizations/{client.org}/projects/").json() if p["id"] == project)
    log = []

    def say(line: str) -> None:
        print(line, flush=True)
        log.append(line)

    say(f"{package}, project {slug}, {time.strftime('%Y-%m-%d %H:%M')}. Every state below is what Sentry returned.")
    for release, arm in steps:
        say(f"traces in Sentry for {release}: {arrived(client, project, package, release)} of 1980")
    state: dict[str, alarm.Bug] = {}
    for release, arm in steps:
        rows = results(folder, release, arm)
        rates = {b: s["failures"] / s["n"] for b, s in summarise(rows).items() if b in "AB"}
        client.create_release(f"{package}@{release}", [slug])
        telemetry.init(f"{package}@{release}", "benchmark", dsn=dsn)
        before = {b: (i["count"] if (i := client.issue(project, judge_release.NAMES[b])) else "0") for b in "AB"}
        actions = judge_release.act(client, project, release, state, rates, rows, package=package)
        say(f"{release}  A {100 * rates['A']:.1f}%  B {100 * rates['B']:.1f}%  our rule: "
            + (", ".join(f"{what} {judge_release.NAMES[b]}" for what, b in actions) or "nothing to do"))
        for what, bug in actions:
            def settled():
                issue = client.issue(project, judge_release.NAMES[bug])
                fresh = issue and (what == "resolve" or int(issue["count"]) > int(before[bug]))
                return issue if fresh and issue["status"] == DONE[what] else None
            wait_for(f"{judge_release.NAMES[bug]} to become {DONE[what]}", settled)
        for bug in "AB":
            issue = client.issue(project, judge_release.NAMES[bug])
            say(f"         {judge_release.NAMES[bug]:16} " + (f"{issue['status']}/{issue.get('substatus')}  {issue['permalink']}" if issue else "no issue"))
    (ROOT / f"results/{folder}/sentry_{package}.txt").write_text("\n".join(log) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
