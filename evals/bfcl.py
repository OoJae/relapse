"""Held-out prompts from the Berkeley Function-Calling Leaderboard (Apache-2.0)."""
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from agent.qwen import to_tools

RAW = Path(__file__).resolve().parent.parent / "data/raw/bfcl"
SPLITS = {"A": ["irrelevance", "live_irrelevance"], "B": ["simple", "multiple", "live_simple"]}


@dataclass(frozen=True)
class Task:
    id: str
    bug: str      # which bug this prompt can reveal
    split: str
    system: str | None
    user: str
    tools: list


def load(bug: str) -> list[Task]:
    tasks = []
    for split in SPLITS[bug]:
        for line in (RAW / f"BFCL_v3_{split}.json").read_text().splitlines():
            row = json.loads(line)
            turn = row["question"][0]
            system = "\n".join(m["content"] for m in turn if m["role"] == "system") or None
            user = "\n".join(m["content"] for m in turn if m["role"] == "user")
            tasks.append(Task(row["id"], bug, split, system, user, to_tools(row["function"])))
    return tasks


FRESH = RAW.with_name("bfcl_fresh")


def same_text(text: str) -> str:
    return " ".join(text.lower().split())


def fresh() -> list[Task]:
    """Requests nobody had looked at when the pass rule was written (CHANGES_TO_PLAN.md, entry 7).

    Each live_multiple request comes twice: "B" as published, with a fitting tool on offer, and "A" with every tool in its
    answer key removed. Dropped: text that is also in the training pool or the 1,980 prompts, and requests left with no tools.
    """
    number = lambda i: i.split("-")[0]  # noqa: E731   "live_multiple_1052"; one request's second number differs between the two files
    key = {}
    for line in (FRESH / "possible_answer/BFCL_v3_live_multiple.json").read_text().splitlines():
        row = json.loads(line)
        key[number(row["id"])] = {name for call in row["ground_truth"] for name in call}
    used = {same_text(t.user) for bug in "AB" for t in load(bug)}
    used |= {same_text(json.loads(x)["user"]) for x in (RAW.parents[1] / "pool.jsonl").read_text().splitlines()}
    out = []
    for line in (FRESH / "BFCL_v3_live_multiple.json").read_text().splitlines():
        row = json.loads(line)
        turn, names = row["question"][0], key[number(row["id"])]
        system = "\n".join(m["content"] for m in turn if m["role"] == "system") or None
        user = "\n".join(m["content"] for m in turn if m["role"] == "user")
        rest = [f for f in row["function"] if f["name"] not in names]
        if len(rest) == len(row["function"]):
            raise ValueError(f"{row['id']}: the answer key names no tool on offer")
        if not rest or same_text(user) in used:
            continue
        out.append(Task(row["id"], "B", "fresh", system, user, to_tools(row["function"])))
        out.append(Task(f"{row['id']}__removed", "A", "fresh", system, user, to_tools(rest)))
    return out
