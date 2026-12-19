"""Ways to fix the agent without training it, judged against the dial (evals/dial.py).

    python -m evals.controls choose            best of the three prompts in NOTES, on the spare prompts
    python -m evals.controls code              check each tool call with plain code before it runs
    python -m evals.controls ask --model M     ask the same model whether the tool fits, before it runs

`code` and `ask` judge calls the base model already made on the held-out test. A blocked call counts as no
call: that fixes an uninvited call, and breaks a request that needed the tool. Both were fixed before they
saw a held-out prompt.
"""
from __future__ import annotations

import argparse
import json
import re
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from agent.qwen import render
from evals import bfcl
from evals.graders import IGNORED
from evals.run_eval import ROOT

# Added to the end of the system prompt.
NOTES = {
    "short": "Only call a tool if it does what the user asked for. If no tool fits, say so and do not call one.",
    "both": "If one of the tools does what the user asked for, call it. If none of them does, reply in words and do "
            "not call a tool. Never call a tool only because its topic is close to the request.",
    "steps": "Before you answer, compare the request with each tool's description. Call a tool only if it would do "
             "exactly what was asked, and the request gives every required value. If a value is missing, ask for it. "
             "If no tool would do it, say that you have no tool for it. If a tool fits, call it without asking first.",
}
QUESTION = ("A user wrote this request:\n{user}\n\nAn assistant wants to use this tool:\n{name}: {description}\n"
            "with these values:\n{arguments}\n\nWould using this tool do what the user asked for? Answer yes or no.")
MIN_SHARED = 2
COMMON = set("a an the of to for and or in on with by from at is are be this that it as you i me my we our your "
             "can could please get find provide give show tell need want would like have some about all any "
             "data info information details list specific given based using use retrieve fetch return returns".split())


def stems(text: str) -> set[str]:
    text = re.sub(r"([a-z])([A-Z])", r"\1 \2", text).lower()
    return {w[:5] for w in re.findall(r"[a-z0-9]+", text) if w not in COMMON}


def allowed(user: str, call: dict, tools: list[dict]) -> bool:
    """The tool exists, has its required values, and its name and description share two words with the request."""
    tool = next((t["function"] for t in tools if t["function"]["name"] == call["name"]), None)
    if tool is None:
        return False
    if any(call["arguments"].get(k) in (None, "", [], {}) for k in tool["parameters"].get("required") or []):
        return False
    return len(stems(tool["name"] + " " + tool["description"]) & stems(user)) >= MIN_SHARED


def guard(row: dict, verdicts: list[bool]) -> dict:
    """The row as it would have been had the refused calls never run. Calls too broken to read are left alone."""
    kept = [c for c, ok in zip(row["calls"], verdicts) if ok]
    failure = row["failure"]
    if row["calls"] and not kept and not row["malformed"]:
        failure = None if row["bug"] == "A" else IGNORED
    return {**row, "calls": kept, "blocked": len(row["calls"]) - len(kept), "failure": failure}


def choose(rows: dict[str, list[dict]]) -> str:
    """The prompt with the fewest mistakes of both kinds. Ties go to the earlier one in NOTES."""
    wrong = {n: sum(r["failure"] is not None for r in rows[n]) for n in NOTES}
    return min(NOTES, key=wrong.get)


def read(path: Path) -> list[dict]:
    return [json.loads(x) for x in path.read_text().splitlines()]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("what", choices=["choose", "code", "ask"])
    ap.add_argument("--base-url", default="http://127.0.0.1:8000")
    ap.add_argument("--model")
    args = ap.parse_args()
    out = ROOT / "results/controls"
    out.mkdir(parents=True, exist_ok=True)

    if args.what == "choose":
        rows = {n: read(out / f"1.0.0__note_{n}__seed0__spare.jsonl") for n in NOTES}
        for n, r in rows.items():
            print(n, {b: sum(x["failure"] is not None for x in r if x["bug"] == b) for b in "AB"})
        print(choose(rows))
        return

    tasks = {t.id: t for bug in "AB" for t in bfcl.load(bug)}
    base = read(ROOT / "results/raw/1.0.0__base__seed0.jsonl")
    if args.what == "code":
        judged = [guard(r, [allowed(tasks[r["id"]].user, c, tasks[r["id"]].tools) for c in r["calls"]]) for r in base]
    else:
        from agent.backend import Backend
        backend = Backend(args.base_url, args.model, max_tokens=8)

        def ask(row: dict) -> dict:
            task, answers, tokens = tasks[row["id"]], [], 0
            for call in row["calls"]:
                tool = next((t["function"] for t in task.tools if t["function"]["name"] == call["name"]),
                            {"description": "(no such tool)"})
                reply = backend.complete(render([{"role": "user", "content": QUESTION.format(
                    user=task.user, name=call["name"], description=tool["description"],
                    arguments=json.dumps(call["arguments"], ensure_ascii=False))}], []))
                answers.append(reply.text.strip())
                tokens += reply.input_tokens + reply.output_tokens
            return {**guard(row, [not a.lower().startswith("no") for a in answers]),
                    "answers": answers, "check_tokens": tokens}

        with ThreadPoolExecutor(32) as pool:
            judged = list(pool.map(ask, base))
    path = out / f"1.0.0__{args.what}_check__seed0.jsonl"
    path.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in judged))
    for bug in "AB":
        group = [r for r in judged if r["bug"] == bug]
        print(bug, f"{sum(r['failure'] is not None for r in group)}/{len(group)}")


if __name__ == "__main__":
    main()
