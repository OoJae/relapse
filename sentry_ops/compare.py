"""Do the dashboards show the numbers in our own result files?

    python -m sentry_ops.compare final        or: shipped, the first run

Asks Sentry the same questions as the dashboard widgets, works out the same numbers from results/, and prints both.
"""
from __future__ import annotations

import json
import os
import sys
import time
from collections import Counter

from evals.run_eval import ROOT
from sentry_ops.check_live import load_env
from sentry_ops.client import Sentry
from sentry_ops.ship import LINES

RUN, CHAT, TOOL = ("span.op:gen_ai." + x for x in ("invoke_agent", "chat", "execute_tool"))
KINDS = ("uninvited_call", "ignored_request", "guessed_detail")


def ours(rows: list[dict]) -> dict[str, float]:
    failed = Counter(r["failure"] for r in rows)
    out = {k: failed[k] for k in KINDS} | {"runs": len(rows), "questions": sum(r.get("decision") == "ask" for r in rows)}
    for bug in "AB":
        picked = [r for r in rows if r["bug"] == bug]
        if picked:
            out[f"rate_{bug}"] = round(100 * sum(bool(r["failure"]) for r in picked) / len(picked), 2)
    return out


def main() -> int:
    load_env()
    wanted = sys.argv[1]
    client, lines, wrong = Sentry(), [f"Sentry's numbers against ours, {time.strftime('%Y-%m-%d %H:%M')}"], 0

    def ask(project: str, query: str, *fields: str) -> dict[str, float]:
        data = client._call("GET", f"/organizations/{client.org}/events/", params={
            "dataset": "spans", "field": list(fields), "project": project, "statsPeriod": "7d", "query": query}).json()["data"]
        return data[0]

    for package, (env, folder, steps) in LINES.items():
        if folder != wanted:
            continue
        project = os.environ[env].rstrip("/").rsplit("/", 1)[1]
        for release, arm in steps:
            for suite, tail in (("benchmark", ""), ("errands", "__errands")):
                path = ROOT / f"results/{folder}/{release}__{arm}__seed4{tail}.jsonl"
                if not path.exists():
                    continue
                mine = ours([json.loads(x) for x in path.read_text().splitlines()])
                where = f"environment:{suite} release:{package}@{release}"
                got = ask(project, f"{RUN} {where}", "count()", *(f"count_if(failure.type,equals,{k})" for k in KINDS))
                theirs = {"runs": int(got["count()"])} | {k: int(got[f"count_if(failure.type,equals,{k})"] or 0) for k in KINDS}  # no match comes back empty
                asked = client._call("GET", f"/organizations/{client.org}/events/", params={
                    "dataset": "spans", "field": "count()", "project": project, "statsPeriod": "7d",
                    "query": f"{TOOL} {where} gen_ai.tool.name:ask_user"}).json()["data"]
                theirs["questions"] = int(asked[0]["count()"]) if asked else 0
                for bug in "AB":
                    if f"rate_{bug}" in mine and suite == "benchmark":
                        theirs[f"rate_{bug}"] = round(100 * ask(project, f"{RUN} {where} task.bug:{bug}", "failure_rate()")["failure_rate()"], 2)
                for key, value in theirs.items():
                    same = value == mine[key]
                    wrong += not same
                    lines.append(f"{'same     ' if same else 'DIFFERENT'} {package} {release} {suite:9} {key:16} Sentry {value:<8} ours {mine[key]}")
                if suite == "errands":
                    run = ask(project, f"{RUN} {where}", "avg(span.duration)", "p50(span.duration)", "p95(span.duration)")
                    chat = ask(project, f"{CHAT} {where}", "count()", "sum(gen_ai.cost.total_tokens)", "sum(gen_ai.usage.output_tokens)", "sum(gen_ai.usage.input_tokens)")
                    tools = ask(project, f"{TOOL} {where}", "count()")
                    lines.append(f"          {package} {release} errands   from Sentry: {run} {chat} tool calls {tools['count()']}")
                else:
                    lines.append(f"          {package} {release} benchmark tool calls {ask(project, f'{TOOL} {where}', 'count()')['count()']}")
    lines.append(f"{wrong} numbers differ")
    (ROOT / f"results/{wanted}/sentry_numbers.txt").write_text("\n".join(lines) + "\n")
    print("\n".join(lines))
    return bool(wrong)


if __name__ == "__main__":
    sys.exit(main())
