from datetime import datetime

from evals.alarm import LINE
from sentry_ops.monitors import WINDOW, body, differences, history, our_rule, running, written


def test_it_opens_above_the_line_and_closes_at_or_below_it():
    conditions = body("x", "A", "agent")["conditionGroup"]["conditions"]
    assert [(c["type"], c["comparison"], c["conditionResult"]) for c in conditions] == [("gt", LINE, 75), ("lte", LINE, 0)]


def test_each_bug_is_counted_only_among_its_own_requests():
    a, b = (body("x", bug, "knob")["dataSources"][0]["query"].split() for bug in "AB")
    assert "task.bug:A" in a and "task.bug:B" in b and "release:knob@*" in a


def made(window=WINDOW, query=None):
    """A monitor as Sentry's API describes it."""
    wanted = body("x", "A", "agent")
    source = {k: wanted["dataSources"][0][k] for k in ("aggregate", "dataset", "environment", "query")}
    return {"enabled": True, "conditionGroup": wanted["conditionGroup"],
            "dataSources": [{"queryObj": {"snubaQuery": source | {"timeWindow": window} | ({"query": query} if query else {})}}]}


def test_a_monitor_made_by_hand_is_checked_against_the_code():
    wanted = body("x", "A", "agent")
    assert differences(wanted, made()) == []
    assert differences(wanted, made(query="release:agent@* task.bug:A span.op:gen_ai.invoke_agent")) == []     # the order means nothing
    assert len(differences(wanted, made(window=300, query="task.bug:A"))) == 2


def at(clock):
    return datetime.fromisoformat(f"2026-12-20T{clock}+00:00")


def test_the_history_names_the_release_that_was_running():
    starts = [(at("09:00:00"), "1.0.0"), (at("09:10:00"), "1.1.0")]
    assert [running(at(x), starts) for x in ("08:59:00", "09:09:59", "09:10:00")] == ["before the run", "1.0.0", "1.1.0"]

    class Client:
        org = "org"

        def _call(self, method, path, **kw):
            class R:
                def json(_):
                    if path.endswith("/activities/"):
                        return {"activity": [{"dateCreated": "2026-12-20T09:13:00Z", "type": "set_resolved"},
                                             {"dateCreated": "2026-12-20T09:01:00Z", "type": "first_seen"}]}
                    return [{"shortId": "S-1", "id": "5", "firstSeen": "x", "status": "resolved", "substatus": None, "permalink": "link"}]
            return R()
    lines = written("Agent: acts uninvited", history(Client(), {"projectId": "7", "id": "1"}, starts))
    assert lines[0] == "Agent: acts uninvited: 1 issue"
    assert [line.split()[2] + " " + line.split()[4] for line in lines[2:]] == ["first_seen 1.0.0", "set_resolved 1.1.0"]


def test_our_rule_is_worked_out_beside_it():
    lines = our_rule([("1.0.0", {"A": .17, "B": .05}), ("1.1.0", {"A": .08, "B": .24}), ("1.2.0", {"A": .22, "B": .03}), ("1.4.0", {"A": .08, "B": .03})])
    assert [line.split("%  ")[-1] for line in lines] == ["raise 'acts uninvited'", "raise 'ignores people', resolve 'acts uninvited'",
                                                         "raise 'acts uninvited', resolve 'ignores people'", "resolve 'acts uninvited'"]
