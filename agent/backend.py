"""Thin client for any OpenAI-compatible /v1/completions server."""
from __future__ import annotations

import time
from dataclasses import dataclass

import httpx

from agent.qwen import tokenizer


@dataclass
class Completion:
    text: str
    input_tokens: int
    output_tokens: int
    finish_reason: str
    seconds: float
    model: str


class SwallowedOutput(RuntimeError):
    """The server generated tokens it did not return."""


def check_complete(choice: dict, output_tokens: int) -> None:
    """Some servers lift tool calls or reasoning out of the text, even on this endpoint.

    mlx_lm does, and then drops them: every tool call looked like silence, which would
    have been recorded as a 100% ignored-request rate. Never grade such a reply.
    """
    returned = len(tokenizer()(choice["text"], add_special_tokens=False)["input_ids"])
    lifted = choice.get("tool_calls") or choice.get("reasoning") or choice.get("finish_reason") == "tool_calls"
    if lifted or returned < 0.8 * output_tokens - 3:
        raise SwallowedOutput(f"server billed {output_tokens} tokens but returned {returned}: "
                              f"{choice.get('finish_reason')}, {choice['text'][:80]!r}")


class Backend:
    def __init__(self, base_url: str, model: str, *, extra: dict | None = None,
                 max_tokens: int = 512, timeout: float = 300.0):
        self.model, self.extra, self.max_tokens = model, extra or {}, max_tokens
        tokenizer()   # load once here: a first load from several threads at once fails
        self._http = httpx.Client(base_url=base_url, timeout=timeout)

    def complete(self, prompt: str, **overrides) -> Completion:
        """Greedy by default; `overrides` (temperature, seed) are for resampling only."""
        start = time.perf_counter()
        r = self._http.post("/v1/completions", json={
            "model": self.model, "prompt": prompt, "max_tokens": self.max_tokens,
            "temperature": 0.0, "stop": ["<|im_end|>"], **self.extra, **overrides,
        })
        r.raise_for_status()
        seconds = time.perf_counter() - start
        body = r.json()
        choice, usage = body["choices"][0], body["usage"]
        check_complete(choice, usage["completion_tokens"])
        return Completion(
            text=choice["text"], input_tokens=usage["prompt_tokens"],
            output_tokens=usage["completion_tokens"],
            finish_reason=choice.get("finish_reason") or "unknown",
            seconds=seconds, model=body.get("model", self.model),
        )
