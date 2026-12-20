"""Two Sentry monitors per project watch the traces and raise the alarm themselves: the failure rate of each bug, at 15%.

    python -m sentry_ops.monitors save       create them, or bring the existing ones up to date
    python -m sentry_ops.monitors states     what Sentry says about them now
    python -m sentry_ops.monitors remove     delete the monitors this file made (asks Sentry by name)

Nothing here can open, resolve or reopen an issue. Sentry does that when the rate crosses the line.
"""
from __future__ import annotations

import os
import sys

from evals.alarm import LINE
from evals.graders import IGNORED, UNINVITED
from sentry_ops.check_live import load_env
from sentry_ops.client import Sentry

WINDOW = 300     # seconds of traces each reading looks back over
BUGS = {"A": UNINVITED, "B": IGNORED}
TITLES = {"A": "acts uninvited", "B": "ignores people"}
LINES = {"SENTRY_DSN": "Agent", "SENTRY_DSN_SWEEP": "Knob"}


def body(name: str, bug: str, environment: str, line: float, window: int = WINDOW) -> dict:
    """High priority above the line, resolved at or below it. Nothing in between."""
    return {
        "name": name, "type": "metric_issue", "enabled": True, "workflowIds": [],
        "description": f"Share of runs that fail with {BUGS[bug]}.",
        "dataSources": [{"aggregate": "failure_rate()", "dataset": "events_analytics_platform", "environment": environment,
                         "eventTypes": ["trace_item_span"], "query": f"span.op:gen_ai.invoke_agent task.bug:{bug}",
                         "queryType": 1, "timeWindow": window, "extrapolationMode": "unknown"}],
        "config": {"detectionType": "static"},
        "conditionGroup": {"logicType": "any", "actions": [], "conditions": [
            {"type": "gt", "comparison": line, "conditionResult": 75},
            {"type": "lte", "comparison": line, "conditionResult": 0}]},
    }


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


def project_slug(client: Sentry, dsn: str) -> str:
    number = dsn.rstrip("/").rsplit("/", 1)[1]
    return next(p["slug"] for p in client._call("GET", f"/organizations/{client.org}/projects/").json() if p["id"] == number)


def main() -> int:
    load_env()
    client = Sentry()
    monitors = Monitors(client)
    names = [(env, bug, f"{who}: {TITLES[bug]}") for env, who in LINES.items() for bug in "AB"]
    for env, bug, name in names:
        if sys.argv[1] == "save":
            done = monitors.save(project_slug(client, os.environ[env]), body(name, bug, "benchmark", LINE_VALUE))
            print("saved", name, done["id"])
        elif sys.argv[1] == "remove":
            monitors.remove(name)
            print("removed", name)
        else:
            group = monitors.all()[name]["latestGroup"]
            print(name, "|", f"{group['shortId']} {group['status']}/{group['substatus']}" if group else "never opened")
    return 0


LINE_VALUE = LINE   # set by the dry run: the unit Sentry expects for failure_rate()

if __name__ == "__main__":
    raise SystemExit(main())
