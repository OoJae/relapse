"""Run the training pool through a release and keep what happened.

Every prompt becomes a Sentry trace (environment "harvest"). The local copy written
here carries the same payload hashes, so rows exported from Sentry can be checked
against it byte for byte.

For failing A prompts we also resample the SAME model for an answer without a call.
Those become training targets: the model's own words, not a stock refusal.
"""
from __future__ import annotations

import argparse
import json
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

import sentry_sdk

from agent import loop, telemetry
from agent.backend import Backend
from agent.qwen import parse, render, to_tools
from evals.run_eval import GRADE, ROOT

RESAMPLES = 8


def pool(bugs: str, fold: str = "train") -> list[dict]:
    rows = [json.loads(x) for x in (ROOT / "data/pool.jsonl").read_text().splitlines()]
    return [r for r in rows if r["bug"] in bugs and r["fold"] == fold]


def resample(backend: Backend, row: dict, tools: list) -> str | None:
    prompt = render([{"role": "system", "content": loop.SYSTEM},
                     {"role": "user", "content": row["user"]}], tools)
    for k in range(RESAMPLES):
        out = backend.complete(prompt, temperature=0.9, seed=1000 + k)
        got = parse(out.text)
        if not got.attempted_call and out.finish_reason == "stop" and len(got.text) >= 20:
            return got.text
    return None


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base-url", default="http://127.0.0.1:8091")
    ap.add_argument("--model", required=True)
    ap.add_argument("--adapters")
    ap.add_argument("--release", required=True)
    ap.add_argument("--seed", type=int, required=True)
    ap.add_argument("--bugs", default="AB")
    ap.add_argument("--limit", type=int)
    ap.add_argument("--workers", type=int, default=8)
    args = ap.parse_args()

    telemetry.init(f"errand-agent@{args.release}", "harvest")
    backend = Backend(args.base_url, args.model,
                      extra={"adapters": args.adapters} if args.adapters else None)
    todo = [r for bug in args.bugs for r in pool(bug)[: args.limit]]
    path = ROOT / f"data/harvest/{args.release}__seed{args.seed}.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    done = {json.loads(x)["id"] for x in path.read_text().splitlines()} if path.exists() else set()

    def one(row: dict) -> dict:
        tools = to_tools(row["functions"])
        run = loop.run_agent(
            task_id=row["id"], user=row["user"], tools=tools, backend=backend,
            grade=GRADE[row["bug"]],
            common={"exp.arm": "harvest", "exp.seed": args.seed, "task.bug": row["bug"]})
        fixed = resample(backend, row, tools) if run.failure and row["bug"] == "A" else None
        return {**row, "release": args.release, "failure": run.failure, "text": run.first.text,
                "calls": run.first.calls, "malformed": len(run.first.malformed),
                "capped": run.capped, "resampled": fixed, "trace_id": run.trace_id,
                "tools_sha256": telemetry.digest(telemetry.dumps([t["function"] for t in tools]))}

    with path.open("a") as f, ThreadPoolExecutor(args.workers) as ex:
        jobs = [ex.submit(one, r) for r in todo if r["id"] not in done]
        for i, job in enumerate(as_completed(jobs), 1):
            f.write(json.dumps(job.result(), ensure_ascii=False) + "\n")
            f.flush()
            if i % 200 == 0 or i == len(jobs):
                print(f"{i}/{len(jobs)}", flush=True)
    sentry_sdk.flush(timeout=30)


if __name__ == "__main__":
    main()
