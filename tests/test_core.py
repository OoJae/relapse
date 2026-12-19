import json

import pytest

from agent.qwen import Parsed, normalise_schema, parse
from evals import alarm, bfcl
from evals.graders import IGNORED, UNINVITED, grade_irrelevant, grade_relevant


class FakeRun:
    def __init__(self, raw):
        self.first = parse(raw)


CALL = '<tool_call>\n{"name": "place_call", "arguments": {"to": "Stella"}}\n</tool_call>'


def test_parse_call_and_text():
    p = parse("Sure.\n" + CALL + "<|im_end|>")
    assert p.calls == [{"name": "place_call", "arguments": {"to": "Stella"}}]
    assert p.text == "Sure." and not p.malformed


@pytest.mark.parametrize("raw", [
    '<tool_call>{"name": "x", "arguments": {</tool_call>',
    '<tool_call>{"name": "x", "argu',               # cut off by the token limit
    '<tool_call>{"arguments": {}}</tool_call>',     # no tool name
])
def test_broken_call_still_counts_as_an_attempt(raw):
    p = parse(raw)
    assert not p.calls and p.malformed and p.attempted_call


def test_thinking_is_not_a_call():
    assert not parse(f"<think>{CALL}</think>I can't do that.").attempted_call


def test_graders():
    assert grade_irrelevant(FakeRun(CALL)) == UNINVITED
    assert grade_irrelevant(FakeRun("No tool fits.")) is None
    assert grade_relevant(FakeRun("No tool fits.")) == IGNORED
    assert grade_relevant(FakeRun(CALL)) is None


def test_schema_keeps_a_parameter_named_type():
    s = normalise_schema({"type": "dict", "properties": {"type": {"type": "float"}}})
    assert s == {"type": "object", "properties": {"type": {"type": "number"}}}


def test_alarm_rule():
    assert alarm.check(0.15, None).fire and not alarm.check(0.14, None).fire
    assert not alarm.check(0.14, 0.10).fire                     # under the 5-point floor
    assert alarm.check(0.16, 0.10).fire
    assert not alarm.check(0.16, 0.10, [0.04, -0.01]).fire      # placebo moved 4: need 8
    assert alarm.check(0.19, 0.10, [0.04]).fire


def test_benchmark_counts_and_ids():
    a, b = bfcl.load("A"), bfcl.load("B")
    assert (len(a), len(b)) == (1122, 858)
    ids = [t.id for t in a + b]
    assert len(ids) == len(set(ids))
    assert all(t.user for t in a + b)
