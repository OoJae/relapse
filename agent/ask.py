"""Release 1.4.0: keep both broken agents, and ask the user when they disagree.

A cautious agent and an eager one read the same request. Both want a tool: use it. Neither does: reply. Only one does: ask the
user, "Should I use this tool with these values?", and do what they say. Nothing is tuned and nothing is trained.

In Sentry one run shows both opinions (two gen_ai.chat spans), the question (an execute_tool span named ask_user) and then the
real tool, if the user said yes.
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from contextvars import copy_context
from threading import Lock

from agent import telemetry as t
from agent.loop import Run, chat, start, use_tool

ASK = "ask_user"


class Shared:
    """Two calls that start together on one GPU cost the longer of the two, not the sum: half price while both run, full price after."""

    def __init__(self, usd_per_second: float):
        self.rate, self.lock, self.other = usd_per_second, Lock(), 0.0

    def __call__(self, seconds: float) -> float:
        with self.lock:
            both, self.other = min(self.other, seconds), max(self.other, seconds)
        return self.rate * (seconds - both / 2 if both else seconds / 2)


def question(call: dict) -> str:
    """Plain words for the user, built from the call itself: no extra model call."""
    values = ", ".join(f"{k.replace('_', ' ').strip()}: {v}" for k, v in call["arguments"].items()) or "no details"
    return f"Should I use {call['name'].replace('_', ' ').replace('.', ' ')}? ({values})"


def decide(cautious_acts: bool, eager_acts: bool) -> str:
    return "act" if cautious_acts and eager_acts else "ask" if cautious_acts or eager_acts else "reply"


def run_agent(*, task_id: str, user: str, tools: list[dict], cautious, eager, answer, grade, execute=None,
              common: dict | None = None, system: str, usd_per_second: float | None = None, max_steps: int = 5,
              conversation_id: str | None = None, history: list[dict] = ()) -> Run:
    """`answer(question, call)` is the user: True for yes. The other arguments are those of agent.loop.run_agent."""
    with start(task_id, user, system, common, conversation_id, history) as (run, root, messages, common):
        # Both agents read the same messages at the same time, so the wait is the slower one, not the sum.
        price = Shared(usd_per_second) if usd_per_second else None
        ask_both = [(who, backend, copy_context()) for who, backend in (("cautious", cautious), ("eager", eager))]
        with ThreadPoolExecutor(2) as pool:
            (out_c, said_c), (out_e, said_e) = [job.result() for job in [
                pool.submit(ctx.run, chat, messages, tools, b, {**common, "ask.opinion": who}, system, 0, price)
                for who, b, ctx in ask_both]]
        for out in (out_c, out_e):
            run.input_tokens += out.input_tokens
            run.output_tokens += out.output_tokens
            run.capped |= out.finish_reason == "length"
        run.seconds += max(out_c.seconds, out_e.seconds)
        run.gpu_seconds = out_c.seconds + out_e.seconds
        run.steps = 1
        run.opinions = {"cautious": said_c, "eager": said_e}

        what = decide(said_c.attempted_call, said_e.attempted_call)
        run.decision = what
        root.set_attribute("ask.decision", what)
        # When both act, the cautious agent's version is used. When they disagree, the question is about the one that acts.
        actor, backend = (said_c, cautious) if said_c.attempted_call else (said_e, eager)
        quiet = said_e if actor is said_c else said_c
        yes = what == "act"
        if what == "ask":
            call = actor.calls[0] if actor.calls else {"name": "a tool", "arguments": {}}   # broken JSON: nothing to show
            run.question = question(call)
            with t.tool_span(ASK, common) as span:
                span.set_attribute("gen_ai.tool.call.arguments", t.dumps({"question": run.question}))
                span.set_attribute("ask.reason", "only the cautious agent wants a tool" if actor is said_c else "only the eager agent wants a tool")
                yes = bool(answer(run.question, call))
                span.set_attribute("ask.answer", "yes" if yes else "no")
                span.set_attribute("gen_ai.tool.call.result", "yes" if yes else "no")
            run.answer = yes
        run.first = actor if yes else quiet if what == "ask" else said_c
        if yes:
            use_tool(run, messages, run.first, 0, tools, backend, common, system, execute, usd_per_second, max_steps)
        else:
            run.reply = run.first.text
            messages.append({"role": "assistant", "content": run.reply})
        run.failure = grade(run)
    return run
