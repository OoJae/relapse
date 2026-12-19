"""The live check itself, run against a stand-in that follows Sentry's documented rules."""
import pytest
import sentry_sdk

from sentry_ops import check_live as c
from tests import test_telemetry as tt

FN = {"name": "Get Rain", "description": "Rain today.", "parameters": {"type": "dict", "properties": {}, "required": []}}
TRACE = {"id": "A_1", "user": "Cancel my room, café", "functions": [FN], "text": "", "calls": [{"name": "Get Rain", "arguments": {}}]}


class FakeSentry:
    def __init__(self, trims=False, reopens=True):
        self.events, self.fixed, self.state, self.spans_seen = 0, None, ("unresolved", "new"), {}
        self.trims, self.reopens = trims, reopens

    def arrive(self):
        """Take in what the SDK has sent since the last look."""
        chats = [x for x in tt.spans() if tt.value(x["attributes"]["gen_ai.operation.name"]) == "chat"]
        for x in chats:
            self.spans_seen[x["trace_id"]] = (x["span_id"], {k: tt.value(v) for k, v in x["attributes"].items()})
        events = [item.payload.json for env in tt.ENVELOPES for item in env.items if item.headers.get("type") == "event"]
        for e in events[self.events:]:
            if self.fixed and self.reopens and e["release"].split("@")[1] >= self.fixed:
                self.state = ("unresolved", "regressed")
        self.events = len(events)

    def create_release(self, version, projects): ...

    def issue(self, project, bug):
        self.arrive()
        return {"id": "7", "count": str(self.events), "status": self.state[0], "substatus": self.state[1]} if self.events else None

    def resolve(self, issue_id, release):
        self.fixed, self.state = release.split("@")[1], ("resolved", None)

    def spans(self, query, fields, project):
        self.arrive()
        trace = query.split("trace:")[1]
        return [{"id": self.spans_seen[trace][0], "trace": trace, "timestamp": "t"}] if trace in self.spans_seen else []

    def span(self, project, span_id, trace_id, timestamp):
        a = dict(self.spans_seen[trace_id][1])
        if self.trims:
            a["gen_ai.tool.definitions"] = a["gen_ai.tool.definitions"][:10]
        return a


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    tt.ENVELOPES.clear()
    real = c.telemetry.init
    monkeypatch.setattr(c.telemetry, "init", lambda release, env, dsn=None: real(
        release, env, dsn="https://k@o0.ingest.sentry.io/0", transport=tt.Capture))

    def few_looks(what, look, **_):      # what is coming is already here: never sit in a loop
        for _ in range(3):
            if (found := look()) is not None:
                return found
        raise TimeoutError(what)
    monkeypatch.setattr(c, "wait_for", few_looks)
    yield
    sentry_sdk.init()


def test_passes_when_sentry_behaves():
    fake = FakeSentry()
    assert all(ok for _, ok in c.payloads(fake, "1", "p", None, [TRACE], "x"))
    assert all(ok for _, ok in c.regression(fake, "1", "p", None, TRACE, "x"))


def test_notices_trimmed_payloads_and_a_missing_regression():
    fake = FakeSentry(trims=True, reopens=False)
    assert [ok for _, ok in c.payloads(fake, "1", "p", None, [TRACE], "x")] == [False]
    assert [ok for _, ok in c.regression(fake, "1", "p", None, TRACE, "x")] == [True, False]


def test_env_file_is_read_without_overriding(tmp_path, monkeypatch):
    (tmp_path / ".env").write_text("# note\nSENTRY_ORG=acme\nexport SENTRY_DSN_SWEEP='https://k@x/1'\n")
    monkeypatch.setenv("SENTRY_ORG", "mine")
    monkeypatch.delenv("SENTRY_DSN_SWEEP", raising=False)
    c.load_env(tmp_path / ".env")
    assert c.os.environ["SENTRY_ORG"] == "mine" and c.os.environ["SENTRY_DSN_SWEEP"] == "https://k@x/1"
    monkeypatch.delenv("SENTRY_DSN_SWEEP")
