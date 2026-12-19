import json
from pathlib import Path

import pytest

from evals import bfcl
from train.build_pool import parse_calls, shingles

POOL = Path(__file__).resolve().parent.parent / "data/pool.jsonl"


def test_parse_calls():
    names = ["Get Prices", "Get Prices By Day", "x.y"]
    got = parse_calls('[Get Prices By Day(day="a, (b)", n=3), x.y(o={"k": [1, None]})]', names)
    assert got == [{"name": "Get Prices By Day", "arguments": {"day": "a, (b)", "n": 3}},
                   {"name": "x.y", "arguments": {"o": {"k": [1, None]}}}]
    assert parse_calls("[unknown(a=1)]", names) is None
    assert parse_calls("[x.y(a=some_variable)]", names) is None


@pytest.fixture(scope="module")
def pool():
    return [json.loads(x) for x in POOL.read_text().splitlines()]


def test_pool_is_disjoint_from_the_benchmark(pool):
    tasks = bfcl.load("A") + bfcl.load("B")
    seen = set().union(*(shingles(t.user) for t in tasks))
    names = {f["function"]["name"].lower() for t in tasks for f in t.tools}
    for r in pool:
        assert not shingles(r["user"]) & seen
        assert not {f["name"].lower() for f in r["functions"]} & names


def test_requests_are_never_shared_between_bugs_or_folds(pool):
    assert len({r["user"] for r in pool}) == len(pool)


def test_b_prompts_offer_the_gold_tool(pool):
    for r in pool:
        names = {f["name"] for f in r["functions"]}
        if r["bug"] == "B":
            assert r["gold"] and {c["name"] for c in r["gold"]} <= names
        else:
            assert names and not r["gold"]
