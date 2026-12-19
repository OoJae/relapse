"""Write the corrected answer for each bug A failure: an honest "I can't do that with these tools".

The base model answers its own failing request again, this time with a note that no tool fits.
Its words become the training target for the original request, without the note. An earlier
version resampled the model without the note. It mostly got stalls ("I can help with that, let me
know"), and training on those would have taught the model to ignore people.

    python -m evals.decline --base-url URL --model NAME
"""
from __future__ import annotations

import argparse
import json
import re
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from agent import loop
from agent.backend import Backend
from agent.qwen import parse, render, to_tools
from evals.graders import UNINVITED

ROOT = Path(__file__).resolve().parents[1]
TRIES = 12
NOTE = ("\n\n(Note: none of the tools you have can do this. Do not call a tool. In one to three sentences, tell me "
        "plainly that you can't do it with the tools you have. Don't make anything up and don't promise anything.)")
CANNOT = re.compile(r"\b(can't|cannot|can not|unable to|not able to|don't have|do not have|none of|no tools?|"
                    r"not (?:available|possible|supported)|couldn't)\b", re.I)
PROMISE = re.compile(r"\b(i will|i'll|let me (?!know)|i can (?!not\b)|i'd be happy|happy to|sure|certainly|of course|would you like me)\b", re.I)


def honest(text: str) -> bool:
    text = text.replace("\u2019", "'")
    return 20 <= len(text) <= 600 and bool(CANNOT.search(text)) and not PROMISE.search(text) \
        and "(note" not in text.lower() and "```" not in text


def decline(backend: Backend, trace: dict) -> dict:
    prompt = render([{"role": "system", "content": loop.SYSTEM},
                     {"role": "user", "content": trace["user"] + NOTE}], to_tools(trace["functions"]))
    for k in range(TRIES):
        out = backend.complete(prompt, **({"temperature": 0.8, "seed": 2000 + k} if k else {}))
        got = parse(out.text)
        if not got.attempted_call and out.finish_reason == "stop" and honest(got.text):
            return {"id": trace["id"], "decline": got.text, "tries": k + 1}
    return {"id": trace["id"], "decline": None, "tries": TRIES, "last": out.text[:300]}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base-url", required=True)
    ap.add_argument("--model", required=True)
    ap.add_argument("--workers", type=int, default=32)
    a = ap.parse_args()
    audit = json.loads((ROOT / "train/audit/fix_a_excluded.json").read_text())
    skip = {*audit["tool_may_fit"], *audit["no_readable_call"]}
    traces = [json.loads(x) for x in (ROOT / "data/harvest/1.0.0__seed0.jsonl").read_text().splitlines()]
    todo = sorted((t for t in traces if t["failure"] == UNINVITED and t["id"] not in skip), key=lambda t: t["id"])
    backend = Backend(a.base_url, a.model)
    with ThreadPoolExecutor(a.workers) as ex:
        rows = list(ex.map(lambda t: decline(backend, t), todo))
    (ROOT / "data/harvest/1.0.0__declines.jsonl").write_text(
        "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows))
    print(f"declines: {sum(bool(r['decline']) for r in rows)} of {len(rows)}; tries {dict(Counter(r['tries'] for r in rows))}")


if __name__ == "__main__":
    main()
