"""Where results come from: JSONL files, or the agent runs of a release in Sentry."""
from __future__ import annotations

import json
import os
import re
import urllib.parse
import urllib.request
from pathlib import Path

from relapse.check import Case, Runs


def from_file(path: Path) -> Runs:
    """One JSON object per line: {"id": "...", "needed": true, "acted": false}."""
    runs: Runs = {}
    for n, line in enumerate(path.read_text().splitlines(), 1):
        if not line.strip():
            continue
        row = json.loads(line)
        if "bug" in row and "failure" in row:       # this project's own results
            needed = row["bug"] == "B"
            row = {"id": row["id"], "needed": needed, "acted": needed != (row["failure"] is not None)}
        if not (isinstance(row.get("needed"), bool) and isinstance(row.get("acted"), bool) and "id" in row):
            raise ValueError(f'{path}, line {n}: expected "id", and true or false for "needed" and "acted"')
        if row["id"] in runs:
            raise ValueError(f"{path}, line {n}: {row['id']!r} appears twice")
        runs[row["id"]] = Case(row["needed"], row["acted"])
    return runs


class FromSentry:
    """Reads one agent run per test case from Sentry's traces. Only reads.

    needs: "attribute:value" on the run's invoke_agent span that marks a request that needed a tool.
    ident: the attribute that holds the test case's id. A run counts as wrong if its span has an error status, which is also what
    Sentry's failure_rate() counts.
    """

    def __init__(self, org: str, project: str, needs: str, ident: str = "task.id", where: str = "", period: str = "14d",
                 token: str | None = None, base_url: str = "https://sentry.io", get=None):
        self.org, self.project, self.ident, self.where, self.period = org, project, ident, where, period
        self.attribute, colon, self.value = needs.partition(":")
        if not colon:
            raise ValueError('--needs is an attribute and its value, for example "task.needs_tool:true"')
        self.base_url, self.token = base_url, token or os.environ.get("SENTRY_AUTH_TOKEN", "")
        self.get = get or self._get

    def _get(self, params: list[tuple[str, str]]) -> tuple[list[dict], str | None]:
        url = f"{self.base_url}/api/0/organizations/{self.org}/events/?{urllib.parse.urlencode(params)}"
        with urllib.request.urlopen(urllib.request.Request(url, headers={"Authorization": f"Bearer {self.token}"}), timeout=60) as r:
            following = re.search(r'rel="next"; results="true"; cursor="([^"]+)"', r.headers.get("Link", ""))
            return json.load(r)["data"], following and following[1]

    def release(self, name: str) -> Runs:
        fields = [self.ident, self.attribute, "span.status"]
        query = " ".join(x for x in ("span.op:gen_ai.invoke_agent", f"release:{name}", self.where) if x)
        fixed = [("dataset", "spans"), ("project", self.project), ("statsPeriod", self.period), ("per_page", "100"), ("query", query),
                 ("sort", self.ident), *(("field", f) for f in fields)]
        runs: Runs = {}
        cursor: str | None = ""
        while cursor is not None:
            rows, cursor = self.get(fixed + ([("cursor", cursor)] if cursor else []))
            for row in rows:
                if not row.get(self.ident) or row.get(self.attribute) is None:
                    raise ValueError(f"a run of {name} has no {self.ident if not row.get(self.ident) else self.attribute}")
                if row[self.ident] in runs:
                    raise ValueError(f"{name} ran {row[self.ident]!r} more than once; narrow it down with --where")
                needed = str(row[self.attribute]).lower() == self.value.lower()
                wrong = row.get("span.status") not in ("ok", "unknown", "", None)
                runs[row[self.ident]] = Case(needed, needed != wrong)
        if not runs:
            raise ValueError(f"Sentry has no agent runs for {name} in the last {self.period}")
        return runs
