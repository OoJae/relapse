"""Turn harvested traces into the training set for each experiment arm.

A row is {prompt, completion}: the exact text the model saw, and what it should have
said. Every arm gets the same number of rows, so arms differ in content, not in size.
"""
from __future__ import annotations

import json
import random

from agent import loop
from agent.qwen import render, to_tools
from evals.graders import IGNORED, UNINVITED

N = 300


def completion(text: str, calls: list[dict]) -> str:
    """Qwen3's own assistant format (checked against the chat template in the tests)."""
    blocks = [f"<tool_call>\n{json.dumps(c, ensure_ascii=False)}\n</tool_call>" for c in calls]
    return "\n".join(([text] if text else []) + blocks)


def row(trace: dict, text: str, calls: list[dict], why: str) -> dict:
    prompt = render([{"role": "system", "content": loop.SYSTEM},
                     {"role": "user", "content": trace["user"]}], to_tools(trace["functions"]))
    return {"prompt": prompt, "completion": completion(text, calls), "why": why,
            "source": trace["id"], "trace_id": trace["trace_id"], "release": trace["release"]}


def a_failures(traces: list[dict]) -> list[dict]:
    return [row(t, t["decline"], [], "A failure, corrected") for t in traces
            if t["failure"] == UNINVITED and t.get("decline")]


def b_failures(traces: list[dict]) -> list[dict]:
    return [row(t, "", t["gold"], "B failure, corrected") for t in traces
            if t["failure"] == IGNORED]


def passing(traces: list[dict], bug: str | None = None) -> list[dict]:
    """Traces that went right, with the output exactly as the model gave it."""
    return [row(t, t["text"], t["calls"], f"{t['bug']} pass, unchanged") for t in traces
            if t["failure"] is None and not t["malformed"] and not t["capped"]
            and (bug is None or t["bug"] == bug)]


def take(rows: list[dict], n: int, rng: random.Random, what: str) -> list[dict]:
    if len(rows) < n:
        raise ValueError(f"need {n} rows of {what}, have {len(rows)}")
    return rng.sample(sorted(rows, key=lambda r: r["source"]), n)


def build(arm: str, seed: int, base: list[dict], fixed: list[dict] | None = None) -> list[dict]:
    """`base` = traces from 1.0.0, `fixed` = traces from this seed's 1.1.0."""
    rng = random.Random(f"{arm}-{seed}")
    old_a = lambda n: take(a_failures(base), n, random.Random(f"A-{seed}"), "A failures")
    new_b = lambda n: take(b_failures(fixed), n, rng, "B failures at 1.1.0")
    if arm == "fix_a":
        out = old_a(N)
    elif arm == "naive_b":
        out = new_b(N)
    elif arm == "placebo":
        out = take(passing(fixed), N, rng, "passing traces")
    elif arm == "replay":
        out = new_b(N * 4 // 5) + old_a(N)[: N // 5]
    elif arm == "paired":
        out = new_b(N // 2) + take(passing(fixed, "A"), N // 2, rng, "passing A traces")
    elif arm == "joint":     # trained from the base model, so it gets both budgets
        out = old_a(N) + take(b_failures(fixed), N, rng, "B failures at 1.1.0")
    else:
        raise ValueError(f"unknown arm {arm}")
    rng.shuffle(out)
    return out
