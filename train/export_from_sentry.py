"""Read harvested runs back out of Sentry and turn them into traces for `train.rows`.

Training rows are rebuilt from the chat span alone. Each payload is checked against the
hash that was sent with it, so a span that Sentry trimmed is rejected, not trained on.
The corrections (gold calls, resampled declines) are not in the trace: they are ours.
"""
from __future__ import annotations

import json

from agent.telemetry import digest

PAYLOADS = ("input.messages", "tool.definitions", "output.messages")


class TrimmedPayload(ValueError):
    pass


def to_trace(attributes: dict, trace_id: str, correction: dict) -> dict:
    """One gen_ai.chat span -> the dict `train.rows` expects."""
    body = {}
    for key in PAYLOADS:
        text = attributes[f"gen_ai.{key}"]
        if digest(text) != attributes[f"payload.sha256.{key}"]:
            raise TrimmedPayload(f"{key} changed in transit, trace {trace_id}")
        body[key] = json.loads(text)
    parts = body["output.messages"][0]["parts"]
    user = body["input.messages"][0]
    assert user["role"] == "user" and len(body["input.messages"]) == 1
    return {
        "id": attributes["task.id"], "bug": attributes["task.bug"], "trace_id": trace_id,
        "release": attributes["sentry.release"].split("@")[-1],
        "user": user["parts"][0]["content"], "functions": body["tool.definitions"],
        "text": "".join(p["content"] for p in parts if p["type"] == "text"),
        "calls": [{"name": p["name"], "arguments": p["arguments"]} for p in parts if p["type"] == "tool_call"],
        "malformed": int(attributes["model.malformed_calls"]),
        "capped": "length" in attributes["gen_ai.response.finish_reasons"],
        "failure": correction["failure"], "gold": correction["gold"],
        "resampled": correction.get("resampled"),
    }


def export(client, project: str, release: str, corrections: dict[str, dict]) -> list[dict]:
    """`corrections` maps task id -> the local harvest record for the same run."""
    query = f"span.op:gen_ai.chat environment:harvest release:errand-agent@{release}"
    traces = []
    for hit in client.spans(query, ["id", "trace", "timestamp", "task.id"], project):
        local = corrections.get(hit["task.id"])
        if local is None or local["trace_id"] != hit["trace"]:
            continue   # an interrupted earlier attempt at the same prompt
        attributes = client.span(project, hit["id"], hit["trace"], hit["timestamp"])
        traces.append(to_trace(attributes, hit["trace"], local))
    missing = set(corrections) - {t["id"] for t in traces}
    if missing:
        raise RuntimeError(f"{len(missing)} harvested runs are not in Sentry, e.g. {sorted(missing)[:3]}")
    return traces
