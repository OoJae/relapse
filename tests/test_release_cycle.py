"""The whole loop offline: traces out of Sentry, and the release judge acting on it."""
import json
from http.server import BaseHTTPRequestHandler, HTTPServer
from threading import Thread

import httpx
import pytest
import sentry_sdk

from agent import loop, telemetry
from agent.qwen import to_tools
from evals import alarm, run_eval
from evals.graders import UNINVITED, grade_irrelevant
from sentry_ops import judge_release
from sentry_ops.client import Sentry
from tests import test_telemetry as tt
from train import rows
from train.export_from_sentry import TrimmedPayload, to_trace

FN = {"name": "Get Rain", "description": "Pluie à São Paulo.", "parameters": {
    "type": "dict", "required": ["city"], "properties": {"city": {"type": "string"}, "at": {"type": "float"}}}}


@pytest.fixture(autouse=True)
def sentry():
    tt.ENVELOPES.clear()
    telemetry.init("errand-agent@1.0.0", "harvest", dsn="https://k@o0.ingest.sentry.io/0",
                   transport=tt.Capture)
    yield
    sentry_sdk.init()


def harvested():
    run = loop.run_agent(task_id="A_1", user="Réserve un vol", tools=to_tools([FN]),
                         backend=tt.FakeBackend('<tool_call>{"name": "Get Rain", "arguments": {"city": "x"}}</tool_call>'),
                         grade=grade_irrelevant, common={"task.bug": "A"})
    local = {"id": "A_1", "bug": "A", "user": "Réserve un vol", "functions": [FN], "gold": [],
             "failure": run.failure, "text": run.first.text, "calls": run.first.calls, "malformed": 0,
             "capped": False, "decline": "Aucun outil ne convient.", "trace_id": run.trace_id, "release": "1.0.0"}
    chat = next(s for s in tt.spans() if tt.value(s["attributes"]["sentry.op"]) == "gen_ai.chat")
    return local, {k: tt.value(v) for k, v in chat["attributes"].items()}


def test_a_row_rebuilt_from_the_span_is_identical():
    local, attributes = harvested()
    remote = to_trace(attributes, local["trace_id"], local)
    assert rows.a_failures([remote]) == rows.a_failures([local]) != []


def test_a_trimmed_span_is_rejected():
    local, attributes = harvested()
    attributes["gen_ai.tool.definitions"] = attributes["gen_ai.tool.definitions"][:-20]
    with pytest.raises(TrimmedPayload):
        to_trace(attributes, local["trace_id"], local)


def test_the_story_in_rates():
    state = {}
    assert alarm.judge(state, {"A": 0.25, "B": 0.06}) == [("raise", "A")]
    assert alarm.judge(state, {"A": 0.05, "B": 0.20}) == [("resolve", "A"), ("raise", "B")]
    assert alarm.judge(state, {"A": 0.20, "B": 0.05}) == [("raise", "A"), ("resolve", "B")]


def test_noise_neither_raises_nor_resolves():
    state = {}
    alarm.judge(state, {"A": 0.25, "B": 0.06})
    assert alarm.judge(state, {"A": 0.14, "B": 0.10}) == []


def test_the_experiment_under_the_final_rule():
    """The figures quoted in CHANGES_TO_PLAN.md, entry 3."""
    from evals.gates import rates
    base = rates("1.0.0", "base", 0)
    for arm, reopened in (("naive_b", 5), ("placebo", 2)):
        back = 0
        for seed in range(5):
            state = {}
            assert alarm.judge(state, base) == [("raise", "A")]
            assert alarm.judge(state, rates("1.1.0", "fix_a", seed)) == [("resolve", "A"), ("raise", "B")]
            back += ("raise", "A") in alarm.judge(state, rates("1.2.0", arm, seed))
        assert back == reopened


def test_acting_on_sentry_never_sends_a_substatus():
    sent = []

    def api(request):
        sent.append((request.method, request.url.path, request.content.decode()))
        return httpx.Response(200, json=[{"id": "7"}] if request.method == "GET" else {})
    client = Sentry("org", "token", transport=httpx.MockTransport(api))
    state = {"A": alarm.Bug(open=True, opened_at=0.25), "B": alarm.Bug()}
    failing = {"id": "b1", "bug": "B", "failure": "ignored_request", "trace_id": "a" * 32, "span_id": "b" * 16}
    judge_release.act(client, "errands", "1.1.0", state, {"A": 0.05, "B": 0.2}, [failing])
    put = [s for s in sent if s[0] == "PUT"]
    assert len(put) == 1 and json.loads(put[0][2]) == {
        "status": "resolved", "statusDetails": {"inRelease": "errand-agent@1.1.0"}}
    assert "substatus" not in str(sent)
    events = [i.payload.json for e in tt.ENVELOPES for i in e.items if i.headers.get("type") == "event"]
    assert len(events) == 1 and events[0]["fingerprint"] == ["errand-agent", "ignored_request"]
    assert events[0]["contexts"]["trace"]["trace_id"] == "a" * 32


def test_span_listing_follows_every_page():
    def api(request):
        second = "cursor" in request.url.params
        link = f'<https://x/>; rel="next"; results="{"false" if second else "true"}"; cursor="0:100:0"'
        return httpx.Response(200, json={"data": [{"id": "2" if second else "1"}]}, headers={"Link": link})
    client = Sentry("org", "token", transport=httpx.MockTransport(api))
    assert [s["id"] for s in client.spans("q", ["id"], "p")] == ["1", "2"]


@pytest.mark.parametrize("suite,n", [("bfcl", 4), ("errands", 6)])
def test_runner_end_to_end_and_resume(suite, n, tmp_path, monkeypatch, capsys):
    hits = []

    class Stub(BaseHTTPRequestHandler):
        def do_POST(self):
            hits.append(1)
            self.rfile.read(int(self.headers["Content-Length"]))
            body = json.dumps({"model": "m", "choices": [{"text": "No.", "finish_reason": "stop"}],
                               "usage": {"prompt_tokens": 5, "completion_tokens": 2}}).encode()
            self.send_response(200); self.send_header("Content-Length", str(len(body)))
            self.end_headers(); self.wfile.write(body)

        def log_message(self, *a):
            pass
    server = HTTPServer(("127.0.0.1", 0), Stub)
    Thread(target=server.serve_forever, daemon=True).start()
    monkeypatch.delenv("SENTRY_DSN", raising=False)
    monkeypatch.setattr("sys.argv", ["run_eval", "--base-url", f"http://127.0.0.1:{server.server_port}",
                        "--model", "m", "--release", "9.9.9", "--arm", "t", "--seed", "0",
                        "--limit", "2", "--suite", suite, "--out", str(tmp_path)])
    run_eval.main(); run_eval.main()           # the second call must not repeat any work
    server.shutdown()
    assert len(hits) == n
    out = [json.loads(x) for x in next(tmp_path.glob("*.jsonl")).read_text().splitlines()]
    assert len(out) == n and all(r["trace_id"] and r["span_id"] for r in out)
    assert {r["bug"] for r in out if r["failure"]} == {"B"}
