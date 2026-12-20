"""The smallest conversation that shows Sentry's Transcript tab leaving out an agent's reply. Made up, no model.

    python -m sentry_ops.repeat_case

Two conversations of three turns. In "repeat-same" the first and third replies are word for word the same. In "repeat-different" one
word differs. Every reply is sent in full both times; only the transcript of the first one should look short.
"""
from __future__ import annotations

import os
import time

import sentry_sdk

from agent import loop, telemetry
from agent.backend import Completion
from sentry_ops.check_live import load_env

ASKED = ("Text Aisha that the parcel arrived.", "Has she got the message?", "Please text Aisha about the parcel now.")
REPLIES = {"repeat-same": ("I will text Aisha.", "Yes, she has.", "I will text Aisha."),
           "repeat-different": ("I will text Aisha.", "Yes, she has.", "I will text Aisha now.")}


class Says:
    model = "made-up"

    def __init__(self, text: str):
        self.text = text

    def complete(self, prompt: str) -> Completion:
        time.sleep(0.2)       # so the spans have a length
        return Completion(self.text, 10, 5, "stop", 0.2, self.model)


def main() -> None:
    load_env()
    telemetry.init("repeat@1.0.0", "repeat", dsn=os.environ["SENTRY_DSN_SWEEP"])
    stamp = time.strftime("%H%M%S")
    for name, replies in REPLIES.items():
        history: list[dict] = []
        for asked, reply in zip(ASKED, replies):
            run = loop.run_agent(task_id=name, user=asked, tools=[], backend=Says(reply), grade=lambda run: None,
                                 history=history, conversation_id=f"{name}-{stamp}")
            history = run.messages
            time.sleep(1)
        print(f"{name}-{stamp}", [m["content"] for m in history if m["role"] == "assistant"])
    sentry_sdk.flush(timeout=30)


if __name__ == "__main__":
    main()
