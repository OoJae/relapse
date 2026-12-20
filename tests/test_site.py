"""The demo's timeline of Sentry issues: minutes from the start, one period per opening, and the rates from the saved runs."""
import importlib.util
import json
from pathlib import Path

from sentry_ops.ship import LINES

spec = importlib.util.spec_from_file_location("site_build", Path(__file__).resolve().parents[1] / "site/build.py")
build = importlib.util.module_from_spec(spec)
spec.loader.exec_module(build)


def event(clock, what):
    return {"at": f"2026-12-20T{clock}.5Z", "what": what, "release": "any"}


def make(folder, events):
    releases = [r for r, _ in LINES["agent"][2]]
    (folder / "times.txt").write_text("".join(f"2026-12-20T10:{10 * i:02}:00Z {r} starts\n" for i, r in enumerate(releases)))
    for package in ("agent", "knob"):
        for release, arm in LINES[package][2]:
            rows = [{"bug": "A", "failure": "uninvited_call"}, {"bug": "A", "failure": None}, {"bug": "B", "failure": None}]
            (folder / f"{release}__{arm}__seed4.jsonl").write_text("\n".join(map(json.dumps, rows)) + "\n")
    names = [f"{who}: {bug}" for who in ("Agent", "Knob") for bug in ("acts uninvited", "ignores people")]
    (folder / "monitors.json").write_text(json.dumps({n: [{"events": events}] if n == names[0] else [] for n in names}))


def test_nothing_to_show_before_the_run_is_home(tmp_path):
    assert build.sentry(tmp_path) is None


def test_each_opening_is_its_own_period(tmp_path):
    make(tmp_path, [event("10:06:00", "first_seen"), event("10:16:30", "set_resolved"), event("10:17:00", "assigned"), event("10:26:00", "set_regression")])
    agent, knob = build.sentry(tmp_path)
    first, second = agent["bugs"]
    assert first["open"] == [{"word": "New", "from": 6.01, "opened": "10:06", "to": 16.51, "closed": "10:16"},
                             {"word": "Regressed", "from": 26.01, "opened": "10:26"}]
    assert first["rates"] == [50.0] * 5 and second["rates"] == [0.0] * 5 and second["open"] == []
    assert [at for _, at in agent["releases"]] == [0, 10, 20, 30, 40] and agent["end"] == 50
    assert len(knob["releases"]) == len(LINES["knob"][2])


def test_a_late_close_still_fits_on_the_timeline(tmp_path):
    make(tmp_path, [event("10:46:00", "first_seen"), event("10:52:00", "set_resolved")])
    assert build.sentry(tmp_path)[0]["end"] == 61.01
