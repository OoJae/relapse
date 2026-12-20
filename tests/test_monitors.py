from evals.alarm import LINE
from sentry_ops.monitors import body


def test_it_opens_above_the_line_and_closes_at_or_below_it():
    conditions = body("x", "A", "benchmark", LINE)["conditionGroup"]["conditions"]
    assert [(c["type"], c["comparison"], c["conditionResult"]) for c in conditions] == [("gt", LINE, 75), ("lte", LINE, 0)]


def test_each_bug_is_counted_only_among_its_own_requests():
    a, b = (body("x", bug, "benchmark", LINE)["dataSources"][0]["query"] for bug in "AB")
    assert "task.bug:A" in a and "task.bug:B" in b
