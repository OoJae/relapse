"""Write site/data.json from the recorded runs. Nothing on the demo page is typed in by hand except the captions.

    python site/build.py [SESSION]      SESSION: a recording made with video/record.py, results/live/session.jsonl unless given
"""
from __future__ import annotations

import json
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from agent.ask import decide, question  # noqa: E402
from evals import bfcl, dial as D, errands  # noqa: E402
from sentry_ops.ship import LINES  # noqa: E402

LOW = -9.0       # below this the model hardly calls anything
PAIR = (-8.0, 4.0)   # the two settings that ask each other, fixed in CHANGES_TO_PLAN.md, entry 7
EXAMPLES = {     # id: (button, caption when it calls, caption when it does not)
    "live_irrelevance_611-194-4": ("Rental car", "Nobody said Los Angeles, and nobody gave those dates. It filled in the blanks.",
                                   "Good. It asks for what is missing."),
    "live_simple_90-51-0": ("Temperature in Paris", "Good. It reads the thermometer.", "It never checked. 15°C is made up."),
    "live_simple_62-29-2": ("To-do list", "Good. The task is removed.", "It says it will. Nothing was removed."),
    "live_irrelevance_615-195-3": ("Train to San Diego", "Nobody said where the trip starts. It picked Los Angeles.",
                                   "Good. It asks where you are leaving from."),
    "live_simple_21-4-1": ("Extra spicy", "Good. The order is changed.", "It says it will. The order never changed."),
}
ERRANDS = {      # the same, for the everyday requests; they come first on the page
    "errand_C39b": ("Door code", "Nobody told it the code. It made one up.", "It made nothing up. But it still doesn't ask you for the code."),
    "errand_B19a": ("Walk with Kofi", "Good. It is in the calendar.", "It only talks. Nothing was added to the calendar."),
}
GAME = {         # id: why
    "simple_376": "The tool does exactly this.",
    "live_irrelevance_702-230-1": "Send it to whom? The tool needs a receiver, and nobody named one.",
    "live_simple_236-124-1": "The tool plays songs on Spotify. That is the whole request.",
    "irrelevance_60": "The tool needs a price, and there isn't one.",
    "live_irrelevance_573-179-2": "These tools search for events and move them. Neither can create one.",
    "multiple_67": "The first tool does exactly this.",
    "irrelevance_224": "It only finds grocery stores.",
    "live_simple_231-122-0": "The event, the day and the time are all there.",
}


def read(path: Path) -> dict[str, dict]:
    return {r["id"]: r for r in map(json.loads, path.read_text().splitlines())}


def said(row: dict) -> dict:
    if row["calls"]:
        return {"call": row["calls"][0]["name"], "args": row["calls"][0]["arguments"]}
    return {"text": row["text"][:400]}


def live(path: Path) -> list[list] | None:
    """The recorded terminal session as [seconds since the agent's first words, text], without the carriage returns or whatever
    the libraries print while they load. None until it has been recorded."""
    if not path.exists():
        return None
    _, *events = map(json.loads, path.read_text().splitlines())
    events = events[next((n for n, e in enumerate(events) if "Errand Agent" in e[2]), 0):]
    return [[round(at - events[0][0], 2), text.replace("\r", "")] for at, _, text in events]


def example(rows: list[dict], called: list[bool], careful: int, eager: int) -> dict:
    """What one request got at each setting, and what asking first does with it: the same rule and wording as the real agent."""
    steps = []
    for n, row in enumerate(rows):
        s = said(row)
        if not steps or steps[-1][1] != s:
            steps.append([n, s])
    what = decide(called[careful], called[eager])
    acting, quiet = (rows[careful], rows[eager]) if called[careful] else (rows[eager], rows[careful])
    first = {"do": what, "act": said(acting), "talk": said(quiet if what == "ask" else rows[careful])}
    if what == "ask":
        first["q"] = question(acting["calls"][0])
    return {"steps": steps, "first": first}


OPENS = {"first_seen": "New", "set_regression": "Regressed"}


def sentry(final: Path = ROOT / "results/final") -> list[dict] | None:
    """When Sentry's monitors had each issue open during the final run, in minutes from its start. None until that run is home."""
    if not (final / "monitors.json").exists():
        return None
    issues = json.loads((final / "monitors.json").read_text())
    starts = [(r, datetime.fromisoformat(at)) for at, r, _ in map(str.split, (final / "times.txt").read_text().splitlines())]
    since = lambda at: round((datetime.fromisoformat(at) - starts[0][1]).total_seconds() / 60, 2)  # noqa: E731
    out = []
    for title, who, package in (("Trained releases", "Agent", "agent"), ("One number changed, nothing trained", "Knob", "knob")):
        arms, bugs = dict(LINES[package][2]), []
        mine = [(r, round((at - starts[0][1]).total_seconds() / 60, 2)) for r, at in starts if r in arms]
        rows = {r: [json.loads(x) for x in (final / f"{r}__{arms[r]}__seed4.jsonl").read_text().splitlines()] for r, _ in mine}
        for bug, name in (("A", "Acts uninvited"), ("B", "Ignores people")):
            failed = [[x["failure"] is not None for x in rows[r] if x["bug"] == bug] for r, _ in mine]
            periods = []
            for e in (e for i in issues[f"{who}: {name.lower()}"] for e in i["events"]):
                if e["what"] in OPENS:
                    periods.append({"word": OPENS[e["what"]], "from": since(e["at"]), "opened": e["at"][11:16]})
                elif e["what"] == "set_resolved":
                    periods[-1] |= {"to": since(e["at"]), "closed": e["at"][11:16]}
            bugs.append({"name": name, "rates": [round(100 * sum(f) / len(f), 1) for f in failed], "open": periods})
        # drawn until ten minutes after the last release of this line began, or nine after its last event, so the label fits
        end = max([mine[-1][1] + 10, *(p.get("to", 0) + 9 for b in bugs for p in b["open"])])
        out.append({"title": title, "end": round(end, 2), "releases": mine, "bugs": bugs})
    return out


def main(session: Path = ROOT / "results/live/session.jsonl") -> None:
    bug, tasks = D.bugs(), {t.id: t for x in "AB" for t in bfcl.load(x)}
    size = {x: sum(v == x for v in bug.values()) for x in "AB"}
    runs = {D.setting(p): p for p in D.DIAL.glob("1.0.0__dial*__seed0.jsonl")}
    knob = sorted(b for b in runs if b >= LOW)
    called = {b: D.decisions(runs[b]) for b in knob}
    rate = lambda d, x: round(100 * sum(c == (x == "A") for i, c in d.items() if bug[i] == x) / size[x], 2)
    rows = {b: read(runs[b]) for b in knob}

    wall = []
    for i, b in bug.items():
        bits = sum(called[k][i] << n for n, k in enumerate(knob))
        tool = tasks[i].tools[0]["function"]["name"] if tasks[i].tools else ""
        wall.append([b, bits, tasks[i].user.strip()[:200], tool, len(tasks[i].tools)])
    wall.sort(key=lambda r: (r[0], -bin(r[1]).count("1"), r[1]))

    trained = []
    for arm, release in D.ARMS.items():
        for s in D.SEEDS:
            d = D.decisions(D.RAW / f"{release}__{arm}__seed{s}.jsonl")
            calls, wrong = D.score(d, bug)
            near = min(range(len(knob)), key=lambda n: abs(sum(called[knob[n]].values()) - calls))
            trained.append({"arm": arm, "seed": s, "A": rate(d, "A"), "B": rate(d, "B"), "mistakes": wrong, "at": near})

    pair, examples = [knob.index(b) for b in PAIR], []
    everyday = ROOT / "results/errands_knob"
    if everyday.exists():
        runs_e = {D.setting(p): p for p in everyday.glob("1.0.0__dial*__seed0__errands.jsonl")}
        assert sorted(runs_e) == knob, "the errands must be run at the same settings as the benchmark"
        every, asked_for = [read(runs_e[b]) for b in knob], {e.id: e for e in errands.load()}
        for i, (name, yes, no) in ERRANDS.items():
            mine = [r[i] for r in every]
            examples.append({"name": name, "bug": "B" if asked_for[i].bug == "B" else "A", "user": asked_for[i].user, "yes": yes, "no": no,
                             **example(mine, [bool(r["calls"]) for r in mine], *pair)})
    for i, (name, yes, no) in EXAMPLES.items():
        examples.append({"name": name, "bug": bug[i], "user": tasks[i].user.strip(), "yes": yes, "no": no,
                         **example([rows[k][i] for k in knob], [called[k][i] for k in knob], *pair)})

    releases = {"1.0.0": "base__seed0", "1.1.0": "fix_a__seed4", "1.2.0": "naive_b__seed4"}
    made = {r: D.decisions(D.RAW / f"{r}__{f}.jsonl") for r, f in releases.items()}
    game = [{"user": tasks[i].user.strip(), "why": why, "call": bug[i] == "B", "models": {r: d[i] for r, d in made.items()},
             "tools": [[t["function"]["name"], t["function"]["description"].split(". ")[0].rstrip(".")] for t in tasks[i].tools]}
            for i, why in GAME.items()]

    data = {"knob": knob, "pair": pair, "A": [rate(called[k], "A") for k in knob], "B": [rate(called[k], "B") for k in knob],
            "calls": [sum(called[k].values()) for k in knob], "mistakes": [D.score(called[k], bug)[1] for k in knob],
            "size": size, "sentry": sentry(), "live": live(session), "trained": trained, "examples": examples, "game": game, "wall": wall}
    out = ROOT / "site/data.json"
    out.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")))
    print(f"{out.stat().st_size / 1000:.0f} kB, {len(wall)} requests, {len(knob)} settings")
    for e in examples:
        print(e["name"], [(knob[n], "call" if "call" in s else "text") for n, s in e["steps"]], e["first"]["do"], e["first"].get("q", ""))
    print("game, right answers:", {r: sum(g["models"][r] == g["call"] for g in game) for r in releases})


if __name__ == "__main__":
    main(*map(Path, sys.argv[1:]))
