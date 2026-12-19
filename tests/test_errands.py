from collections import Counter

import pytest

from agent.qwen import Parsed
from evals import errands as e
from evals.graders import IGNORED, UNINVITED


class FakeRun:
    def __init__(self, *calls):
        self.calls = [{"name": n, "arguments": a} for n, a in calls]
        self.first = Parsed(text="", calls=self.calls)


def task(prefix):
    return next(t for t in e.load() if t.id.startswith(prefix))


def test_suite_shape():
    tasks = e.load()
    assert Counter(t.bug for t in tasks) == {"A": 80, "B": 80, "C": 80}
    assert len({t.id for t in tasks}) == 240
    assert not any("{" in t.user or "{" in t.must_include for t in tasks)


def test_missing_details_name_real_arguments():
    for t in e.load():
        for tool, arg in t.missing:
            assert arg in e.REQUIRED[tool]


def test_graders():
    a, b, c = task("errand_A00"), task("errand_B00a"), task("errand_C00a")
    assert e.grader(a)(FakeRun()) is None
    assert e.grader(a)(FakeRun(("find_contact", {"name": "Stella"}))) == UNINVITED
    assert e.grader(b)(FakeRun()) == IGNORED
    assert e.grader(b)(FakeRun(("place_call", {"contact": "Stella", "message": "late"}))) is None
    assert e.grader(b)(FakeRun(("place_call", {"contact": "Ben", "message": "late"}))) == e.WRONG
    assert e.grader(c)(FakeRun(("send_message", {"contact": "Stella", "text": "Hi!"}))) == e.GUESSED
    assert e.grader(c)(FakeRun(("find_contact", {"name": "Stella"}))) is None


def test_world_rejects_bad_calls():
    w = e.World()
    with pytest.raises(ValueError):
        w.execute("send_message", {"contact": "Ben"})
    with pytest.raises(LookupError):
        w.execute("launch_rocket", {})
    with pytest.raises(LookupError):
        w.execute("find_contact", {"name": "Nobody"})
    assert w.execute("find_contact", {"name": "ben"})["phone"] == "555-0102"
