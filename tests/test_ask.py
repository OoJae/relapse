import json

import pytest

from agent import ask
from agent.backend import Completion
from evals import errands
from evals.graders import IGNORED, UNINVITED, grade_irrelevant, grade_relevant

CALL = {"name": "send_message", "arguments": {"contact": "Ben", "text": "late"}}
CALLS = f"<tool_call>\n{json.dumps(CALL)}\n</tool_call>"


class Says:
    """An agent with a script: what it says on its first turn, then on its second."""
    model = "fake"

    def __init__(self, *lines, seconds=1.0):
        self.lines, self.seconds = list(lines), seconds

    def complete(self, prompt, **_):
        return Completion(self.lines.pop(0), 10, 5, "stop", self.seconds, "fake")


def run(cautious, eager, yes, grade, execute=None):
    asked = []

    def answer(question, call):
        asked.append((question, call))
        return yes
    r = ask.run_agent(task_id="t", user="Text Ben I'm late", tools=errands.TOOLS, cautious=cautious, eager=eager,
                      answer=answer, grade=grade, execute=execute, system="s")
    return r, asked


def test_agreement_never_bothers_the_user():
    r, asked = run(Says(CALLS), Says(CALLS), None, grade_relevant)
    assert (r.decision, asked, r.failure, r.calls) == ("act", [], None, [CALL])
    r, asked = run(Says("Hello!"), Says("Hi!"), None, grade_irrelevant)
    assert (r.decision, asked, r.failure, r.reply) == ("reply", [], None, "Hello!")


@pytest.mark.parametrize("cautious, eager", [("Sure.", CALLS), (CALLS, "Sure.")])
def test_disagreement_asks_and_the_answer_decides(cautious, eager):
    r, asked = run(Says(cautious), Says(eager), True, grade_relevant)
    assert r.decision == "ask" and r.answer and r.calls == [CALL] and r.failure is None
    assert asked == [("Should I use send message? (contact: Ben, text: late)", CALL)]
    r, _ = run(Says(cautious), Says(eager), False, grade_irrelevant)
    assert r.calls == [] and r.reply == "Sure." and r.failure is None


def test_a_wrong_answer_is_still_a_failure():
    assert run(Says("Sure."), Says(CALLS), True, grade_irrelevant)[0].failure == UNINVITED
    assert run(Says("Sure."), Says(CALLS), False, grade_relevant)[0].failure == IGNORED


def test_a_confident_mistake_is_not_caught():
    assert run(Says(CALLS), Says(CALLS), False, grade_irrelevant)[0].failure == UNINVITED


def test_the_wait_is_the_slower_agent_but_both_are_paid_for():
    r, _ = run(Says("a", seconds=1.0), Says("b", seconds=3.0), None, grade_irrelevant)
    assert (r.seconds, r.gpu_seconds, r.output_tokens) == (3.0, 4.0, 10)


def test_after_a_yes_the_agent_that_wanted_the_tool_finishes_the_job():
    world = errands.World()
    r, _ = run(Says("Sure."), Says(CALLS, "Sent."), True, grade_relevant, world.execute)
    assert world.log == [("send_message", CALL["arguments"])] and r.reply == "Sent." and r.messages[-1]["content"] == "Sent."


def test_two_calls_at_once_cost_the_longer_one():
    for first, second in ((2.0, 5.0), (3.0, 3.0)):
        price = ask.Shared(10.0)
        assert price(first) + price(second) == 10 * max(first, second)
