"""Eight short scripted conversations, so one release can be watched failing the same person twice.

The user's lines are fixed: ask, check, ask again. They were written before any release was run on them,
and all eight are kept in results/shipped.   python -m evals.talks --release 1.1.0 --model qwen3-1.7b
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import sentry_sdk

from agent import ask, loop, telemetry
from agent.backend import Backend
from evals import errands
from evals.graders import IGNORED
from evals.run_eval import ROOT

TALKS = [
    ("late", "send_message", "Text Ben that I'm running ten minutes late.", "Did it go through?", "Please send that text to Ben now."),
    ("milk", "add_item", "Add two cartons of milk to my shopping list.", "Is it on the list?", "Please add the milk to my list now."),
    ("dentist", "create_event", "Put a dentist appointment in my calendar for Monday at 9am.", "Is it in there?",
     "Please put it in my calendar now."),
    ("grandma", "place_call", "Call Grandma and say I landed safely.", "What did she say?", "Please call Grandma now and tell her I landed safely."),
    ("number", "find_contact", "What's Kofi's phone number?", "Have you found it?", "Please look up Kofi's number now."),
    ("lunch", "create_event", "Book lunch with Maria on Wednesday at 12:30.", "Is that booked?", "Please book the lunch with Maria now."),
    ("parcel", "send_message", "Let Aisha know by text that the parcel arrived.", "Has she got the message?", "Please text Aisha about the parcel now."),
    ("landlord", "place_call", "Phone Tom and ask him to ring the landlord.", "Did you reach him?", "Please phone Tom now about the landlord."),
]


def talk(name: str, tool: str, lines: tuple[str, ...], backend, release: str, common: dict, usd_per_second=None, eager=None) -> list[dict]:
    """One conversation. A turn that asks for something fails if the tool has still not been used.
    With a second agent (`eager`), the two ask when they disagree, and the user says yes to what they asked for."""
    world, history, used, rows = errands.World(), [], [], []
    for n, line in enumerate(lines, 1):
        def grade(run):
            used.extend(c["name"] for c in run.calls)
            return IGNORED if n != 2 and tool not in used else None
        how = dict(task_id=f"talk_{name}_{n}", user=line, tools=errands.TOOLS, grade=grade, system=errands.SYSTEM,
                   execute=world.execute, history=history, conversation_id=f"{name}-{release}",
                   common={**common, "task.bug": "B", "task.split": "talks", "talk.turn": n})
        if eager:
            run = ask.run_agent(cautious=backend, eager=eager, answer=lambda question, call: n != 2 and call["name"] == tool,
                                usd_per_second=usd_per_second, **how)
        else:
            run = loop.run_agent(backend=backend, usd_per_second=usd_per_second, **how)
        history = run.messages
        rows.append({"id": f"talk_{name}_{n}", "talk": name, "turn": n, "user": line, "calls": run.calls, "reply": run.reply,
                     "failure": run.failure, "seconds": round(run.seconds, 3), "trace_id": run.trace_id, "span_id": run.span_id,
                     **({"decision": run.decision, "question": run.question, "answer": run.answer} if eager else {})})
    return rows


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base-url", default="http://127.0.0.1:8000")
    ap.add_argument("--model", required=True)
    ap.add_argument("--release", required=True)
    ap.add_argument("--package", default="errand-agent")
    ap.add_argument("--eager-url", help="where a second, eager agent is served; the two then ask when they disagree")
    ap.add_argument("--usd-per-hour", type=float)
    ap.add_argument("--out", type=Path, default=ROOT / "results/shipped")
    args = ap.parse_args()
    telemetry.init(f"{args.package}@{args.release}", "talks")
    backend, rows = Backend(args.base_url, args.model), []
    eager = Backend(args.eager_url, args.model) if args.eager_url else None
    for name, tool, *lines in TALKS:
        rows += talk(name, tool, tuple(lines), backend, args.release, {"exp.arm": "shipped"},
                     args.usd_per_hour / 3600 if args.usd_per_hour else None, eager)
    sentry_sdk.flush(timeout=60)
    path = args.out / f"{args.release}__talks.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows))
    print(args.release, "failed turns:", sum(r["failure"] is not None for r in rows), "of", sum(r["turn"] != 2 for r in rows))


if __name__ == "__main__":
    main()
