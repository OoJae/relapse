"""Build the prompt pool that training traces are harvested from (ToolACE, Apache-2.0).

  A prompts: a real request, offered 1-3 tools from a nearby topic, none of which fits.
  B prompts: a real request, offered its own tools, with the known correct call.

The pool is only prompts. Training rows come later, from what the agent did with them.
Anything that overlaps the held-out benchmark is dropped.
"""
from __future__ import annotations

import ast
import json
import math
import random
import re
from collections import Counter, defaultdict
from pathlib import Path

from agent.qwen import to_tools
from evals import bfcl

ROOT = Path(__file__).resolve().parent.parent
MARKER = "Here is a list of functions in JSON format that you can invoke:"
STOP = set("a an the of to for and or in on with by from at is are be this that it as you i me my "
           "can could please get find provide given specific based information data using use "
           "what how need want would like have some your about details retrieve return returns".split())
N_A, N_B, N_TEST = 2400, 3600, 300


def words(text: str) -> list[str]:
    text = re.sub(r"([a-z])([A-Z])", r"\1 \2", text).replace("_", " ").lower()
    return [w[:-1] if w.endswith("s") and len(w) > 3 else w
            for w in re.findall(r"[a-z]{3,}", text) if w not in STOP]


def parse_calls(answer: str, names: list[str]) -> list[dict] | None:
    """Parse '[Name(k=v), Other(k=v)]'. Tool names may contain spaces. None if unsure."""
    body, calls = answer.strip()[1:-1].strip(), []
    while body:
        name = next((n for n in sorted(names, key=len, reverse=True)
                     if body.startswith(n + "(")), None)
        if name is None:
            return None
        rest, depth, quote, end = body[len(name):], 0, None, None
        for i, ch in enumerate(rest):
            if quote:
                quote = None if ch == quote and rest[i - 1] != "\\" else quote
            elif ch in "\"'":
                quote = ch
            elif ch in "([{":
                depth += 1
            elif ch in ")]}":
                depth -= 1
                if depth == 0:
                    end = i
                    break
        if end is None:
            return None
        try:
            node = ast.parse("f" + rest[: end + 1], mode="eval").body
            if node.args or any(k.arg is None for k in node.keywords):
                return None
            calls.append({"name": name,
                          "arguments": {k.arg: ast.literal_eval(k.value) for k in node.keywords}})
            json.dumps(calls[-1])
        except (SyntaxError, ValueError, TypeError):
            return None
        body = rest[end + 1:].lstrip(" ,\n")
    return calls or None


def load_rows() -> tuple[list[dict], Counter]:
    rows, dropped = [], Counter()
    for i, x in enumerate(json.loads((ROOT / "data/raw/toolace/data.json").read_text())):
        if len(x["conversations"]) != 2:
            dropped["multi-turn"] += 1
            continue
        user, answer = (c["value"].strip() for c in x["conversations"])
        if not (answer.startswith("[") and answer.endswith("]")):
            dropped["no call in answer"] += 1
            continue
        if "Role definition" in user or len(user) > 900:
            dropped["odd or long prompt"] += 1
            continue
        try:
            tools = json.JSONDecoder().raw_decode(x["system"].split(MARKER, 1)[1].lstrip())[0]
            tools = [{k: t[k] for k in ("name", "description", "parameters")} for t in tools]
            to_tools(tools)
        except (IndexError, KeyError, ValueError, AttributeError, TypeError):
            dropped["unparsed tools"] += 1
            continue
        calls = parse_calls(answer, [t["name"] for t in tools])
        if not calls:
            dropped["unparsed call"] += 1
            continue
        rows.append({"id": f"toolace_{i}", "user": user, "tools": tools, "gold": calls})
    return rows, dropped


def shingles(text: str, n: int = 6) -> set:
    w = re.findall(r"\w+", text.lower())
    return {" ".join(w[i:i + n]) for i in range(max(1, len(w) - n + 1))}


class Index:
    """Small TF-IDF cosine index over tool names and descriptions."""

    def __init__(self, docs: list[str]):
        counts = [Counter(words(d)) for d in docs]
        df = Counter(w for c in counts for w in c)
        self.idf = {w: math.log(len(docs) / n) for w, n in df.items()}
        self.post, self.vec = defaultdict(list), []
        for i, c in enumerate(counts):
            v = self._norm(c)
            self.vec.append(v)
            for w, x in v.items():
                self.post[w].append((i, x))

    def _norm(self, c: Counter) -> dict:
        v = {w: (1 + math.log(n)) * self.idf[w] for w, n in c.items() if w in self.idf}
        size = math.sqrt(sum(x * x for x in v.values())) or 1.0
        return {w: x / size for w, x in v.items()}

    def search(self, text: str, k: int) -> list[tuple[int, float]]:
        score = defaultdict(float)
        for w, x in self._norm(Counter(words(text))).items():
            for i, y in self.post[w]:
                score[i] += x * y
        return sorted(score.items(), key=lambda s: (-s[1], s[0]))[:k]

    def between(self, i: int, j: int) -> float:
        a, b = self.vec[i], self.vec[j]
        return sum(x * b.get(w, 0.0) for w, x in a.items())


def might_fit(tool: dict, asked: set, score: float) -> bool:
    """Err towards dropping a tool. A fitting tool labelled "none fits" would teach the
    model to ignore valid requests, which is exactly the side effect we want to measure."""
    name = set(words(tool["name"]))
    if not name:                                  # "Get Data": could mean anything
        return True
    return score > 0.30 or len(name & asked) / len(name) >= 0.6


def main() -> None:
    rng = random.Random(20261219)
    rows, dropped = load_rows()
    held_out = [t for bug in "AB" for t in bfcl.load(bug)]
    seen = set().union(*(shingles(t.user) for t in held_out))
    held_tools = {f["function"]["name"].lower() for t in held_out for f in t.tools}

    clean, users = [], set()
    for r in rows:
        if r["user"] in users:
            dropped["duplicate prompt"] += 1
        elif shingles(r["user"]) & seen:
            dropped["overlaps benchmark prompt"] += 1
        elif any(t["name"].lower() in held_tools for t in r["tools"]):
            dropped["shares a benchmark tool name"] += 1
        else:
            users.add(r["user"])
            clean.append(r)
    rng.shuffle(clean)

    tools = list({t["name"]: t for r in clean for t in r["tools"]}.values())
    where = {t["name"]: i for i, t in enumerate(tools)}
    index = Index([f"{t['name']} {t['name']} {t['description']}" for t in tools])

    def near_misses(row) -> list[dict] | None:
        own = [where[t["name"]] for t in row["tools"]]
        picks, asked = [], set(words(row["user"]))
        for i, score in index.search(row["user"], 80):
            if score < 0.08:
                break
            # A tool close to the right one may do the same job under another name.
            if i in own or any(index.between(i, o) > 0.15 for o in own):
                continue
            if might_fit(tools[i], asked, score):
                continue
            if any(index.between(i, p) > 0.6 for p in picks):
                continue
            picks.append(i)
            if len(picks) == 3:
                break
        return [tools[i] for i in picks[: rng.randint(1, 3)]] if picks else None

    out, need = [], N_A + N_TEST
    cursor = 0
    while need and cursor < len(clean):
        row, cursor = clean[cursor], cursor + 1
        offered = near_misses(row)
        if offered:
            out.append({"id": "A_" + row["id"], "bug": "A", "user": row["user"],
                        "functions": offered, "gold": []})
            need -= 1
        else:
            dropped["no near-miss tools found"] += 1
    for row in clean[cursor: cursor + N_B + N_TEST]:   # never the same request as an A prompt
        out.append({"id": "B_" + row["id"], "bug": "B", "user": row["user"],
                    "functions": row["tools"], "gold": row["gold"]})

    for bug in "AB":
        group = [r for r in out if r["bug"] == bug]
        for n, r in enumerate(group):
            r["fold"] = "unseen" if n < N_TEST else "train"
    path = ROOT / "data/pool.jsonl"
    path.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in out))
    print("dropped", dict(dropped))
    print("usable rows", len(clean), "distinct tools", len(tools))
    print("pool", Counter((r["bug"], r["fold"]) for r in out))


if __name__ == "__main__":
    main()
