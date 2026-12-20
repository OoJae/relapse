"""Checks the spans the SDK would really send, by capturing its envelopes offline."""
import json

import pytest
import sentry_sdk
from sentry_sdk.transport import Transport

from agent import loop, telemetry
from agent.backend import Completion
from evals.graders import UNINVITED, grade_irrelevant

ENVELOPES = []


class Capture(Transport):
    def capture_envelope(self, envelope):
        ENVELOPES.append(envelope)


class FakeBackend:
    model = "relapse-test"

    def __init__(self, *texts):
        self.texts = list(texts)

    def complete(self, prompt):
        return Completion(self.texts.pop(0), 100, 10, "stop", 0.5, self.model)


TOOLS = [{"type": "function", "function": {
    "name": "place_call", "description": "Phone someone.",
    "parameters": {"type": "object", "properties": {"to": {"type": "string"}}}}}]
CALL = '<tool_call>{"name": "place_call", "arguments": {"to": "Stella"}}</tool_call>'


def value(x):
    return x["value"] if isinstance(x, dict) and "value" in x else x


def spans():
    sentry_sdk.flush()
    found = []
    for env in ENVELOPES:
        for item in env.items:
            if item.headers.get("type") == "span":
                body = item.payload.json or json.loads(item.payload.get_bytes())
                found += body.get("items", [body])
    return found


@pytest.fixture(autouse=True)
def sentry(monkeypatch):
    ENVELOPES.clear()
    monkeypatch.setattr(loop, "render", lambda messages, tools: "prompt")
    telemetry.init("errand-agent@1.0.0", "test", dsn="https://k@o0.ingest.sentry.io/0",
                   transport=Capture)
    yield
    sentry_sdk.init()


def run(*texts, execute=None, grade=grade_irrelevant, task="t1"):
    return loop.run_agent(task_id=task, user="What is the capital of Peru?", tools=TOOLS,
                          backend=FakeBackend(*texts), grade=grade, execute=execute,
                          common={"exp.arm": "base"}, usd_per_second=0.001)


def test_span_tree_matches_the_spec():
    result = run(CALL, "Done.", execute=lambda name, args: {"ok": True})
    got = spans()
    by_op = {}
    for s in got:
        by_op.setdefault(value(s["attributes"]["sentry.op"]), []).append(s)
    assert {k: len(v) for k, v in by_op.items()} == {
        "gen_ai.invoke_agent": 1, "gen_ai.chat": 2, "gen_ai.execute_tool": 1}
    root = by_op["gen_ai.invoke_agent"][0]
    for child in by_op["gen_ai.chat"] + by_op["gen_ai.execute_tool"]:
        assert child["parent_span_id"] == root["span_id"]
        assert child["trace_id"] == root["trace_id"] == result.trace_id
        assert value(child["attributes"]["exp.arm"]) == "base"
    chat = by_op["gen_ai.chat"][0]["attributes"]
    assert value(chat["gen_ai.usage.input_tokens"]) == 100
    assert value(chat["gen_ai.cost.total_tokens"]) == pytest.approx(0.0005)
    assert result.failure == UNINVITED and root["status"] == "error"
    assert value(root["attributes"]["failure.type"]) == UNINVITED


def test_payload_hashes_verify():
    run("No tool fits.")
    for s in spans():
        a = s["attributes"]
        for key in ("input.messages", "tool.definitions", "output.messages"):
            if f"gen_ai.{key}" in a:
                assert telemetry.digest(value(a[f"gen_ai.{key}"])) == value(a[f"payload.sha256.{key}"])


def test_every_run_gets_its_own_trace():
    a, b = run("No.", task="t1"), run("No.", task="t2")
    assert a.trace_id and a.trace_id != b.trace_id


def test_tool_failure_is_marked_and_the_run_continues():
    def boom(name, args):
        raise ValueError("no such contact")
    result = run(CALL, "Sorry.", execute=boom, grade=lambda r: None)
    tool = [s for s in spans() if value(s["attributes"]["sentry.op"]) == "gen_ai.execute_tool"][0]
    assert tool["status"] == "error" and value(tool["attributes"]["error.type"]) == "ValueError"
    assert result.reply == "Sorry."


def test_nothing_sent_names_this_computer():
    import socket
    run("Lima.")
    sentry_sdk.capture_exception(ValueError("alarm"))
    sentry_sdk.flush()
    sent = "".join(item.payload.get_bytes().decode() for e in ENVELOPES for item in e.items)
    assert "invoke_agent" in sent and '"server_name":"relapse"' in sent
    assert socket.gethostname() not in sent


def test_every_span_of_a_turn_carries_its_conversation():
    loop.run_agent(task_id="t1", user="Call Stella", tools=TOOLS, backend=FakeBackend(CALL, "Done."), grade=lambda r: None,
                   execute=lambda name, args: {"ok": True}, conversation_id="late-1.1.0",
                   history=[{"role": "user", "content": "Hi"}, {"role": "assistant", "content": "Hello"}])
    got = spans()
    assert len(got) == 4 and {value(s["attributes"]["gen_ai.conversation.id"]) for s in got} == {"late-1.1.0"}
    root = next(s for s in got if value(s["attributes"]["sentry.op"]) == "gen_ai.invoke_agent")
    assert "Hello" in value(root["attributes"]["gen_ai.input.messages"])
