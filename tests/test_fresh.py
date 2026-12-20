import json

from evals import bfcl


def test_every_fresh_request_comes_twice_and_the_right_tool_is_really_gone():
    tasks = {t.id: t for t in bfcl.fresh()}
    number = lambda i: i.split("-")[0]  # noqa: E731
    answers = {number(r["id"]): {n for c in r["ground_truth"] for n in c} for r in
               map(json.loads, (bfcl.FRESH / "possible_answer/BFCL_v3_live_multiple.json").read_text().splitlines())}
    with_tool = [t for t in tasks.values() if t.bug == "B"]
    assert len(with_tool) * 2 == len(tasks) and len(with_tool) > 500
    for t in with_tool:
        twin, names = tasks[t.id + "__removed"], answers[number(t.id)]
        offered, left = ({f["function"]["name"] for f in x.tools} for x in (t, twin))
        assert names & offered and left and not names & left and twin.user == t.user


def test_no_fresh_request_was_seen_before():
    old = {bfcl.same_text(t.user) for bug in "AB" for t in bfcl.load(bug)}
    assert not old & {bfcl.same_text(t.user) for t in bfcl.fresh()}
