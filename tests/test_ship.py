"""The release line against a stand-in for Sentry that follows Sentry's own release rule."""
import json

from sentry_ops import judge_release, ship


class FakeSentry:
    org = "org"

    def __init__(self):
        self.issues = {}

    def _call(self, method, path, **kw):
        class R:
            def json(_):
                return [{"slug": "p", "id": "7"}] if path.endswith("/projects/") else {"data": [{"count_unique(trace)": 1980}]}
        return R()

    def create_release(self, *a):
        pass

    def issue(self, project, name):
        return self.issues.get(name)

    def resolve(self, issue_id, release):
        self.issues[issue_id].update(status="resolved", substatus=None, fixed=release)

    def error(self, bug, release):
        name = judge_release.NAMES[bug]
        i = self.issues.setdefault(name, {"id": name, "count": "0", "status": "unresolved", "substatus": "new", "permalink": "x"})
        i["count"] = str(int(i["count"]) + 1)
        if i["status"] == "resolved" and release >= i["fixed"]:
            i.update(status="unresolved", substatus="regressed")


def test_the_line_resolves_and_reopens(tmp_path, monkeypatch, capsys):
    (tmp_path / "results/shipped").mkdir(parents=True)
    sentry, now = FakeSentry(), {}
    for (release, arm), (a, b) in zip(ship.LINES["dial"][2], [(195, 44), (95, 255), (231, 23)]):
        rows = [{"id": f"{bug}{n:04}", "bug": bug, "split": "s", "failure": "x" if n < k else None, "malformed": 0, "capped": False,
                 "output_tokens": 1, "trace_id": "a" * 32, "span_id": "b" * 16} for bug, size, k in (("A", 1122, a), ("B", 858, b)) for n in range(size)]
        (tmp_path / f"results/shipped/{release}__{arm}__seed4.jsonl").write_text("\n".join(map(json.dumps, rows)))
    monkeypatch.setattr(ship, "ROOT", tmp_path)
    monkeypatch.setattr(ship, "load_env", lambda: None)
    monkeypatch.setattr(ship, "Sentry", lambda: sentry)
    monkeypatch.setattr(ship.telemetry, "init", lambda release, *a, **k: now.update(release=release))
    monkeypatch.setattr(judge_release, "raise_bug", lambda bug, *a: sentry.error(bug, now["release"]))
    monkeypatch.setenv("SENTRY_DSN_SWEEP", "https://k@o0.ingest.sentry.io/7")
    monkeypatch.setattr("sys.argv", ["ship", "dial"])
    assert ship.main() == 0
    out = (tmp_path / "results/shipped/sentry_dial.txt").read_text().splitlines()
    states = [line.split()[:2] for line in out if line.startswith("         ")]
    assert states == [["uninvited_call", "unresolved/new"], ["ignored_request", "no"],
                      ["uninvited_call", "resolved/None"], ["ignored_request", "unresolved/new"],
                      ["uninvited_call", "unresolved/regressed"], ["ignored_request", "resolved/None"]]
