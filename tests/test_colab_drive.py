import importlib.util
from pathlib import Path

spec = importlib.util.spec_from_file_location("drive", Path(__file__).parents[1] / "scripts/colab/drive.py")
drive = importlib.util.module_from_spec(spec)
spec.loader.exec_module(drive)


def test_copy_drops_cut_off_row_and_never_loses_rows(tmp_path):
    new, old = tmp_path / "new.jsonl", tmp_path / "raw/old.jsonl"
    new.write_text('{"id": 1}\n{"id": 2}\n{"id": 3, "te')
    assert drive.keep_rows(new, old) == 2
    assert old.read_text() == '{"id": 1}\n{"id": 2}\n'
    new.write_text('{"id": 1}\n')
    assert drive.keep_rows(new, old) == 2
    assert old.read_text().count("\n") == 2


def test_empty_copy_creates_nothing(tmp_path):
    (tmp_path / "new.jsonl").write_text("")
    assert drive.keep_rows(tmp_path / "new.jsonl", tmp_path / "old.jsonl") == 0
    assert not (tmp_path / "old.jsonl").exists()


def test_watch_reports_loss_failure_and_success(monkeypatch):
    far = drive.time.time() + 60
    monkeypatch.setattr(drive.time, "sleep", lambda s: None)
    monkeypatch.setattr(drive, "pull", lambda: {"results/raw/x.jsonl": 5})
    for reply, want in [("Session 'relapse' appears to be lost (404/401)", "lost"),
                        ('noise\n@@{"exit": "0", "log": "BASELINE_DONE"}\n', "done"),
                        ('@@{"exit": "1", "log": "vllm died: file not found"}\n', "failed")]:
        monkeypatch.setattr(drive, "colab", lambda *a, reply=reply, **k: reply)
        assert drive.watch(far) == want
    monkeypatch.setattr(drive, "colab", lambda *a, **k: "")
    assert drive.watch(drive.time.time() - 1) == "late"


def test_lost_machine_is_replaced_stopped_and_shares_one_time_limit(monkeypatch):
    limits, stops, results = [], [], iter(["lost", "done"])
    clock = iter(range(0, 100000, 600))          # every look at the clock is ten minutes later
    monkeypatch.setattr(drive.time, "time", lambda: next(clock))
    asked = []
    monkeypatch.setattr(drive, "new_machine", lambda gpus, wait: asked.append(gpus) or "A100")
    monkeypatch.setattr(drive, "send", lambda job: True)
    monkeypatch.setattr(drive, "stop", lambda: stops.append(1))
    monkeypatch.setattr(drive, "watch", lambda deadline: limits.append(deadline) or next(results))
    monkeypatch.setattr(drive.sys, "argv", ["drive.py", "baseline", "--gpu", "L4,A100"])
    assert drive.main() == 0
    assert asked == [["L4", "A100"], ["A100"]]
    assert len(stops) == 2
    assert limits == [2400, 1200 + 2400 - 600]


def test_no_paid_machine_on_a_bad_connection(monkeypatch):
    monkeypatch.setattr(drive, "connection_ok", lambda: False)
    monkeypatch.setattr(drive, "colab", lambda *a, **k: (_ for _ in ()).throw(AssertionError("started")))
    monkeypatch.setattr(drive.sys, "argv", ["drive.py", "baseline"])
    assert drive.main() == 1


def test_passing_faults_are_retried_but_a_refusal_is_not(monkeypatch):
    monkeypatch.setattr(drive.time, "sleep", lambda s: None)
    monkeypatch.setattr(drive, "connection_ok", lambda: True)
    stops = []
    monkeypatch.setattr(drive, "stop", lambda: stops.append(1))
    replies = ["No valid default credentials found.", "", "POST assign: Service Unavailable", "Session READY."]
    monkeypatch.setattr(drive, "colab", lambda *a, **k: replies.pop(0))
    assert drive.new_machine(["L4"]) == "L4" and not replies and len(stops) == 3
    replies = ["400: no quota for this GPU", "Session READY."]
    assert drive.new_machine(["L4"]) is None and len(replies) == 1
    replies = ["Service Unavailable", "Session READY."]
    assert drive.new_machine(["L4", "A100"]) == "A100"


def test_bundles_come_home_once_and_only_intact(tmp_path, monkeypatch):
    import hashlib
    import io
    import tarfile
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as t:
        info = tarfile.TarInfo("adapters/fix_a__seed0/w.bin")
        info.size = 3
        t.addfile(info, io.BytesIO(b"abc"))
    good, served, calls = buf.getvalue(), [], []
    monkeypatch.setattr(drive, "ROOT", tmp_path)

    def fake(*args, **k):
        calls.append(args)
        Path(args[-1]).write_bytes(served.pop(0))
    monkeypatch.setattr(drive, "colab", fake)
    keep = {"fix_a__seed0.tar.gz": hashlib.sha256(good).hexdigest()}
    served = [good[:-5], good]
    assert not drive.fetch(keep) and not (tmp_path / "adapters/fix_a__seed0").exists()
    assert drive.fetch(keep) and (tmp_path / "adapters/fix_a__seed0/w.bin").read_bytes() == b"abc"
    assert drive.fetch(keep) and len(calls) == 2


def test_only_changed_files_travel_and_a_new_model_replaces_old_answers(tmp_path, monkeypatch):
    import contextlib
    import io
    import os
    import shutil
    monkeypatch.setenv("COPYFILE_DISABLE", "1")      # macOS tar adds hidden files, Linux does not
    vm, mac = tmp_path / "vm", tmp_path / "mac"
    far, near = vm / "relapse/results/raw", mac / "results/raw"
    for d in (far, near, vm / "logs", vm / "relapse/data/harvest"):
        d.mkdir(parents=True)
    (vm / "logs/job.log").write_text("hello\n")
    monkeypatch.setattr(drive, "ROOT", mac)
    here = os.getcwd()

    def fake(cmd, *args, stdin=None, timeout=0):
        if cmd == "exec":
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                exec(stdin.replace("/content", str(vm)), {})
            os.chdir(here)
            return out.getvalue()
        shutil.copy(str(args[2]).replace("/content", str(vm)), args[3])
        return ""
    monkeypatch.setattr(drive, "colab", fake)

    def trip():
        drive.colab("exec", stdin=drive.STATUS.replace("{saved}", drive.json.dumps(drive.saved_sizes())))
        return drive.pull()
    (far / "base.jsonl").write_text('{"id": 1}\n{"id": 2}\n')
    (far / "fix.jsonl").write_text('{"id": 1}\n{"id": 2}\n{"id": 3}\n')
    (far / "fix.jsonl.model").write_text("model-one\n")
    assert trip() == {"base.jsonl": 2, "fix.jsonl": 3}
    assert trip() == {}                                   # nothing changed, nothing travels
    (far / "fix.jsonl").write_text('{"id": 9}\n')         # retrained: fewer rows, another model
    (far / "fix.jsonl.model").write_text("model-two\n")
    assert trip() == {"fix.jsonl": 1}
    assert (near / "fix.jsonl").read_text() == '{"id": 9}\n'
    assert (near / "fix.jsonl.model").read_text() == "model-two\n"
    assert (mac / "logs/colab/job.log").exists()
    monkeypatch.setattr(drive, "colab", lambda *a, **k: "")
    assert drive.pull() is None
