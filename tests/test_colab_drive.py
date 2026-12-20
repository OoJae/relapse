import hashlib
import importlib.util
import io
import tarfile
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
    asked, sent = [], []
    monkeypatch.setattr(drive, "new_machine", lambda gpus, wait: asked.append(gpus) or "A100")
    monkeypatch.setattr(drive, "endpoint", lambda: None)      # unreadable records must not skip the job
    monkeypatch.setattr(drive, "send", lambda job, leave, also: sent.append(job) or True)
    monkeypatch.setattr(drive, "stop", lambda machine: stops.append(1))
    monkeypatch.setattr(drive, "watch", lambda deadline, machine: limits.append(deadline) or next(results))
    monkeypatch.setattr(drive.sys, "argv", ["drive.py", "baseline", "--gpu", "L4,A100"])
    assert drive.main() == 0
    assert asked == [["L4", "A100"], ["A100"]]
    assert len(stops) == 2 and sent == ["baseline", "baseline"]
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


def test_an_expired_token_is_not_a_lost_machine(monkeypatch):
    monkeypatch.setattr(drive.time, "sleep", lambda s: None)
    monkeypatch.setattr(drive, "pull", lambda: {})
    lost, done = "Session 'relapse' appears to be lost (404/401)", '@@{"exit": "0", "log": "DONE"}'
    asked = []
    for still_there, want in [(True, "done"), (False, "lost")]:
        replies = [lost, done]
        monkeypatch.setattr(drive, "colab", lambda *a, **k: replies.pop(0))
        monkeypatch.setattr(drive, "reattach", lambda m: asked.append(m) or still_there)
        assert drive.watch(drive.time.time() + 60, "gpu-1") == want
    assert asked == ["gpu-1", "gpu-1"]


def test_token_is_renewed_before_it_runs_out(monkeypatch):
    now, renewals = [0], []
    monkeypatch.setattr(drive.time, "time", lambda: now[0])
    monkeypatch.setattr(drive.time, "sleep", lambda s: now.__setitem__(0, now[0] + 300))
    monkeypatch.setattr(drive, "pull", lambda: {})
    monkeypatch.setattr(drive, "colab", lambda *a, **k: '@@{"exit": "", "log": "working"}')
    monkeypatch.setattr(drive, "reattach", lambda m: renewals.append(now[0]) or True)
    assert drive.watch(3 * 3600, "gpu-1") == "late"
    gaps = [b - a for a, b in zip([0, *renewals], [*renewals, 3 * 3600])]
    assert max(gaps) < 3600 - 300


def test_resuming_starts_nothing_and_still_stops_the_machine(monkeypatch):
    stops = []
    for name in ("new_machine", "send"):
        monkeypatch.setattr(drive, name, lambda *a: (_ for _ in ()).throw(AssertionError("started something")))
    monkeypatch.setattr(drive, "reattach", lambda m: True)
    monkeypatch.setattr(drive, "watch", lambda deadline, machine: "done" if machine == "gpu-1" else "?")
    monkeypatch.setattr(drive, "stop", lambda machine: stops.append(machine))
    monkeypatch.setattr(drive.sys, "argv", ["drive.py", "dose", "--attach", "gpu-1"])
    assert drive.main() == 0 and stops == ["gpu-1"]


def test_stopping_finds_a_machine_the_cli_forgot(monkeypatch):
    known, calls = [None], []
    monkeypatch.setattr(drive.time, "sleep", lambda s: None)
    monkeypatch.setattr(drive, "endpoint", lambda: known[0])
    monkeypatch.setattr(drive, "reattach", lambda m, tries: known.__setitem__(0, m) or calls.append("reattach"))

    def fake(cmd, *a, **k):
        calls.append(cmd)
        return "[colab] No active sessions found on server." if cmd == "sessions" and known[0] else "[?] gpu-1"
    monkeypatch.setattr(drive, "colab", fake)
    drive.stop("gpu-1")
    assert calls == ["reattach", "stop", "sessions"]


class Colab:
    """Keeps what is uploaded, and joins the pieces the way the machine does."""

    def __init__(self, fail=()):
        self.files, self.fail, self.tries = {}, list(fail), []

    def __call__(self, cmd, *args, stdin="", **k):
        if cmd == "upload":
            self.tries.append(args[3])
            if args[3] in self.fail:
                self.fail.remove(args[3])
                return ""
            self.files[args[3]] = Path(args[2]).read_bytes()
            return "Uploaded"
        if "JOINED" in stdin:
            self.bundle = b"".join(v for _, v in sorted(self.files.items()))
            return "JOINED " + hashlib.sha256(self.bundle).hexdigest()
        return "JOB_STARTED"


def test_files_a_job_does_not_need_stay_home(tmp_path, monkeypatch):
    for name in ("fix_a__seed0", "placebo__seed0", "placebo__seed3"):
        (tmp_path / "adapters" / name).mkdir(parents=True)
        (tmp_path / "adapters" / name / "w.bin").write_text("x")
    machine = Colab()
    monkeypatch.setattr(drive, "ROOT", tmp_path)
    monkeypatch.setattr(drive, "colab", machine)
    assert drive.send("full", ["adapters/placebo__seed[0-2]"])
    got = tarfile.open(fileobj=io.BytesIO(machine.bundle)).getnames()
    assert [n for n in got if n.endswith("w.bin")] == ["adapters/fix_a__seed0/w.bin", "adapters/placebo__seed3/w.bin"]


def test_a_big_file_goes_in_pieces_and_only_a_failed_piece_is_resent(tmp_path, monkeypatch):
    big = tmp_path / "big"
    big.write_bytes(bytes(range(256)) * 10)
    machine = Colab(fail=["/content/x.piece0001"])
    monkeypatch.setattr(drive, "PIECE", 1000)
    monkeypatch.setattr(drive, "colab", machine)
    assert drive.upload(big, "x") and machine.bundle == big.read_bytes()
    assert sorted(machine.tries) == ["/content/x.piece0000", "/content/x.piece0001", "/content/x.piece0001", "/content/x.piece0002"]


def test_a_damaged_upload_is_not_accepted(tmp_path, monkeypatch):
    (tmp_path / "f").write_text("data")
    monkeypatch.setattr(drive, "colab", lambda cmd, *a, **k: "Uploaded" if cmd == "upload" else "JOINED 0000")
    assert not drive.upload(tmp_path / "f", "f")


def test_an_idle_machine_can_be_given_the_job(monkeypatch):
    sent, stops = [], []
    monkeypatch.setattr(drive, "new_machine", lambda *a: (_ for _ in ()).throw(AssertionError("rented another machine")))
    monkeypatch.setattr(drive, "reattach", lambda m: True)
    monkeypatch.setattr(drive, "send", lambda job, leave, also: sent.append(job) or True)
    monkeypatch.setattr(drive, "watch", lambda deadline, machine: "done")
    monkeypatch.setattr(drive, "stop", lambda machine: stops.append(machine))
    monkeypatch.setattr(drive.sys, "argv", ["drive.py", "ship", "--attach", "gpu-1", "--send"])
    assert drive.main() == 0 and sent == ["ship"] and stops == ["gpu-1"]
