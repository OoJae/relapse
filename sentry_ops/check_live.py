"""Step 0: does Sentry really do the two things this project rests on?

  1. An issue resolved in a release stays resolved for older releases and reopens as
     "regressed" on a newer one. Nothing here sets that state; we only read it.
  2. Prompts and answers come back out of Sentry byte for byte, the largest ones included.

Uses its own release names and its own issue in the sweep project, so the real issues stay clean.
Reads .env: SENTRY_ORG, SENTRY_AUTH_TOKEN, SENTRY_DSN_SWEEP.   python -m sentry_ops.check_live
"""
from __future__ import annotations

import json
import os
import time
from pathlib import Path

import sentry_sdk

from agent import loop, telemetry
from agent.backend import Completion
from agent.qwen import to_tools
from evals.graders import UNINVITED
from sentry_ops import judge_release
from sentry_ops.client import Sentry
from train.export_from_sentry import PAYLOADS

ROOT = Path(__file__).resolve().parents[1]


def load_env(path: Path = ROOT / ".env") -> None:
    for line in path.read_text().splitlines():
        key, eq, value = line.strip().removeprefix("export ").partition("=")
        if eq and not key.startswith("#"):
            os.environ.setdefault(key.strip(), value.strip().strip("'\""))


def wait_for(what: str, look, limit: float = 240, pause: float = 4):
    end = time.time() + limit
    while time.time() < end:
        if (found := look()) is not None:
            return found
        time.sleep(pause)
    raise TimeoutError(f"gave up waiting for {what} after {limit:.0f}s")


class Recorded:
    """Plays back an answer the model really gave."""
    model = "qwen3-1.7b"

    def __init__(self, trace: dict):
        blocks = [f"<tool_call>\n{json.dumps(c, ensure_ascii=False)}\n</tool_call>" for c in trace["calls"]]
        self.text = "\n".join(([trace["text"]] if trace["text"] else []) + blocks)

    def complete(self, prompt: str, **_) -> Completion:
        return Completion(self.text, len(prompt) // 4, len(self.text) // 4, "stop", 0.5, "qwen3-1.7b")


def send(release: str, dsn: str | None, bug: str, trace: dict, alarm: bool = True):
    """One real failing run as a trace, and the alarm raised on it."""
    telemetry.init(release, "step0", dsn=dsn)
    run = loop.run_agent(task_id=trace["id"], user=trace["user"], tools=to_tools(trace["functions"]),
                         backend=Recorded(trace), grade=lambda *a, **k: UNINVITED,
                         common={"exp.arm": "step0", "exp.seed": 0, "task.bug": "A"})
    if alarm:
        judge_release.NAMES["step0"] = bug
        judge_release.raise_bug("step0", 0.2, 0.15, {"id": trace["id"], "trace_id": run.trace_id, "span_id": run.span_id})
    sentry_sdk.flush(timeout=30)
    return run


def regression(client, project: str, slug: str, dsn: str | None, trace: dict, stamp: str) -> list[tuple[str, bool]]:
    name, bug = f"step0-{stamp}", f"step0_{stamp}"
    for v in ("1.0.0", "1.1.0", "1.2.0"):
        client.create_release(f"{name}@{v}", [slug])

    def seen(n: int):
        issue = client.issue(project, bug)
        return issue if issue and int(issue["count"]) >= n else None

    def state(issue: dict) -> str:
        return f"{issue['status']}/{issue.get('substatus')}"
    send(f"{name}@1.0.0", dsn, bug, trace)
    first = wait_for("the issue to appear", lambda: seen(1))
    print("1.0.0 fails      ->", state(first))
    client.resolve(first["id"], f"{name}@1.1.0")
    fixed = wait_for("the issue to resolve", lambda: (i := seen(1)) and (i if i["status"] == "resolved" else None))
    print("resolved in 1.1.0 ->", state(fixed))
    send(f"{name}@1.0.0", dsn, bug, trace)
    old = wait_for("the old release's event", lambda: seen(2))
    print("1.0.0 fails again ->", state(old))
    send(f"{name}@1.2.0", dsn, bug, trace)
    new = wait_for("the new release's event", lambda: seen(3))
    print("1.2.0 fails      ->", state(new))
    return [("a resolved issue stays resolved for an older release", old["status"] == "resolved"),
            ("a newer release reopens it as regressed", (new["status"], new.get("substatus")) == ("unresolved", "regressed"))]


def payloads(client, project: str, slug: str, dsn: str | None, traces: list[dict], stamp: str) -> list[tuple[str, bool]]:
    out = []
    for trace in traces:
        run = send(f"step0-{stamp}@1.0.0", dsn, "", trace, alarm=False)
        hit = wait_for("the chat span", lambda: next(iter(client.spans(
            f"span.op:gen_ai.chat trace:{run.trace_id}", ["id", "trace", "timestamp"], project)), None))
        got = client.span(slug, hit["id"], hit["trace"], hit["timestamp"])
        size = sum(len(str(got.get(f"gen_ai.{k}", "")).encode()) for k in PAYLOADS)
        same = all(telemetry.digest(got.get(f"gen_ai.{k}", "")) == got.get(f"payload.sha256.{k}") for k in PAYLOADS)
        out.append((f"a {size / 1000:.1f} kB conversation comes back unchanged", same))
    return out


def main() -> int:
    load_env()
    client, dsn = Sentry(), os.environ["SENTRY_DSN_SWEEP"]
    project = dsn.rstrip("/").rsplit("/", 1)[1]
    slug = next(p["slug"] for p in client._call("GET", f"/organizations/{client.org}/projects/").json() if p["id"] == project)
    rows = [json.loads(x) for x in (ROOT / "data/harvest/1.0.0__seed0.jsonl").read_text().splitlines()]
    rows = sorted((r for r in rows if r["failure"] and r["calls"]), key=lambda r: len(json.dumps(r)))
    stamp = time.strftime("%m%d%H%M%S")
    checks = payloads(client, project, slug, dsn, [rows[len(rows) // 2], rows[-1]], stamp)
    checks += regression(client, project, slug, dsn, rows[len(rows) // 2], stamp)
    for what, ok in checks:
        print("PASS" if ok else "FAIL", what)
    return 0 if all(ok for _, ok in checks) else 1


if __name__ == "__main__":
    raise SystemExit(main())
