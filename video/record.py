"""Record a real terminal session: run a program, type to it like a person, and keep every byte it prints with its time.

    python video/record.py OUT.cast SCRIPT.txt -- python -m agent.live ...

SCRIPT has one line per thing to type: `what to wait for | what to type`. Only the typing is scripted. The answers, and how long
they take, are the program's own. The output is the asciinema v2 format.
"""
from __future__ import annotations

import json
import os
import pty
import random
import select
import sys
import time
from pathlib import Path

LOOK = 1.1      # a person reads before typing
KEY = 0.055     # seconds between keys


def record(out: Path, steps: list[tuple[str, str]], command: list[str], patience: float = 120, look: float = LOOK, key: float = KEY) -> int:
    """The program's exit code. Raises if the words to wait for never come."""
    pid, fd = pty.fork()
    if pid == 0:
        os.environ["TERM"] = "xterm-256color"
        os.execvp(command[0], command)
    start, events, fresh, rng = time.monotonic(), [], "", random.Random(1)

    def read(seconds: float) -> bool:
        """Keep what arrives in the next `seconds`. False when the program has ended."""
        nonlocal fresh
        end = time.monotonic() + seconds
        while (left := end - time.monotonic()) > 0:
            if select.select([fd], [], [], left)[0]:
                try:
                    data = os.read(fd, 65536)
                except OSError:     # how Linux reports a closed terminal
                    data = b""
                if not data:
                    return False
                text = data.decode("utf-8", "replace")
                events.append([round(time.monotonic() - start, 3), "o", text])
                fresh += text
        return True

    for wait, text in steps:
        limit = time.monotonic() + patience
        while wait not in fresh:
            if time.monotonic() > limit or not read(0.05):
                os.close(fd)
                raise RuntimeError(f"never saw {wait!r}; last words: {fresh[-300:]!r}")
        read(look)
        fresh = ""
        for char in text:
            os.write(fd, char.encode())
            read(key * rng.uniform(0.6, 1.6))
        read(0.25)
        os.write(fd, b"\r")
    while read(1.0):
        pass
    code = os.waitstatus_to_exitcode(os.waitpid(pid, 0)[1])
    out.parent.mkdir(parents=True, exist_ok=True)
    head = {"version": 2, "width": 100, "height": 30, "title": out.stem}
    out.write_text("\n".join(json.dumps(x, ensure_ascii=False) for x in [head, *events]) + "\n")
    return code


if __name__ == "__main__":
    cut = sys.argv.index("--")
    target, script = sys.argv[1:cut]
    lines = [tuple(x.strip() for x in line.split("|", 1)) for line in Path(script).read_text().splitlines() if line.strip()]
    raise SystemExit(record(Path(target), lines, sys.argv[cut + 1:]))
