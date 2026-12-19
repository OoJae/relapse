import json

import pytest

from evals import controls, dial


def search(calls_at, low, high):
    """Run the settings the way the job does, on a made-up model."""
    calls = {}
    while (b := dial.next_setting(calls, low, high)) is not None:
        assert b not in calls
        calls[b] = calls_at(b)
    return calls


def test_settings_cover_the_trained_models_without_wide_gaps():
    calls = search(lambda b: int(1980 / (1 + 2.718 ** -(b / 3))), 680, 1103)
    assert set(dial.START) <= set(calls) and len(calls) <= dial.MAX_RUNS
    inside = sorted(c for c in calls.values())
    assert inside[0] <= 680 and inside[-1] >= 1103
    assert all(b - a <= dial.MAX_GAP for a, b in zip(inside, inside[1:]) if b > 680 and a < 1103)


def test_settings_reach_further_out_when_the_range_is_not_covered():
    calls = search(lambda b: int(990 + 15 * b), 680, 1103)
    assert min(calls.values()) <= 680 and max(calls.values()) >= 1103


def test_search_always_ends():
    assert len(search(lambda b: 500 if b < 0.3 else 1500, 680, 1103)) == dial.MAX_RUNS


def test_mistakes_are_counted_for_both_bugs():
    bug = {"a1": "A", "a2": "A", "b1": "B", "b2": "B"}
    assert dial.score({"a1": True, "a2": False, "b1": True, "b2": False}, bug) == (2, 2)


def test_gain_compares_at_the_same_number_of_calls():
    curve = [(1000, 200), (800, 300)]
    assert dial.expected(curve, 900) == 250
    assert dial.gain(900, 250, curve) == 0
    assert dial.gain(900, 250 - 99, curve) == pytest.approx(5.0)     # 99 fewer mistakes in 1,980 prompts
    with pytest.raises(ValueError):
        dial.expected(curve, 1200)


def test_verdict():
    assert dial.verdict([0.5] * 27 + [4.0] * 3).startswith("ONE DIAL")
    assert dial.verdict([0.5] * 26 + [4.0] * 4).startswith("TRAINING ADDED")
    assert dial.verdict([0.5] * 20 + [-4.0] * 10).startswith("TRAINING DID WORSE")


def test_decisions_agree_with_the_graders(tmp_path, monkeypatch):
    monkeypatch.setattr(dial, "N", 4)
    rows = [("a1", "A", "uninvited_call"), ("a2", "A", None), ("b1", "B", "ignored_request"), ("b2", "B", None)]
    p = tmp_path / "x.jsonl"
    p.write_text("\n".join(json.dumps({"id": i, "bug": b, "failure": f}) for i, b, f in rows))
    assert dial.decisions(p) == {"a1": True, "a2": False, "b1": False, "b2": True}


TOOL = {"function": {"name": "send_invoice", "description": "Email an invoice to a customer.",
                     "parameters": {"required": ["customer"], "properties": {"customer": {}}}}}


def test_code_check():
    ok = {"name": "send_invoice", "arguments": {"customer": "Ada"}}
    assert controls.allowed("Email the invoice to Ada", ok, [TOOL])
    assert not controls.allowed("What is the weather in Lagos?", ok, [TOOL])
    assert not controls.allowed("Email the invoice to Ada", {**ok, "arguments": {"customer": ""}}, [TOOL])
    assert not controls.allowed("Email the invoice to Ada", {**ok, "name": "other"}, [TOOL])


def test_a_blocked_call_fixes_one_bug_and_causes_the_other():
    call = {"name": "x", "arguments": {}}
    a = {"bug": "A", "failure": "uninvited_call", "calls": [call], "malformed": 0}
    b = {"bug": "B", "failure": None, "calls": [call, call], "malformed": 0}
    assert controls.guard(a, [False])["failure"] is None
    assert controls.guard(a, [True])["failure"] == "uninvited_call"
    assert controls.guard(b, [False, False])["failure"] == "ignored_request"
    assert controls.guard(b, [False, True])["failure"] is None
    quiet = {"bug": "B", "failure": "ignored_request", "calls": [], "malformed": 0}
    assert controls.guard(quiet, [])["failure"] == "ignored_request"


def test_prompt_choice_counts_both_bugs():
    rows = {n: [{"failure": "x"}] * k for n, k in (("short", 5), ("both", 3), ("steps", 3))}
    assert controls.choose(rows) == "both"
