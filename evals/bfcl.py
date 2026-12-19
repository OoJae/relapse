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
