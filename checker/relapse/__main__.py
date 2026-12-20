"""relapse check BEFORE AFTER [--knob ...]"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from relapse.check import MARGIN, REAL, THIN, TRADE, Report, check
from relapse.sources import FromSentry, from_file


def chance(p: float) -> str:
    return "p < 0.001" if p < 0.001 else f"p = {p:.3f}"


def show(before: str, after: str, r: Report) -> str:
    lines = [f"{before}  ->  {after}     {r.cases:,} cases", ""]
    for name, c in r.mistakes.items():
        move = {"up": "UP  ", "down": "down", "same": "same"}[c.direction]
        lines.append(f"  {name:17}{c.before:6.1f}%  -> {c.after:5.1f}%   {move}  {c.after - c.before:+6.1f} points   {chance(c.p)}")
    lines += [f"  {'all mistakes':17}{r.total[0]:6,}   -> {r.total[1]:5,}", f"  {'tool calls':17}{r.calls[0]:6,}   -> {r.calls[1]:5,}", "",
              r.verdict.upper() + (", BUT NOT FREE" if r.verdict == REAL and r.cost else ""), r.why]
    if r.verdict == REAL and r.cost:
        lines.append(f"But it clearly made this worse: {' and '.join(r.cost)}.")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="relapse", description="Did your fix make the agent better, or only more (or less) willing to use its tools?")
    c = ap.add_subparsers(dest="command", required=True).add_parser(
        "check", help="compare two versions of an agent on the same test cases",
        epilog="Exit code: 0 nothing got clearly worse and the answer is clear, 1 something did, 2 no clear answer, 3 bad input.")
    c.add_argument("before", help="results of the old version: a JSONL file, or a release name with --from-sentry")
    c.add_argument("after", help="results of the new version")
    c.add_argument("--knob", nargs="+", default=[], help="results of the OLD version made more or less willing to use tools, one per setting")
    c.add_argument("--margin", type=float, default=MARGIN, help="points of accuracy that count as a real difference (default %(default)s)")
    c.add_argument("--json", action="store_true", help="print the report as JSON")
    c.add_argument("--from-sentry", metavar="ORG/PROJECT_ID", help="read releases from Sentry; needs SENTRY_AUTH_TOKEN with org:read")
    c.add_argument("--knob-project", metavar="PROJECT_ID", help="where the knob's releases are, if not in the same project")
    c.add_argument("--needs", default="task.needs_tool:true", help="span attribute and value that mark a request that needed a tool (default %(default)s)")
    c.add_argument("--id", default="task.id", help="span attribute with the test case's id (default %(default)s)")
    c.add_argument("--where", default="", help='more search terms, for example "environment:benchmark"')
    a = ap.parse_args(argv)
    try:
        if a.from_sentry:
            org, _, project = a.from_sentry.partition("/")
            read, knob = (FromSentry(org, p, a.needs, a.id, a.where).release for p in (project, a.knob_project or project))
        else:
            read = knob = lambda name: from_file(Path(name))
        report = check(read(a.before), read(a.after), {k: knob(k) for k in a.knob}, a.margin)
    except (OSError, ValueError) as problem:
        print(f"relapse: {problem}", file=sys.stderr)
        return 3
    print(json.dumps(report.as_dict(), indent=1) if a.json else show(*(x if a.from_sentry else Path(x).name for x in (a.before, a.after)), report))
    return 1 if report.cost else 2 if report.verdict in (THIN, TRADE) else 0 if report.safe else 1


if __name__ == "__main__":
    sys.exit(main())
