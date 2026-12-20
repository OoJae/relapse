import pytest

from evals.ask_first import exact, judge


def people(acts, bugs="AAAABBBB"):
    return {i: (b, a == "1") for i, (b, a) in enumerate(zip(bugs, acts, strict=True))}


def test_silent_mistakes_questions_and_chance():
    #        A A A A B B B B
    base = people("11001110")          # wrong on A0, A1 and B3
    r = judge(base, people("10001000"), people("11001110"))
    # both act on A0 (a silent mistake); both stay out on B3 (another); they disagree on A1, B1 and B2
    assert (r["before"], r["after"], r["asked"], r["useful"]) == (3, 2, 3, 1)
    assert r["A"]["after"] == 0.25 and r["B"]["after"] == 0.25 and r["chance"] == pytest.approx(9 / 8)
    assert r["per_mistake"] == 3 and r["wrong answers"][0.1] == pytest.approx(2.3)


def test_the_three_checks_can_each_fail():
    base = people("11001110")
    same = judge(base, base, base)
    assert same["checks"] == {"both bugs lower": False, "twice as good as chance": True, "asks on at most 25%": True}
    everything = judge(base, people("00000000"), people("11111111"))
    assert everything["after"] == 0 and not everything["checks"]["asks on at most 25%"] and not everything["checks"]["twice as good as chance"]


def test_runs_over_different_requests_are_refused():
    with pytest.raises(ValueError):
        judge(people("1", "A"), people("11", "AB"), people("1", "A"))


def test_exact_test():
    assert exact(0, 0) == 1 and exact(5, 5) == 1 and exact(0, 10) == pytest.approx(2 / 1024)
