"""The agent: a plain tool loop, with one Sentry trace per run."""
from __future__ import annotations

import json
from contextlib import contextmanager
from dataclasses import dataclass, field

import sentry_sdk
from sentry_sdk.ai import set_conversation_id

from agent import telemetry as t
from agent.backend import Backend
from agent.qwen import Parsed, parse, render

SYSTEM = "You are a helpful assistant that can use tools."


@dataclass
class Run:
    task_id: str
    first: Parsed
    calls: list[dict] = field(default_factory=list)
    reply: str = ""
    failure: str | None = None
    input_tokens: int = 0
    output_tokens: int = 0
    seconds: float = 0.0
    steps: int = 0
    trace_id: str | None = None
    span_id: str | None = None
    capped: bool = False
    messages: list[dict] = field(default_factory=list)   # the whole conversation, for the next turn
    gpu_seconds: float = 0.0            # model time added up; more than `seconds` when two agents run side by side
    decision: str | None = None         # agent.ask only: act, ask or reply
    question: str | None = None
    answer: bool | None = None
    opinions: dict = field(default_factory=dict)
    graded: bool = True                 # False when a person is just talking to it: nobody marks the answer


@contextmanager
def start(task_id: str, user: str, system: str, common: dict | None, conversation_id: str | None, history: list[dict]):
    """One trace around one run. The caller fills in `run` and grades it; the outcome is written on the way out."""
    common = {"task.id": task_id, **(common or {})}
    messages = [{"role": "system", "content": system}, *history, {"role": "user", "content": user}]
    run = Run(task_id=task_id, first=Parsed(text=""))
    with sentry_sdk.isolation_scope():
        sentry_sdk.new_trace()
        if conversation_id:
            set_conversation_id(conversation_id)
        with t.agent_span(common) as root:
            run.trace_id, run.span_id = root.trace_id, root.span_id
            t.set_payload(root, "gen_ai.input.messages", t.to_parts(messages))
            yield run, root, messages, common
            run.messages = messages[1:]
            if run.graded:
                root.set_attribute("run.passed", run.failure is None)
            root.set_attribute("run.steps", run.steps)
            root.set_attribute("run.tool_calls", len(run.calls))
            t.set_payload(root, "gen_ai.output.messages",
                          [{"role": "assistant", "parts": [{"type": "text", "content": run.reply}]}])
            if run.failure:
                root.set_attribute("failure.type", run.failure)
                t.fail(root, run.failure, f"{run.failure} on {task_id}")


def use_tool(run: Run, messages, parsed: Parsed, step: int, tools, backend, common, system, execute, usd_per_second, max_steps) -> None:
    """Carry out the calls in `parsed`, then keep going until the model replies in words or runs out of steps."""
    while parsed.calls:
        calls = [{"id": f"call_{step}_{i}", "type": "function", "function": c} for i, c in enumerate(parsed.calls)]
        messages.append({"role": "assistant", "content": parsed.text, "tool_calls": calls})
        for call in calls:
            result = _tool(call, execute, common)
            run.calls.append(call["function"])
            messages.append({"role": "tool", "tool_call_id": call["id"], "name": call["function"]["name"], "content": result})
        step += 1
        if execute is None or step >= max_steps:
            return
        out, parsed = chat(messages, tools, backend, common, system, step, usd_per_second)
        count(run, out)
    run.reply = parsed.text
    messages.append({"role": "assistant", "content": parsed.text})


def mark(run: Run, grade) -> None:
    run.graded = grade is not None
    run.failure = grade(run) if grade else None


def count(run: Run, out) -> None:
    run.steps += 1
    run.input_tokens += out.input_tokens
    run.output_tokens += out.output_tokens
    run.seconds += out.seconds
    run.gpu_seconds += out.seconds
    run.capped |= out.finish_reason == "length"


def run_agent(*, task_id: str, user: str, tools: list[dict], backend: Backend,
              grade, execute=None, common: dict | None = None, system: str = SYSTEM,
              usd_per_second: float | None = None, max_steps: int = 5,
              conversation_id: str | None = None, history: list[dict] = ()) -> Run:
    """Run one task in its own trace.

    `execute(name, args)` runs a tool. Benchmark prompts have no real tools behind
    them, so with execute=None we record the attempted call and stop after one step.
    `grade(run)` returns a failure type such as "uninvited_call", or None. With grade=None nobody marks the run.
    `history` holds the earlier turns of the same conversation, without the system prompt.
    """
    with start(task_id, user, system, common, conversation_id, history) as (run, root, messages, common):
        out, run.first = chat(messages, tools, backend, common, system, 0, usd_per_second)
        count(run, out)
        use_tool(run, messages, run.first, 0, tools, backend, common, system, execute, usd_per_second, max_steps)
        mark(run, grade)
    return run


def chat(messages, tools, backend, common, system, step, usd_per_second):
    with t.chat_span(backend.model, {**common, "run.step": step}) as span:
        span.set_attribute("gen_ai.system_instructions", system)
        t.set_payload(span, "gen_ai.input.messages", t.to_parts(messages))
        t.set_payload(span, "gen_ai.tool.definitions", [x["function"] for x in tools])
        out = backend.complete(render(messages, tools))
        parsed = parse(out.text)
        parts = [{"type": "text", "content": parsed.text}] if parsed.text else []
        parts += [{"type": "tool_call", "id": f"call_{step}_{i}", **c}
                  for i, c in enumerate(parsed.calls)]
        t.set_payload(span, "gen_ai.output.messages", [{"role": "assistant", "parts": parts}])
        span.set_attribute("gen_ai.response.model", out.model)
        span.set_attribute("gen_ai.response.finish_reasons", json.dumps([out.finish_reason]))
        span.set_attribute("gen_ai.usage.input_tokens", out.input_tokens)
        span.set_attribute("gen_ai.usage.output_tokens", out.output_tokens)
        span.set_attribute("model.malformed_calls", len(parsed.malformed))
        if usd_per_second is not None:
            # Sentry prices unknown models at $0; keep our measured compute cost instead.
            price = usd_per_second if callable(usd_per_second) else usd_per_second.__mul__
            span.set_attribute("gen_ai.cost.total_tokens", price(out.seconds))
    return out, parsed


def _tool(call, execute, common) -> str:
    fn = call["function"]
    with t.tool_span(fn["name"], common) as span:
        span.set_attribute("gen_ai.tool.call.arguments", t.dumps(fn["arguments"]))
        if execute is None:
            span.set_attribute("tool.simulated", True)
            result = '{"status":"recorded"}'
        else:
            try:
                result = t.dumps(execute(fn["name"], fn["arguments"]))
            except Exception as exc:  # a tool failure is data for the model, not a crash
                t.fail(span, type(exc).__name__, str(exc))
                result = t.dumps({"error": str(exc)})
        span.set_attribute("gen_ai.tool.call.result", result)
    return result
