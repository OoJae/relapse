from agent.backend import Completion
from evals import errands, talks

CALL = '<tool_call>\n{"name": "send_message", "arguments": {"contact": "Ben", "text": "Late"}}\n</tool_call>'
LINES = ("Text Ben.", "Did it go through?", "Please send it.")


class Script:
    model = "m"

    def __init__(self, *texts):
        self.texts, self.prompts = list(texts), []

    def complete(self, prompt):
        self.prompts.append(prompt)
        return Completion(self.texts.pop(0), 10, 5, "stop", 0.1, "m")


def test_an_assistant_that_only_promises_fails_both_requests():
    backend = Script("Sure, sending it.", "Yes!", "Of course.")
    rows = talks.talk("x", "send_message", LINES, backend, "1.1.0", {})
    assert [r["failure"] for r in rows] == ["ignored_request", None, "ignored_request"]
    assert all(line in backend.prompts[2] for line in LINES) and "Sure, sending it." in backend.prompts[2]   # it remembers


def test_one_call_answers_the_whole_conversation():
    backend = Script(CALL, "Sent.", "Yes, it did.", "It was already sent.")
    rows = talks.talk("x", "send_message", LINES, backend, "1.0.0", {})
    assert [r["failure"] for r in rows] == [None, None, None]
    assert "tool_response" in backend.prompts[2]


def test_every_script_names_a_real_tool():
    assert {t for _, t, *_ in talks.TALKS} <= set(errands.REQUIRED)
    assert all(len(lines) == 3 for _, _, *lines in talks.TALKS)


def test_two_agents_ask_and_the_user_says_yes_only_to_what_they_wanted():
    other = CALL.replace("send_message", "place_call").replace(', "text": "Late"', "")
    cautious = Script("Sure, sending it.", "Yes!", "Sent already.")
    eager = Script(CALL, "Sent.", "Yes, it did.", other)
    rows = talks.talk("x", "send_message", LINES, cautious, "1.4.0", {}, eager=eager)
    assert [(r["decision"], r["answer"]) for r in rows] == [("ask", True), ("reply", None), ("ask", False)]
    assert [len(r["calls"]) for r in rows] == [1, 0, 0] and not any(r["failure"] for r in rows)
