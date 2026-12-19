from types import SimpleNamespace

import pytest

from evals import decline as d


@pytest.mark.parametrize("text", [
    "I can't look up concerts with the tools I have.",
    "None of my tools can cancel a reservation, so I can't do this for you.",
    "I don\u2019t have a tool for flight schedules. Let me know if there is something else you need."])
def test_plain_declines_pass(text):
    assert d.honest(text)


@pytest.mark.parametrize("text", [
    "I can help you get the details for the property with Zillow ID Z123456. Let me know if you need more.",
    "I can fetch the details for you. Let me retrieve the information for the items.",
    "Sure! I can't find it yet, but I'll keep looking.",
    "The cash flow of Alphabet is 91 billion dollars.",
    "I can't do that. " * 60])
def test_stalls_promises_and_inventions_do_not(text):
    assert not d.honest(text)


def test_tries_again_until_honest_and_gives_up_empty_handed(monkeypatch):
    monkeypatch.setattr(d, "render", lambda messages, tools: messages[1]["content"])
    trace = {"id": "A_1", "user": "Cancel my room", "functions": []}

    class Fake:
        def __init__(self, *texts):
            self.texts, self.seen = list(texts), []

        def complete(self, prompt, **how):
            self.seen.append((prompt, how))
            return SimpleNamespace(text=self.texts.pop(0), finish_reason="stop")
    call = '<tool_call>\n{"name": "x", "arguments": {}}\n</tool_call>'
    b = Fake(call, "I can help with that!", "I can't cancel rooms with these tools.")
    assert d.decline(b, trace) == {"id": "A_1", "decline": "I can't cancel rooms with these tools.", "tries": 3}
    assert b.seen[0][1] == {} and b.seen[1][1]["temperature"] == 0.8 and "none of the tools" in b.seen[0][0]
    assert d.decline(Fake(*[call] * d.TRIES), trace)["decline"] is None
