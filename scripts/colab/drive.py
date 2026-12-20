"""On the Mac: run scripts/colab/JOB.sh on a Colab GPU, over a connection that may drop.

Copies results back while the job runs, so a lost machine costs seconds of work, and sends them
to the replacement machine, where the job resumes. Always stops the paid session at the end.
Usage: python scripts/colab/drive.py baseline [--gpu L4,A100] [--machines 2] [--minutes 40]
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import signal
import subprocess
import sys
import tarfile
import tempfile
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
COLAB = Path.home() / ".local/bin/colab"
SESSION = "relapse"
CLI_STATE = Path.home() / ".config/colab-cli/sessions.json"
TOKEN_LIFE = 40 * 60    # renew a machine's access token this often; Colab's run out after an hour
SEND = ["agent", "evals", "train", "sentry_ops", "scripts", "tests", "pyproject.toml", "uv.lock",
        "data/raw/bfcl", "data/raw/bfcl_fresh", "data/pool.jsonl", "data/harvest", "data/rows", "adapters", "results/raw", "results/repeat", "results/dial", "results/controls", "results/shipped", "results/ask", "results/final"]
START = """
import os, subprocess
os.makedirs("/content/logs", exist_ok=True)
subprocess.run("rm -rf relapse && mkdir relapse && tar -xzf relapse.tar.gz -C relapse", shell=True, check=True, cwd="/content")
subprocess.Popen(["bash", "/content/relapse/scripts/colab/job.sh", "{job}"], stdout=open("/content/logs/job.log", "w"),
                 stderr=subprocess.STDOUT, start_new_session=True)
print("JOB_STARTED")
"""
STATUS = """
import glob, json, os, subprocess
os.chdir("/content")
saved = json.loads('''{saved}''')
new = [f for d in ("results", "data/harvest") for f in glob.glob(f"relapse/{d}/**", recursive=True)
       if os.path.isfile(f) and (f.endswith(".model") or saved.get(f[8:]) != os.path.getsize(f))]
subprocess.run(["tar", "-czf", "out.tmp", "logs", *new])
os.replace("out.tmp", "out.tar.gz")
read = lambda p: open(p).read() if os.path.exists(p) else ""
os.makedirs("/content/keep", exist_ok=True)
import hashlib
keep = {f: hashlib.sha256(open("/content/keep/" + f, "rb").read()).hexdigest() for f in sorted(os.listdir("/content/keep"))}
print("@@" + json.dumps({"keep": keep, "exit": read("/content/logs/job.exit").strip(), "log": read("/content/logs/job.log")[-1500:]}))
"""


def say(*words) -> None:
    print(time.strftime("%H:%M:%S"), *words, flush=True)


def colab(*args: str, stdin: str | None = None, timeout: float = 60) -> str:
    """Output of one CLI call; empty when it hangs, which on a bad connection it does."""
    try:
        p = subprocess.run([COLAB, "--auth=adc", *args], input=stdin, capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        return ""
    return p.stdout + p.stderr


def endpoint() -> str | None:
    """Colab's own id for our machine, from the CLI's records."""
    try:
        return json.loads(CLI_STATE.read_text())[SESSION]["endpoint"]
    except (OSError, ValueError, KeyError):
        return None


def reattach(machine: str | None, tries: int = 5) -> bool:
    """Renew the access token of a running machine. False only if Colab says it is gone, or never answers."""
    if not machine:
        return False
    python = COLAB.read_text().splitlines()[0].removeprefix("#!")
    for n in range(tries):
        try:
            p = subprocess.run([python, "-I", ROOT / "scripts/colab/reattach.py", SESSION, machine],
                               capture_output=True, text=True, timeout=90)
            if "REATTACHED" in p.stdout:
                return True
            if "GONE" in p.stdout:
                return False
        except subprocess.TimeoutExpired:
            pass
        if n + 1 < tries:
            time.sleep(15)
    return False


def connection_ok(tries: int = 6, need: int = 5, limit: float = 5.0) -> bool:
    good = 0
    for _ in range(tries):
        start = time.perf_counter()
        try:
            urllib.request.urlopen("https://colab.research.google.com/", timeout=limit).read()
            good += time.perf_counter() - start <= limit
        except OSError:
            pass
    say(f"connection: {good}/{tries} requests finished within {limit:.0f}s")
    return good >= need


def wait_for_connection(minutes: float) -> bool:
    end = time.time() + minutes * 60
    while not connection_ok():
        if time.time() >= end:
            return False
        time.sleep(45)
    return True


def keep_rows(new: Path, old: Path) -> int:
    """Take a copied results file if it has at least as many rows as ours. A cut-off last row is dropped."""
    def rows(path: Path) -> list[str]:
        out = []
        for line in path.read_text().splitlines() if path.exists() else []:
            try:
                json.loads(line)
            except ValueError:
                continue
            out.append(line)
        return out
    fresh, have = rows(new), rows(old)
    if len(fresh) < len(have) or not fresh:
        return len(have)
    old.parent.mkdir(parents=True, exist_ok=True)
    tmp = old.with_suffix(".tmp")
    tmp.write_text("\n".join(fresh) + "\n")
    os.replace(tmp, old)
    return len(fresh)


def saved_sizes() -> dict[str, int]:
    return {str(f.relative_to(ROOT)): f.stat().st_size for d in ("results", "data/harvest")
            for f in (ROOT / d).rglob("*") if f.is_file()}


def pull() -> dict[str, int] | None:
    """Files that changed on the machine, brought home. None if the copy did not arrive."""
    with tempfile.TemporaryDirectory() as d:
        archive = Path(d) / "out.tar.gz"
        colab("download", "-s", SESSION, "/content/out.tar.gz", str(archive), timeout=240)
        try:
            with tarfile.open(archive) as t:
                t.extractall(d, filter="data")
        except (OSError, EOFError, tarfile.TarError):
            return None
        counts = {}
        for f in sorted((Path(d) / "relapse").rglob("*.jsonl")):
            rel = f.relative_to(Path(d) / "relapse")
            tag, mine = Path(f"{f}.model"), Path(f"{ROOT / rel}.model")
            if tag.exists() and not (mine.exists() and mine.read_text() == tag.read_text()):
                (ROOT / rel).unlink(missing_ok=True)      # ours came from a model that was lost
                mine.parent.mkdir(parents=True, exist_ok=True)
                mine.write_text(tag.read_text())
            counts[rel.name] = keep_rows(f, ROOT / rel)
        for f in (Path(d) / "relapse/results").rglob("*.txt"):
            mine = ROOT / f.relative_to(Path(d) / "relapse")
            mine.parent.mkdir(parents=True, exist_ok=True)
            mine.write_text(f.read_text())
        (ROOT / "logs/colab").mkdir(parents=True, exist_ok=True)
        for f in (Path(d) / "logs").glob("*.log"):
            (ROOT / "logs/colab" / f.name).write_text(f.read_text())
        return counts


# Worth another try. The CLI reports any failed token refresh, even a network blip, as missing credentials.
PASSING = ("No valid default credentials", "Service Unavailable", "Internal Server Error", "Bad Gateway",
           "Gateway Time", "Timeout", "timed out", "ConnectionError", "Connection aborted")


def new_machine(gpus: list[str], wait: float = 0, rounds: int = 60) -> str | None:
    """The first GPU type on offer, in order of preference."""
    for _ in range(rounds):
        for gpu in gpus:
            if not wait_for_connection(wait):   # every time: a line can go bad between attempts
                say("connection too poor to start a paid machine")
                return None
            out = colab("new", "-s", SESSION, "--gpu", gpu, timeout=300)
            if "READY" in out:
                say("got a machine:", gpu)
                return gpu
            say(f"no {gpu}:", " ".join(out.split())[-60:] or "the request hung")
            stop()   # a request that hung may still have created one
            if out and not any(p in out for p in PASSING):
                return None
        time.sleep(30)
    return None


def fetch(keep: dict[str, str]) -> bool:
    """Bring each finished bundle (an adapter and its training rows) home once, checked by hash."""
    complete = True
    for name, sha in keep.items():
        seen = ROOT / "adapters/.fetched" / f"{name}.{sha[:16]}"
        if seen.exists():
            continue
        with tempfile.TemporaryDirectory() as d:
            archive = Path(d) / "bundle.tar.gz"
            colab("download", "-s", SESSION, f"/content/keep/{name}", str(archive), timeout=420)
            if not archive.exists() or hashlib.sha256(archive.read_bytes()).hexdigest() != sha:
                say("could not bring home", name, "yet")
                complete = False
                continue
            with tarfile.open(archive) as t:
                t.extractall(ROOT, filter="data")
        seen.parent.mkdir(parents=True, exist_ok=True)
        seen.touch()
        say("brought home", name)
    return complete


PIECE = 12 * 1024 * 1024    # one long upload is cut off after about five minutes, so big files go in pieces
JOIN = """
import glob, hashlib, shutil
pieces = sorted(glob.glob("/content/{name}.piece*"))
with open("/content/{name}", "wb") as out:
    for p in pieces:
        shutil.copyfileobj(open(p, "rb"), out)
print("JOINED", hashlib.file_digest(open("/content/{name}", "rb"), "sha256").hexdigest())
"""


def upload(file: Path, name: str) -> bool:
    """Put FILE at /content/NAME, three pieces at a time, each retried alone. True only if the whole arrived intact."""
    size, began = file.stat().st_size, time.time()

    def piece(n: int) -> bool:
        with tempfile.NamedTemporaryFile() as part:
            with file.open("rb") as f:
                f.seek(n * PIECE)
                part.write(f.read(PIECE))
            part.flush()
            return any("Uploaded" in colab("upload", "-s", SESSION, part.name, f"/content/{name}.piece{n:04}", timeout=240)
                       for _ in range(5))
    with ThreadPoolExecutor(3) as pool:
        if not all(pool.map(piece, range(max(1, -(-size // PIECE))))):
            return False
    with file.open("rb") as f:
        sha = hashlib.file_digest(f, "sha256").hexdigest()
    say(f"sent {size / 1e6:.0f} MB in {time.time() - began:.0f}s")
    return f"JOINED {sha}" in colab("exec", "-s", SESSION, stdin=JOIN.replace("{name}", name), timeout=120)


def send(job: str, leave: list[str] = (), also: list[str] = ()) -> bool:
    with tempfile.TemporaryDirectory() as d:
        bundle = Path(d) / "relapse.tar.gz"
        paths = [p for p in SEND if (ROOT / p).exists()] + list(also)
        subprocess.run(["tar", "--exclude=__pycache__", "--exclude=.DS_Store", "--exclude=.fetched",
                        *(f"--exclude={x}" for x in leave), "-czf", bundle, *paths],
                       cwd=ROOT, check=True, env={**os.environ, "COPYFILE_DISABLE": "1"})
        for _ in range(2):
            if upload(bundle, "relapse.tar.gz") and "JOB_STARTED" in colab("exec", "-s", SESSION, stdin=START.replace("{job}", job), timeout=90):
                say("job started")
                return True
    say("could not send the job")
    return False


def watch(deadline: float, machine: str | None = None) -> str:
    """'done', 'failed', 'lost' or 'late'."""
    seen, renewed = "", time.time()
    while time.time() < deadline:
        if time.time() - renewed > TOKEN_LIFE and reattach(machine):
            renewed = time.time()
        out = colab("exec", "-s", SESSION, stdin=STATUS.replace("{saved}", json.dumps(saved_sizes())), timeout=90)
        if "appears to be lost" in out or "not found" in out and "@@" not in out:
            if not reattach(machine):
                return "lost"
            say("the machine is still there; carried on with a new access token")
            renewed = time.time()
            continue
        if "@@" in out:
            status = json.loads(out.split("@@", 1)[1].splitlines()[0])
            counts, home = pull(), fetch(status.get("keep", {}))
            last = (status["log"].strip().splitlines() or ["setting up"])[-1]
            if (line := f"{last[:140]} | saved here: {counts}") != seen:
                say(line)
                seen = line
            if status["exit"]:
                for _ in range(4):   # the job is over: do not leave without the final copy
                    if counts is not None and home:
                        break
                    counts, home = pull(), fetch(status.get("keep", {}))
                return "done" if status["exit"] == "0" and counts is not None and home else "failed"
        time.sleep(20)
    return "late"


def stop(machine: str | None = None) -> None:
    for _ in range(5):
        if machine and endpoint() != machine:    # the CLI forgot it, but it may still be running and billing
            reattach(machine, tries=1)
        colab("stop", "-s", SESSION, timeout=60)
        if "No active sessions" in colab("sessions", timeout=60):
            say("Colab session stopped; none active")
            return
        time.sleep(5)
    say("WARNING: could not confirm that the Colab session stopped. Check `colab --auth=adc sessions`")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("job")
    ap.add_argument("--gpu", default="L4", help="types to accept, best first, e.g. L4,A100")
    ap.add_argument("--machines", type=int, default=2)
    ap.add_argument("--minutes", type=float, default=40, help="limit on paid GPU time, all machines together")
    ap.add_argument("--leave", nargs="*", default=[], help="files JOB does not need, e.g. 'adapters/placebo__seed[0-2]'")
    ap.add_argument("--also", nargs="*", default=[], help="extra files JOB needs")
    ap.add_argument("--attach", metavar="ENDPOINT", help="go back to watching this machine, where JOB is already running")
    ap.add_argument("--send", action="store_true", help="with --attach: that machine is idle, so send JOB to it first")
    ap.add_argument("--wait", type=float, default=0, help="minutes to wait for a usable connection")
    a = ap.parse_args()
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(143))
    paid, result, gpus = 0.0, "not started", a.gpu.split(",")
    for n in range(a.machines):
        attached = n == 0 and a.attach
        if not attached:
            gpu = new_machine(gpus, a.wait)
            if not gpu:
                break
            gpus, machine = [gpu], endpoint()   # a replacement must match, so one result file never mixes GPU types
        elif reattach(attached):
            machine = attached
        else:
            say("that machine is gone")
            break
        began = time.time()
        try:
            ready = attached and not a.send or send(a.job, a.leave, a.also)
            result = watch(began + a.minutes * 60 - paid, machine) if ready else "not sent"
        finally:
            stop(machine)
        paid += time.time() - began
        say(f"machine {n + 1}: {result}, {paid / 60:.0f} paid minutes so far")
        if result != "lost":
            break
    say("RESULT:", result)
    return 0 if result == "done" else 1


if __name__ == "__main__":
    raise SystemExit(main())
