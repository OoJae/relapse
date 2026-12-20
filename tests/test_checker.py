import json
from collections import Counter

import pytest

from evals import dial as D
from evals import plain_calls
from relapse.__main__ import main
from relapse.check import KNOB, REAL, SAME, THIN, TRADE, WORSE, Case, check
from relapse.sources import FromSentry, from_file

BUG = D.bugs()


def runs(called):
    return {i: Case(BUG[i] == "B", acted) for i, acted in called.items()}


def people(n, uninvited, ignored):
    """n requests of each kind, with that many mistakes: the same people every time."""
    return {f"a{i}": Case(False, i < uninvited) for i in range(n)} | {f"b{i}": Case(True, i >= ignored) for i in range(n)}


@pytest.fixture(scope="module", params=["calls that ran", "written calls too"])
def saved(request):
    load = D.decisions if request.param == "calls that ran" else lambda p: plain_calls.load(p)[0]
    dial = {f"{D.setting(p):+g}": load(p) for p in D.DIAL.glob("1.0.0__dial*__seed0.jsonl")}
    trained = {(a, s): load(D.RAW / f"{r}__{a}__seed{s}.jsonl") for a, r in D.ARMS.items() for s in D.SEEDS}
    return request.param, load(D.RAW / "1.0.0__base__seed0.jsonl"), dial, trained


def test_same_verdict_as_the_study_on_all_30_models(saved):
    which, base, dial, trained = saved
    curve, knob = [D.score(d, BUG) for d in dial.values()], {k: runs(d) for k, d in dial.items()}
    seen = Counter()
    for name, called in trained.items():
        calls, wrong = D.score(called, BUG)
        report = check(runs(base), runs(called), knob)
        gain = D.gain(min(calls, max(c for c, _ in curve)), wrong, curve)
        assert report.knob["gain"] == pytest.approx(gain, abs=0.02)      # the checker also counts the untouched model as a setting
        assert report.verdict in ({REAL} if gain > D.MARGIN else {KNOB, SAME}), name
        seen[REAL if gain > D.MARGIN else "same"] += 1
    assert seen == ({"same": 29, REAL: 1} if which == "calls that ran" else {"same": 24, REAL: 6})


def test_the_knob_never_beats_itself(saved):
    _, base, dial, _ = saved
    for out, called in dial.items():
        rest = {k: runs(d) for k, d in dial.items() if k != out}
        assert check(runs(base), runs(called), rest).verdict in (KNOB, SAME, THIN), out
        assert check(runs(base), runs(called)).verdict in (TRADE, SAME, THIN), out      # and without knob runs it does not guess


def test_verdicts_without_knob_runs():
    before = people(1000, 200, 100)
    assert check(before, people(1000, 80, 50)).verdict == REAL
    assert check(before, people(1000, 300, 200)).verdict == WORSE
    assert check(before, people(1000, 80, 250)).verdict == TRADE
    assert check(before, people(1000, 80, 100)).verdict == TRADE           # the other "did not change", but nobody can promise that
    assert check(before, people(1000, 300, 100)).verdict == WORSE
    assert check(before, before).verdict == SAME


def test_a_few_identical_answers_prove_nothing():
    report = check(people(10, 2, 1), people(10, 2, 1))
    assert report.verdict == THIN and not report.safe


def test_a_coarse_knob_is_refused():
    before, after = people(1000, 200, 100), people(1000, 100, 170)
    assert "between them" in check(before, after, {"-4": people(1000, 20, 400)}).why


def test_one_knob_run_that_changed_nothing():
    before = people(1000, 200, 100)
    assert check(before, before, {"0": before}).verdict == SAME


def test_far_past_the_last_setting_is_refused():
    report = check(people(1000, 200, 100), people(1000, 600, 10), {"+1": people(1000, 220, 90)})
    assert report.verdict == THIN and "further up" in report.why


def test_both_kinds_of_test_are_needed():
    half = {i: c for i, c in people(500, 50, 5).items() if not c.needed}
    assert check(half, half).verdict == THIN


def test_different_cases_are_refused():
    with pytest.raises(ValueError, match="different cases"):
        check(people(10, 1, 1), people(11, 1, 1))


def write(path, cases):
    path.write_text("".join(json.dumps({"id": i, "needed": c.needed, "acted": c.acted}) + "\n" for i, c in cases.items()))
    return str(path)


def test_command_line(tmp_path, capsys):
    before, good = write(tmp_path / "before.jsonl", people(1000, 200, 100)), write(tmp_path / "good.jsonl", people(1000, 80, 50))
    trade = write(tmp_path / "trade.jsonl", people(1000, 80, 250))
    assert main(["check", before, good]) == 0
    out = capsys.readouterr().out
    assert "REAL GAIN" in out and out.startswith("before.jsonl  ->  good.jsonl")       # names, not whole paths
    assert main(["check", before, trade, "--json"]) == 1
    assert json.loads(capsys.readouterr().out)["cost"] == ["ignores requests"]
    assert main(["check", before, str(tmp_path / "none.jsonl")]) == 3


def test_reads_this_projects_own_results():
    assert from_file(D.RAW / "1.0.0__base__seed0.jsonl") == runs(D.decisions(D.RAW / "1.0.0__base__seed0.jsonl"))


def test_reads_every_page_of_a_release():
    pages = {"": ([{"task.id": "x", "task.bug": "A", "span.status": "ok"}], "two"),
             "two": ([{"task.id": "y", "task.bug": "B", "span.status": "internal_error"}], None)}
    asked = []

    def get(params):
        asked.append(dict(params))
        return pages[dict(params).get("cursor", "")]
    source = FromSentry("org", "1", "task.bug:B", where="environment:benchmark", get=get)
    assert source.release("agent@1.0.0") == {"x": Case(False, False), "y": Case(True, False)}
    assert asked[0]["query"] == "span.op:gen_ai.invoke_agent release:agent@1.0.0 environment:benchmark"
