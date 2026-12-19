"""The few Sentry API calls this project needs.

Reads SENTRY_AUTH_TOKEN and SENTRY_ORG from the environment. There is deliberately no
way to set an issue's substatus here: "regressed" may only ever come from Sentry.
"""
from __future__ import annotations

import os
import time

import httpx


class Sentry:
    def __init__(self, org: str | None = None, token: str | None = None, *,
                 base_url: str = "https://sentry.io", transport=None):
        self.org = org or os.environ["SENTRY_ORG"]
        token = token or os.environ["SENTRY_AUTH_TOKEN"]
        self._http = httpx.Client(base_url=f"{base_url}/api/0", timeout=60, transport=transport,
                                  headers={"Authorization": f"Bearer {token}"})

    def _call(self, method: str, path: str, **kw) -> httpx.Response:
        for attempt in range(6):
            r = self._http.request(method, path, **kw)
            if r.status_code != 429:
                break
            time.sleep(min(60, float(r.headers.get("Retry-After", 2 ** attempt))))
        r.raise_for_status()
        return r

    def create_release(self, version: str, projects: list[str]) -> dict:
        return self._call("POST", f"/organizations/{self.org}/releases/",
                          json={"version": version, "projects": projects}).json()

    def issue(self, project: str, bug: str) -> dict | None:
        found = self._call("GET", f"/organizations/{self.org}/issues/", params={
            "project": project, "query": f"bug:{bug}", "statsPeriod": "14d"}).json()
        if len(found) > 1:
            raise RuntimeError(f"{len(found)} issues for {bug}; the fingerprint should give one")
        return found[0] if found else None

    def resolve(self, issue_id: str, release: str) -> dict:
        return self._call("PUT", f"/organizations/{self.org}/issues/{issue_id}/", json={
            "status": "resolved", "statusDetails": {"inRelease": release}}).json()

    def spans(self, query: str, fields: list[str], project: str, period: str = "7d"):
        cursor = None
        while True:
            params = {"dataset": "spans", "query": query, "field": fields, "project": project,
                      "statsPeriod": period, "per_page": 100, "sort": "timestamp"}
            r = self._call("GET", f"/organizations/{self.org}/events/",
                           params={**params, **({"cursor": cursor} if cursor else {})})
            yield from r.json()["data"]
            following = r.links.get("next", {})
            if following.get("results") != "true":
                return
            cursor = following["cursor"]

    def span(self, project: str, span_id: str, trace_id: str, timestamp: str) -> dict:
        body = self._call("GET", f"/projects/{self.org}/{project}/trace-items/{span_id}/", params={
            "trace_id": trace_id, "item_type": "spans", "timestamp": timestamp}).json()
        return {a["name"]: a["value"] for a in body["attributes"]}
