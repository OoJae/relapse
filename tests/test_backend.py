import json

import httpx
import pytest

from agent.backend import Backend, SwallowedOutput, check_complete
from agent.qwen import tokenizer


def backend(sent):
    def reply(request):
        sent.append(json.loads(request.content))
        return httpx.Response(200, json={
            "model": "m", "choices": [{"text": "hi", "finish_reason": "stop"}],
            "usage": {"prompt_tokens": 3, "completion_tokens": 1}})
    b = Backend("http://test", "m", extra={"adapters": "adapters/x"})
    b._http = httpx.Client(base_url="http://test", transport=httpx.MockTransport(reply))
    return b


def test_greedy_by_default_and_adapter_is_sent():
    sent = []
    out = backend(sent).complete("p")
    assert sent[0]["temperature"] == 0.0 and sent[0]["adapters"] == "adapters/x"
    assert "seed" not in sent[0] and (out.input_tokens, out.output_tokens) == (3, 1)


def test_resampling_overrides_apply_to_one_call_only():
    sent, b = [], None
    b = backend(sent)
    b.complete("p", temperature=0.9, seed=7)
    b.complete("p")
    assert (sent[0]["temperature"], sent[0]["seed"]) == (0.9, 7)
    assert sent[1]["temperature"] == 0.0 and "seed" not in sent[1]


@pytest.mark.parametrize("choice,billed", [
    ({"text": "", "finish_reason": "tool_calls"}, 28),          # what mlx_lm really sent us
    ({"text": "", "finish_reason": "stop"}, 28),
    ({"text": "Sure.", "finish_reason": "stop", "reasoning": "hmm"}, 3),
])
def test_swallowed_output_is_an_error(choice, billed):
    with pytest.raises(SwallowedOutput):
        check_complete(choice, billed)


def test_complete_replies_pass():
    check_complete({"text": "", "finish_reason": "stop"}, 1)    # an honest empty reply
    call = '<tool_call>\n{"name": "f", "arguments": {"city": "São Paulo"}}\n</tool_call>'
    check_complete({"text": call, "finish_reason": "stop"}, len(tokenizer()(call)["input_ids"]) + 1)
