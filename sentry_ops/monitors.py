"""Two Sentry monitors per line of releases watch the traces and raise the alarm themselves: each bug's failure rate, at 15%.

    python -m sentry_ops.monitors states     what Sentry says about them now, and whether they are set up as written here
    python -m sentry_ops.monitors history    every time one opened or closed an issue, next to the release that was running
    python -m sentry_ops.monitors save       create or update them (our token may not: they were made in Sentry's own page)

Nothing here can open, resolve or reopen an issue. Sentry does that when the rate crosses the line.
"""
from __future__ import annotations

import os
import sys
from datetime import datetime

from evals.alarm import LINE
from evals.graders import IGNORED, UNINVITED
from sentry_ops.check_live import ROOT, load_env
from sentry_ops.client import Sentry

# Seconds of traces each reading looks back over. Saved results replayed as a stream, 60 shuffles of the requests: with each release
# spread over 6.5 minutes and 3 to 5 minutes between releases, a 10-minute window never flickered on the trained line, and did on 3 of
# 60 shuffles on the knob line.
WINDOW = 600
BUGS = {"A": UNINVITED, "B": IGNORED}
TITLES = {"A": "acts uninvited", "B": "ignores people"}
LINES = {"Agent": ("SENTRY_DSN", "agent"), "Knob": ("SENTRY_DSN_SWEEP", "knob")}     # shown name -> project, release package
FINAL = ROOT / "results/final"


def body(name: str, bug: str, package: str, line: float = LINE, window: int = WINDOW) -> dict:
    """High priority above the line, resolved at or below it. Nothing in between. Sentry wants the line as a fraction."""
    return {
        "name": name, "type": "metric_issue", "enabled": True, "workflowIds": [],
        "description": f"Share of runs that fail with {BUGS[bug]}.",
        "dataSources": [{"aggregate": "failure_rate()", "dataset": "events_analytics_platform", "environment": "benchmark",
                         "eventTypes": ["trace_item_span"], "query": f"span.op:gen_ai.invoke_agent task.bug:{bug} release:{package}@*",
                         "queryType": 1, "timeWindow": window, "extrapolationMode": "unknown"}],
        "config": {"detectionType": "static"},
        "conditionGroup": {"logicType": "any", "actions": [], "conditions": [
            {"type": "gt", "comparison": line, "conditionResult": 75},
            {"type": "lte", "comparison": line, "conditionResult": 0}]},
    }


def differences(wanted: dict, made: dict) -> list[str]:
    """Where a monitor made by hand is not the one written above."""
    want, have = wanted["dataSources"][0], made["dataSources"][0]["queryObj"]["snubaQuery"]
    pairs = [(k, want[k], have.get(k)) for k in ("aggregate", "dataset", "environment", "timeWindow")]
    pairs.append(("query", sorted(want["query"].split()), sorted(have["query"].split())))
    rules = lambda d: sorted((c["type"], c["comparison"], c["conditionResult"]) for c in d["conditionGroup"]["conditions"])
    pairs += [("conditions", rules(wanted), rules(made)), ("enabled", True, made["enabled"])]
    return [f"{k}: wanted {a}, found {b}" for k, a, b in pairs if a != b]


def running(when: datetime, starts: list[tuple[datetime, str]]) -> str:
    """The last release that had started by then."""
    return next((release for at, release in reversed(starts) if at <= when), "before the run")


class Monitors:
    def __init__(self, client: Sentry):
        self.client, self.here = client, f"/organizations/{client.org}/detectors/"

    def all(self) -> dict[str, dict]:
        return {d["name"]: d for d in self.client._call("GET", self.here, params={"per_page": 100}).json() if d["type"] == "metric_issue"}

    def save(self, project: str, wanted: dict) -> dict:
        have = self.all().get(wanted["name"])
        if have:
            return self.client._call("PUT", f"{self.here}{have['id']}/", json=wanted).json()
        return self.client._call("POST", f"/organizations/{self.client.org}/projects/{project}/detectors/", json=wanted).json()

    def remove(self, name: str) -> None:
        self.client._call("DELETE", f"{self.here}{self.all()[name]['id']}/")


def project_number(dsn: str) -> str:
    return dsn.rstrip("/").rsplit("/", 1)[1]


def history(client: Sentry, monitor: dict, starts: list[tuple[datetime, str]]) -> list[str]:
    """Every issue this monitor made and every time it opened or closed, all read from Sentry."""
    issues = client._call("GET", f"/organizations/{client.org}/issues/", params={
        "project": monitor["projectId"], "query": f"detector:{monitor['id']}", "statsPeriod": "14d"}).json()
    lines = [f"{monitor['name']}: {len(issues)} issue{'s' if len(issues) != 1 else ''}"]
    for issue in sorted(issues, key=lambda i: i["firstSeen"]):
        lines.append(f"  {issue['shortId']}, now {issue['status']}/{issue['substatus']}  {issue['permalink']}")
        done = client._call("GET", f"/organizations/{client.org}/issues/{issue['id']}/activities/").json()["activity"]
        for a in sorted(done, key=lambda a: a["dateCreated"]):
            when = datetime.fromisoformat(a["dateCreated"])
            lines.append(f"    {when:%H:%M:%S} UTC  {a['type']:16} while {running(when, starts)} was running")
    return lines


def main() -> int:
    load_env()
    client, out, wrong = Sentry(), [], 0
    monitors = Monitors(client)
    made = monitors.all()
    for who, (env, package) in LINES.items():
        for bug in "AB":
            name = f"{who}: {TITLES[bug]}"
            wanted = body(name, bug, package)
            if sys.argv[1] == "save":
                print("saved", name, monitors.save(project_number(os.environ[env]), wanted)["id"])
            elif name not in made:
                wrong += 1
                print(name, "| not made yet")
            elif sys.argv[1] == "states":
                group, off = made[name]["latestGroup"], differences(wanted, made[name])
                off += [f"project {made[name]['projectId']}"] if made[name]["projectId"] != project_number(os.environ[env]) else []
                wrong += bool(off)
                print(name, "|", f"{group['shortId']} {group['status']}/{group['substatus']}" if group else "never opened", "|", "; ".join(off) or "as written")
            else:
                starts = [(datetime.fromisoformat(at), release) for at, release, _ in map(str.split, (FINAL / "times.txt").read_text().splitlines())]
                out += history(client, made[name], starts)
    if out:
        (FINAL / "monitors.txt").write_text("\n".join(out) + "\n")
        print("\n".join(out))
    return wrong


if __name__ == "__main__":
    raise SystemExit(main())
