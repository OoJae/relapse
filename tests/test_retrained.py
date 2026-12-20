import pytest

from evals.retrained import compare


def row(failure):
    return {"failure": failure}


def test_counts_only_matching_verdicts():
    assert compare({"a": row(None), "b": row("x")}, {"a": row("x"), "b": row("y")}) == (1, 2)


def test_refuses_runs_over_different_requests():
    with pytest.raises(ValueError):
        compare({"a": row(None)}, {"b": row(None)})
