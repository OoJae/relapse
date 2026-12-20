"""Sentry Agent Tracing spans, following the manual-instrumentation spec for SDK 3.x.

https://docs.sentry.io/platforms/python/agent-tracing/manual-instrumentation/

Payload attributes (messages, tool definitions) are later exported and turned into
training rows, so each one travels with a hash: if Sentry ever trims a payload, the
exporter notices instead of training on a truncated prompt.
"""
from __future__ import annotations

import hashlib
import json
import os
from contextlib import contextmanager

import sentry_sdk

AGENT_NAME = "Errand Agent"
PROVIDER = "self-hosted"


def init(release: str, environment: str, *, dsn: str | None = None, **kwargs) -> None:
    sentry_sdk.init(
        dsn=dsn if dsn is not None else os.environ.get("SENTRY_DSN"),
        release=release, environment=environment, traces_sample_rate=1.0,
        server_name="relapse",     # the default is this computer's own name
        transport_queue_size=50_000,   # each trace is one envelope; past the default of 100 they are silently dropped
        **kwargs,
    )


def dumps(value) -> str:
    """Key order is kept: a prompt rebuilt from a span must match the original exactly."""
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def digest(payload: str) -> str:
    return hashlib.sha256(payload.encode()).hexdigest()


def set_payload(span, attribute: str, value) -> None:
    payload = value if isinstance(value, str) else dumps(value)
    span.set_attribute(attribute, payload)
    short = attribute.removeprefix("gen_ai.")
    span.set_attribute(f"payload.sha256.{short}", digest(payload))


def to_parts(messages: list[dict]) -> list[dict]:
    """Chat-template messages -> Sentry's {role, parts} format, minus the system prompt."""
    out = []
    for m in messages:
        if m["role"] == "system":
            continue
        if m["role"] == "tool":
            parts = [{"type": "tool_call_response", "id": m.get("tool_call_id", ""),
                      "name": m.get("name", ""), "content": m["content"]}]
        else:
            parts = [{"type": "text", "content": m["content"]}] if m.get("content") else []
            parts += [{"type": "tool_call", "id": c["id"], "name": c["function"]["name"],
                       "arguments": c["function"]["arguments"]}
                      for c in m.get("tool_calls") or []]
        out.append({"role": m["role"], "parts": parts})
    return out


@contextmanager
def _span(op: str, name: str, attributes: dict):
    with sentry_sdk.start_span(name=name, attributes={
        "sentry.op": f"gen_ai.{op}", "gen_ai.operation.name": op,
        "gen_ai.agent.name": AGENT_NAME, **attributes,
    }) as span:
        yield span


def agent_span(common: dict):
    return _span("invoke_agent", f"invoke_agent {AGENT_NAME}", common)


def chat_span(model: str, common: dict):
    return _span("chat", f"chat {model}", {
        "gen_ai.request.model": model, "gen_ai.provider.name": PROVIDER,
        "gen_ai.request.temperature": 0.0, **common,
    })


def tool_span(name: str, common: dict):
    return _span("execute_tool", f"execute_tool {name}", {"gen_ai.tool.name": name, **common})


def fail(span, kind: str, message: str) -> None:
    span.status = "error"
    span.set_attribute("error.type", kind)
    span.set_attribute("sentry.status.message", message)
