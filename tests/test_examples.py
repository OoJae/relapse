from evals.examples import flips


def test_a_request_must_flip_and_flip_back():
    assert flips("B", False, True, False) and flips("A", True, False, True)
    assert not flips("B", False, True, True) and not flips("A", True, False, False)
    assert not flips("A", False, True, False)
