"""Run held-out benchmark prompts through a model server, one Sentry trace per prompt.

    python -m evals.run_eval --release 1.0.0 --arm base --seed 0 --model default_model

Results append to JSONL and finished prompts are skipped, so an interrupted run resumes.
With no SENTRY_DSN set, spans are created but not sent.
"""
from __future__ import annotations

import argparse
import json
import math
import random
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

import sentry_sdk

from agent import ask, loop, telemetry
from agent.backend import Backend
from agent.qwen import to_tools
from evals import bfcl, errands
from evals.graders import grade_irrelevant, grade_relevant

ROOT = Path(__file__).resolve().parent.parent
GRADE = {"A": grade_irrelevant, "B": grade_relevant}


def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    if n == 0:
        return (0.0, 1.0)
    p, d = k / n, 1 + z * z / n
    mid = (p + z * z / (2 * n)) / d
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return (mid - half, mid + half)


def summarise(rows: list[dict]) -> dict:
    out = {}
    for key in sorted({r["bug"] for r in rows}) + sorted({r["split"] for r in rows}):
        group = [r for r in rows if key in (r["bug"], r["split"])]
        if group:
            k, n = sum(r["failure"] is not None for r in group), len(group)
            lo, hi = wilson(k, n)
            out[key] = {"failures": k, "n": n, "rate": round(k / n, 4),
                        "ci95": [round(lo, 4), round(hi, 4)],
                        "malformed": sum(r["malformed"] > 0 for r in group),
                        "capped": sum(r["capped"] for r in group),
                        "mean_output_tokens": round(sum(r["output_tokens"] for r in group) / n, 1)}
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base-url", default="http://127.0.0.1:8080")
    ap.add_argument("--model", required=True)
    ap.add_argument("--adapters", help="adapter path, for servers that pick one per request")
    ap.add_argument("--release", required=True)
    ap.add_argument("--arm", required=True)
    ap.add_argument("--seed", type=int, required=True)
    ap.add_argument("--environment", default="sweep")
    ap.add_argument("--package", default="errand-agent", help="the name before the @ in the Sentry release")
    ap.add_argument("--usd-per-hour", type=float, help="price of the GPU; only meaningful with one worker")
    ap.add_argument("--suite", choices=["bfcl", "errands", "spare", "fresh"], default="bfcl")
    ap.add_argument("--workers", type=int, default=8)
    ap.add_argument("--limit", type=int, help="first N prompts of each bug, for smoke tests")
    ap.add_argument("--out", type=Path, default=ROOT / "results/raw")
    ap.add_argument("--call-bias", type=float, help="added to the score of the token that opens a tool call (evals/dial.py)")
    ap.add_argument("--ask", action="store_true", help="two agents, and a question when they disagree (agent/ask.py); "
                    "--base-url and --call-bias are then the cautious agent's")
    ap.add_argument("--eager-url", help="where the eager agent is served; the same server unless given")
    ap.add_argument("--eager-bias", type=float)
    ap.add_argument("--minutes", type=float, help="mix the two bugs and spread the runs evenly over this long, so Sentry's "
                    "monitors see a steady stream")
    ap.add_argument("--note", help="a prompt from evals/controls.py, added to the system prompt")
    args = ap.parse_args()

    telemetry.init(f"{args.package}@{args.release}", args.environment)
    if args.suite == "bfcl":
        tasks = [t for bug in "AB" for t in bfcl.load(bug)[: args.limit]]
    elif args.suite == "fresh":
        tasks = bfcl.fresh()[: args.limit]
    elif args.suite == "spare":   # pool prompts kept out of every training set, for choosing the dose
        from evals.harvest import pool
        tasks = [bfcl.Task(r["id"], bug, "spare", None, r["user"], to_tools(r["functions"]))
                 for bug in "AB" for r in pool(bug, "unseen")[: args.limit]]
    else:
        tasks = [t for bug in "ABC" for t in [x for x in errands.load() if x.bug == bug][: args.limit]]
    args.out.mkdir(parents=True, exist_ok=True)
    suffix = "" if args.suite == "bfcl" else f"__{args.suite}"
    path = args.out / f"{args.release}__{args.arm}__seed{args.seed}{suffix}.jsonl"
    rows = [json.loads(x) for x in path.read_text().splitlines()] if path.exists() else []
    wanted, done = {t.id for t in tasks}, {r["id"] for r in rows}
    todo = [t for t in tasks if t.id not in done]
    if args.minutes:
        random.Random(0).shuffle(todo)

    def server(url, bias):
        from evals.dial import TOOL_CALL
        extra = {"adapters": args.adapters} if args.adapters else {}
        return Backend(url, args.model, extra=extra if bias is None else {**extra, "logit_bias": {str(TOOL_CALL): bias}})
    note = ""
    if args.note:
        from evals.controls import NOTES
        note = "\n" + NOTES[args.note]
    backend = server(args.base_url, args.call_bias)
    eager = server(args.eager_url or args.base_url, args.eager_bias) if args.ask else None
    common = {"exp.arm": args.arm, "exp.seed": args.seed}
    lock, started = threading.Lock(), time.time()

    def one(task, turn):
        if args.minutes:
            time.sleep(max(0.0, started + 60 * args.minutes * turn / len(todo) - time.time()))
        if args.suite == "errands":
            how = dict(tools=errands.TOOLS, grade=errands.grader(task), system=errands.SYSTEM,
                       execute=errands.World().execute)
        else:
            how = dict(tools=task.tools, grade=GRADE[task.bug], system=(task.system or loop.SYSTEM) + note)
        how |= dict(task_id=task.id, user=task.user, common={**common, "task.bug": task.bug, "task.split": task.split})
        usd = args.usd_per_hour / 3600 if args.usd_per_hour else None
        if args.ask:
            # The user wants the tool exactly when the request needs one. The two agents share a GPU at the same time, so each is
            # charged half of it.
            run = ask.run_agent(cautious=backend, eager=eager, answer=lambda question, call: task.bug == "B",
                                usd_per_second=usd / 2 if usd else None, **how)
        else:
            run = loop.run_agent(backend=backend, usd_per_second=usd, **how)
        asked = {"decision": run.decision, "question": run.question, "answer": run.answer, "gpu_seconds": round(run.gpu_seconds, 3),
                 "opinions": {who: said.attempted_call for who, said in run.opinions.items()}} if args.ask else {}
        return {**asked, "id": task.id, "bug": task.bug, "split": task.split, "failure": run.failure,
                "calls": run.first.calls, "malformed": len(run.first.malformed),
                "text": run.first.text, "capped": run.capped, "input_tokens": run.input_tokens,
                "output_tokens": run.output_tokens, "seconds": round(run.seconds, 3),
                "trace_id": run.trace_id, "span_id": run.span_id,
                "steps": run.steps, "all_calls": run.calls, "reply": run.reply}

    with path.open("a") as f, ThreadPoolExecutor(args.workers) as pool:
        jobs = [pool.submit(one, t, i) for i, t in enumerate(todo)]
        for i, job in enumerate(as_completed(jobs), 1):
            row = job.result()  # a server error stops the run: no silent gaps
            with lock:
                rows.append(row)
                f.write(json.dumps(row, ensure_ascii=False) + "\n")
                f.flush()
            if i % 100 == 0 or i == len(jobs):
                print(f"{i}/{len(jobs)} in {time.time() - started:.0f}s", flush=True)
    sentry_sdk.flush(timeout=300)

    rows = [r for r in rows if r["id"] in wanted]
    assert len(rows) == len(tasks), f"{len(rows)} results for {len(tasks)} prompts"
    print(json.dumps(summarise(rows), indent=1))


if __name__ == "__main__":
    main()
