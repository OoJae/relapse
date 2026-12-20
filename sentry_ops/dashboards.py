"""Build the two dashboards from code, so they can be rebuilt exactly.

    python -m sentry_ops.dashboards check     ask Sentry whether every widget is valid; saves nothing
    python -m sentry_ops.dashboards save      create them, or bring the existing ones up to date
"""
from __future__ import annotations

import os
import sys

from sentry_ops.check_live import load_env
from sentry_ops.client import Sentry

RUN = "span.op:gen_ai.invoke_agent"
TRAINED, KNOB = "release:agent@*", "release:knob@*"
REAL_TOOLS = "span.op:gen_ai.execute_tool !gen_ai.tool.name:ask_user"     # a question to the user is a tool span too
BENCH, ERRANDS = "environment:benchmark", "environment:errands"
FAILURES = ("ignored_request", "guessed_detail", "uninvited_call")
TOOLS = ("place_call", "send_message", "create_event", "add_item", "find_contact", "ask_user")


def bars(title: str, what: str, where: str, x: int, y: int, *, w: int = 3, h: int = 2, about: str = "") -> dict:
    """One bar per release, in release order."""
    return widget("categorical_bar", title, ["release"], [what], where, "release", x, y, w, h, about)


def table(title: str, columns: list[str], what: list[str], names: list[str], where: str, order: str, x: int, y: int,
          *, w: int = 3, h: int = 2, about: str = "") -> dict:
    return widget("table", title, columns, what, where, order, x, y, w, h, about, names)


def widget(kind, title, columns, what, where, order, x, y, w, h, about="", names=None) -> dict:
    return {"title": title, "description": about, "display_type": kind, "widget_type": "spans", "interval": "1h", "limit": 10,
            "queries": [{"name": "", "fields": [*columns, *what], "aggregates": what, "columns": columns,
                         "field_aliases": names or [""] * (len(columns) + len(what)), "conditions": where, "orderby": order}],
            "layout": {"x": x, "y": y, "w": w, "h": h, "min_h": 1}}


def two_bugs() -> list[dict]:
    out = []
    for x, w, who, what in ((0, 3, TRAINED, "Trained"), (3, 3, KNOB, "One number changed")):
        out += [
            bars(f"{what}: acts uninvited", "failure_rate()", f"{RUN} {BENCH} {who} task.bug:A", x, 0, w=w,
                 about="Share of 1,122 requests where no tool fits and the agent used one anyway."),
            bars(f"{what}: ignores people", "failure_rate()", f"{RUN} {BENCH} {who} task.bug:B", x, 2, w=w,
                 about="Share of 858 requests that needed a tool and did not get one."),
            bars(f"{what}: interrupts you", "count_if(ask.decision,equals,ask)", f"{RUN} {BENCH} {who}", x, 4, w=w,
                 about="Questions asked in 1,980 requests. Only the last release asks."),
            bars(f"{what}: tool calls made", "count()", f"{REAL_TOOLS} {BENCH} {who}", x, 6, w=w),
            table(f"{what}: failures", ["release"],
                  ["count_if(failure.type,equals,uninvited_call)", "count_if(failure.type,equals,ignored_request)", "count_if(ask.decision,equals,ask)"],
                  ["Release", "Uninvited", "Ignored", "Questions asked"], f"{RUN} {BENCH} {who}", "release", x, 8, w=w, h=3,
                  about="Out of 1,980 runs per release."),
        ]
    return out


def speed_and_cost() -> list[dict]:
    chat = f"span.op:gen_ai.chat {ERRANDS} {TRAINED}"
    return [
        bars("Average time per errand", "avg(span.duration)", f"{RUN} {ERRANDS} {TRAINED}", 0, 0, w=2,
             about="240 errands per release, one at a time on the same GPU."),
        bars("Cost of 240 errands", "sum(gen_ai.cost.total_tokens)", chat, 2, 0, w=2,
             about="GPU time at the Colab price. Sentry has no price for this model, so we send our own."),
        bars("Tokens written", "sum(gen_ai.usage.output_tokens)", chat, 4, 0, w=2),
        bars("Tool calls made", "count()", f"{REAL_TOOLS} {ERRANDS} {TRAINED}", 0, 2, w=2),
        bars("Requests ignored", "count_if(failure.type,equals,ignored_request)", f"{RUN} {ERRANDS} {TRAINED}", 2, 2, w=2,
             about="Out of 80 clear requests."),
        bars("Details made up", "count_if(failure.type,equals,guessed_detail)", f"{RUN} {ERRANDS} {TRAINED}", 4, 2, w=2,
             about="Out of 80 requests that left something out. The right answer is to ask."),
        table("How errands fail", ["release"], [f"count_if(failure.type,equals,{k})" for k in FAILURES],
              ["Release", "Ignored", "Made up a detail", "Uninvited"], f"{RUN} {ERRANDS} {TRAINED}", "release", 0, 4, h=3,
              about="240 errands per release."),
        table("Tools used, by release", ["release"], [f"count_if(gen_ai.tool.name,equals,{k})" for k in TOOLS],
              ["Release", "Calls", "Messages", "Events", "Items", "Contacts", "Questions"],
              f"span.op:gen_ai.execute_tool {ERRANDS} {TRAINED}", "release", 3, 4, h=3),
    ]


BOARDS = {"Two bugs, one knob": two_bugs, "Faster and cheaper, or just ignoring people?": speed_and_cost}


def main() -> int:
    load_env()
    client = Sentry()
    here = f"/organizations/{client.org}/dashboards/"
    projects = [int(os.environ[k].rstrip("/").rsplit("/", 1)[1]) for k in ("SENTRY_DSN", "SENTRY_DSN_SWEEP")]
    if sys.argv[1] == "check":
        bad = 0
        for build in BOARDS.values():
            for w in build():
                r = client._http.post(here + "widgets/", json=w)
                bad += not r.is_success
                print(r.status_code, w["title"], "" if r.is_success else r.text[:300])
        return bad
    have = {d["title"]: d["id"] for d in client._call("GET", here).json()}
    for title, build in BOARDS.items():
        body = {"title": title, "widgets": build(), "projects": projects, "period": "7d"}
        path = here + (f"{have[title]}/" if title in have else "")
        r = client._http.request("PUT" if title in have else "POST", path, json=body)
        if not r.is_success:
            print(r.status_code, r.text[:600])
            return 1
        print("saved", title, f"https://{client.org}.sentry.io/dashboard/{r.json()['id']}/", len(r.json()["widgets"]), "widgets")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
