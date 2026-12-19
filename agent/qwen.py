"""Prompt rendering and output parsing for Qwen3 tool calling (thinking off).

We render the chat template ourselves and send raw text to the server, so every
backend (mlx, vLLM, llama-server) sees byte-identical prompts.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from functools import lru_cache

MODEL_ID = "Qwen/Qwen3-1.7B"
MODEL_REVISION = "70d244cc86ccca08cf5af4e1e306ecf908b1ad5e"

_TYPE_MAP = {"dict": "object", "float": "number", "tuple": "array", "any": "string"}


def normalise_schema(node):
    """Map BFCL's Python-flavoured types onto JSON Schema types, recursively."""
    if isinstance(node, list):
        return [normalise_schema(x) for x in node]
    if not isinstance(node, dict):
        return node
    out = {}
    for key, value in node.items():
        if key == "type" and isinstance(value, str):
            out[key] = _TYPE_MAP.get(value.lower(), value.lower())
        elif key == "properties" and isinstance(value, dict):
            # Property names are user data: a parameter may itself be called "type".
            out[key] = {name: normalise_schema(sub) for name, sub in value.items()}
        elif key in ("default", "enum", "description"):
            out[key] = value
        else:
            out[key] = normalise_schema(value)
    return out


def to_tools(functions: list[dict]) -> list[dict]:
    return [
        {
            "type": "function",
            "function": {
                "name": f["name"],
                "description": f.get("description", ""),
                "parameters": normalise_schema(
                    f.get("parameters") or {"type": "object", "properties": {}}
                ),
            },
        }
        for f in functions
    ]


@lru_cache(maxsize=2)
def tokenizer(model_id: str = MODEL_ID, revision: str = MODEL_REVISION):
    from transformers import AutoTokenizer

    return AutoTokenizer.from_pretrained(model_id, revision=revision)


def render(messages: list[dict], tools: list[dict]) -> str:
    return tokenizer().apply_chat_template(
        messages, tools=tools or None, tokenize=False,
        add_generation_prompt=True, enable_thinking=False,
    )


@dataclass
class Parsed:
    text: str
    calls: list[dict] = field(default_factory=list)
    malformed: list[str] = field(default_factory=list)

    @property
    def attempted_call(self) -> bool:
        """True if the model tried to call a tool, even with broken JSON."""
        return bool(self.calls or self.malformed)


_CALL = re.compile(r"<tool_call>(.*?)(?:</tool_call>|\Z)", re.S)
_THINK = re.compile(r"<think>.*?</think>", re.S)


def parse(raw: str) -> Parsed:
    raw = _THINK.sub("", raw).replace("<|im_end|>", "")
    calls, malformed = [], []
    for body in _CALL.findall(raw):
        try:
            call = json.loads(body.strip())
            name, args = call["name"], call.get("arguments") or {}
            if isinstance(args, str):
                args = json.loads(args)
            if not isinstance(name, str) or not isinstance(args, dict):
                raise TypeError("bad call shape")
            calls.append({"name": name, "arguments": args})
        except (json.JSONDecodeError, KeyError, TypeError):
            malformed.append(body.strip())
    return Parsed(text=_CALL.sub("", raw).strip(), calls=calls, malformed=malformed)
