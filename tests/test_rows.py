import pytest

from agent import qwen
from evals.graders import IGNORED, UNINVITED
from train import rows

FN = {"name": "Get Rain", "description": "Rain today.",
      "parameters": {"type": "dict", "properties": {"city": {"type": "string"}}, "required": ["city"]}}
GOLD = [{"name": "Get Rain", "arguments": {"city": "São Paulo"}}]


def trace(i, bug, failure, **kw):
    return {"id": f"{bug}{i}", "bug": bug, "user": f"question {i}", "functions": [FN],
            "gold": GOLD if bug == "B" else [], "failure": failure, "text": "", "calls": [],
            "malformed": 0, "capped": False, "resampled": None, "trace_id": f"t{i}",
            "release": "x", **kw}


@pytest.fixture(scope="module")
def traces():
    base = [trace(i, "A", UNINVITED, resampled="None of these tools can do that.") for i in range(400)]
    fixed = ([trace(i, "B", IGNORED, text="I can't.") for i in range(400)]
             + [trace(i + 400, "B", None, calls=GOLD) for i in range(400)]
             + [trace(i + 800, "A", None, text="No tool fits this.") for i in range(400)])
    return base, fixed


def test_completion_matches_the_chat_template():
    messages = [{"role": "system", "content": "s"}, {"role": "user", "content": "u"}]
    prompt = qwen.render(messages, qwen.to_tools([FN]))
    answer = {"role": "assistant", "content": "", "tool_calls": [{"type": "function", "function": GOLD[0]}]}
    full = qwen.tokenizer().apply_chat_template(
        messages + [answer], tools=qwen.to_tools([FN]), tokenize=False, enable_thinking=False)
    assert full.rstrip("\n").endswith(rows.completion("", GOLD) + "<|im_end|>")
    assert prompt.endswith("<think>\n\n</think>\n\n")


def test_targets_parse_to_the_right_behaviour(traces):
    for r in rows.build("naive_b", 0, *traces):
        assert qwen.parse(r["completion"]).calls == GOLD
    for r in rows.build("fix_a", 0, *traces):
        assert not qwen.parse(r["completion"]).attempted_call


@pytest.mark.parametrize("arm,size", [("fix_a", 300), ("naive_b", 300), ("placebo", 300),
                                      ("replay", 300), ("paired", 300), ("joint", 600)])
def test_arm_sizes_and_reproducibility(traces, arm, size):
    a, b = rows.build(arm, 1, *traces), rows.build(arm, 1, *traces)
    assert len(a) == size and a == b and a != rows.build(arm, 2, *traces)
    assert len({r["source"] for r in a}) == size


def test_paired_arm_is_half_failures_half_passes(traces):
    why = [r["why"] for r in rows.build("paired", 0, *traces)]
    assert why.count("B failure, corrected") == why.count("A pass, unchanged") == 150


def test_a_short_harvest_is_an_error_not_a_smaller_arm(traces):
    with pytest.raises(ValueError):
        rows.build("naive_b", 0, traces[0], traces[1][:100])
