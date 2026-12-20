"""Talk to Errand Agent in a terminal and watch every step. Its phone is pretend, the model is not.

    python -m agent.live 1.0.0=http://127.0.0.1:8000 1.1.0=http://127.0.0.1:8001 1.4.0=http://127.0.0.1:8001,http://127.0.0.1:8002

Each argument is a release and where its model is served. A release with two addresses is a careful agent and an eager one, which
ask you when they disagree. Type /1.1.0 to switch release, /quit to leave. Every request starts afresh, as in the tests, and is
one trace in Sentry if SENTRY_DSN is set.
"""
from __future__ import annotations

import sys
import uuid
from threading import Lock

import sentry_sdk

from agent import ask, loop, telemetry
from agent.backend import Backend
from agent.qwen import parse
from evals import errands

BOLD, DIM, RED, AMBER, GREEN, OFF = (f"\x1b[{n}m" for n in (1, 2, 31, 33, 32, 0))
_print = Lock()


def say(text: str = "") -> None:
    with _print:      # two agents answer at the same time
        print(text, flush=True)


def shown(call: dict) -> str:
    return f"{call['name']}({', '.join(f'{k}: {v}' for k, v in call['arguments'].items())})"


class Watched:
    """A model server that says out loud what the model wanted, and how long it took."""

    def __init__(self, name: str, backend):
        self.name, self.backend, self.model = name, backend, backend.model

    def complete(self, prompt: str, **how):
        out = self.backend.complete(prompt, **how)
        calls = parse(out.text).calls
        wants = f"wants {', '.join(map(shown, calls))}" if calls else "just replies"
        say(f"  {DIM}{self.name:<8}{OFF} {wants} {DIM}{out.seconds:.1f}s{OFF}")
        return out


class Phone(errands.World):
    def execute(self, name: str, args: dict) -> dict:
        result = super().execute(name, args)
        say(f"  {AMBER}{'tool':<8} {name} ran{OFF}")
        return result


def answer(question: str, _call: dict) -> bool:
    say(f"  {DIM}They disagree, so it asks you.{OFF}")
    return input(f"{BOLD}agent>{OFF} {AMBER}{question}{OFF} y/n ").strip().lower() in ("y", "yes")


def turn(user: str, backends: list) -> loop.Run:
    """One request, from scratch."""
    how = dict(task_id=f"live_{uuid.uuid4().hex[:8]}", user=user, tools=errands.TOOLS, grade=None, system=errands.SYSTEM,
               execute=Phone().execute, common={"task.split": "live"})
    if len(backends) == 2:
        careful, eager = (Watched(n, b) for n, b in zip(("careful", "eager"), backends))
        run = ask.run_agent(cautious=careful, eager=eager, answer=answer, **how)
    else:
        run = loop.run_agent(backend=Watched("model", backends[0]), **how)
    say(f"{BOLD}agent>{OFF} {run.reply}")
    say(f"  {DIM}{len(run.calls) or 'no'} tool{'s' * (len(run.calls) != 1)} used, trace {run.trace_id}{OFF}\n")
    return run


def main(argv: list[str]) -> None:
    agents = {name: [Backend(url, "qwen3-1.7b") for url in urls.split(",")] for name, _, urls in (a.partition("=") for a in argv)}
    if not agents:
        raise SystemExit(__doc__)
    use(release := next(iter(agents)), agents)
    while True:
        try:
            line = input(f"{BOLD}you>{OFF} ").strip()
        except EOFError:
            break
        if line == "/quit":
            break
        if line.startswith("/"):
            if line[1:] in agents:
                use(release := line[1:], agents)
            else:
                say(f"  Releases here: {', '.join(agents)}\n")
        elif line:
            turn(line, agents[release])
    sentry_sdk.flush(timeout=20)


def use(release: str, agents: dict) -> None:
    sentry_sdk.flush(timeout=20)
    telemetry.init(f"live@{release}", "live")
    say(f"{GREEN}Errand Agent {release}{OFF}{' (asks first)' if len(agents[release]) == 2 else ''}\n")


if __name__ == "__main__":
    main(sys.argv[1:])
