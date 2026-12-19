from evals.gates import gate1, gate2, gate3, gate4

BASE = {"A": 0.25, "B": 0.06}
FIX = [{"A": 0.05, "B": 0.20}] * 3
NAIVE = [{"A": 0.20, "B": 0.07}] * 3
CALM = [{"A": 0.06, "B": 0.19}] * 3


def test_gate1():
    assert gate1(BASE) == "PASS"
    assert gate1({"A": 0.14, "B": 0.06}) == gate1({"A": 0.25, "B": 0.11}) == "STOP"


def test_gate2():
    assert gate2(BASE, FIX) == "PASS"
    assert gate2(BASE, FIX[:2] + [{"A": 0.05, "B": 0.08}]) == "PASS"          # two of three is enough
    assert gate2(BASE, FIX[:2] + [{"A": 0.15, "B": 0.20}]) == "STOP"          # one seed did not halve A
    assert gate2(BASE, FIX[:1] + [{"A": 0.05, "B": 0.08}] * 2) == "STOP"


def test_gate3():
    assert gate3(BASE, FIX, NAIVE, CALM) == "PASS"
    assert gate3(BASE, FIX, NAIVE[:2] + [{"A": 0.08, "B": 0.07}], CALM) == "EXTEND"
    assert gate3(BASE, FIX, [{"A": 0.20, "B": 0.18}] * 3, CALM) == "STOP"     # B was never fixed
    assert gate3(BASE, FIX, NAIVE, CALM[:2] + [{"A": 0.22, "B": 0.2}]) == "STOP"   # placebo moved as much


def test_gate4():
    good = {"A": 0.12, "B": 0.085}
    assert gate4(BASE, [good] * 5) == "PASS"
    assert gate4(BASE, [good] * 4 + [{"A": 0.13, "B": 0.05}]) == "STOP"       # one seed lets A back in
    assert gate4(BASE, [good] * 4 + [{"A": 0.05, "B": 0.10}]) == "STOP"       # one seed ignores people
    assert gate4(BASE, [{"A": 0.05, "B": 0.0}] * 5) == "PASS"                 # better than base is fine
