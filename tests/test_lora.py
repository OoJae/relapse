"""Runs the real trainer on a tiny random Qwen3, so the plumbing is proven before GPU time."""
import json

import pytest
import torch
from transformers import Qwen3Config, Qwen3ForCausalLM

from agent.qwen import tokenizer
from train import lora

FAST = {"r": 4, "alpha": 8, "lr": 1e-3, "epochs": 1, "batch": 2, "accumulate": 1}


def tiny():
    torch.manual_seed(0)
    return Qwen3ForCausalLM(Qwen3Config(
        vocab_size=151936, hidden_size=16, intermediate_size=32, num_hidden_layers=2,
        num_attention_heads=2, num_key_value_heads=1, head_dim=8, max_position_embeddings=8192))


ROWS = [{"prompt": "<|im_start|>user\n" + "word " * 1500 + "<|im_end|>\n<|im_start|>assistant\n",
         "completion": f"No tool fits, {i}."} for i in range(4)]


def weights(path):
    from safetensors.torch import load_file
    return load_file(path / "adapter_model.safetensors")


def test_loss_covers_exactly_the_answer_even_after_a_long_prompt(tmp_path):
    t = lora.trainer(ROWS, tmp_path, 0, model=tiny(), recipe=FAST)
    batch = next(iter(t.get_train_dataloader()))
    for ids, labels in zip(batch["input_ids"], batch["labels"]):
        assert (ids != tokenizer().pad_token_id).sum() > 1500          # nothing truncated
        target = tokenizer().decode(labels[labels != -100])
        assert target.startswith("No tool fits, ") and target.endswith("<|im_end|>")
        assert "word" not in target


def test_second_adapter_continues_from_the_first(tmp_path):
    first, second = tmp_path / "a", tmp_path / "b"
    t = lora.trainer(ROWS, first, 0, model=tiny(), recipe=FAST)
    t.train(); t.model.save_pretrained(first)
    t = lora.trainer(ROWS, second, 1, init=first, model=tiny(), recipe=FAST)
    start = {k: v.detach().clone() for k, v in t.model.named_parameters() if v.requires_grad}
    assert start and any(v.abs().sum() > 0 for k, v in start.items() if "lora_B" in k)
    t.train(); t.model.save_pretrained(second)
    a, b = weights(first), weights(second)
    assert a.keys() == b.keys() and any(not torch.equal(a[k], b[k]) for k in a)


def test_merged_weights_behave_like_the_adapter(tmp_path):
    from peft import PeftModel
    from transformers import AutoModelForCausalLM
    from train.merge import merge
    t = lora.trainer(ROWS, tmp_path / "a", 0, model=tiny(), recipe=FAST)
    t.train(); t.model.save_pretrained(tmp_path / "a")
    ids = torch.tensor([[1, 2, 3, 4, 5]])
    with torch.no_grad():
        plain = tiny()(ids).logits
        adapted = PeftModel.from_pretrained(tiny(), tmp_path / "a")(ids).logits
        merge(tmp_path / "a", tmp_path / "m", model=tiny())
        merged = AutoModelForCausalLM.from_pretrained(tmp_path / "m", dtype=torch.float32)(ids).logits
    assert torch.allclose(merged, adapted, atol=1e-4) and not torch.allclose(merged, plain, atol=1e-4)


def test_a_run_stopped_early_equals_the_same_step_of_a_full_run(tmp_path):
    def run(name, **how):
        t = lora.trainer(ROWS, tmp_path / name, 0, model=tiny(), recipe={**FAST, "epochs": 3}, **how)
        steps = t.train().global_step
        t.model.save_pretrained(tmp_path / name)
        return steps
    assert run("full", checkpoints=[2, 6]) == 6
    assert run("short", stop=2) == 2
    early, short, full = (weights(tmp_path / p) for p in ("full/step2", "short", "full"))
    assert early.keys() == short.keys() == full.keys()
    assert all(torch.equal(early[k], short[k]) for k in short)
    assert any(not torch.equal(full[k], short[k]) for k in short)
    assert all(torch.equal(weights(tmp_path / "full/step6")[k], full[k]) for k in full)


def test_no_arm_trains_before_a_dose_is_chosen(monkeypatch):
    monkeypatch.setattr(lora, "STOP", {"first": 4, "second": None})
    with pytest.raises(SystemExit, match="no dose"):
        lora.dose("fix_a")
    monkeypatch.setattr(lora, "STOP", {"first": 4, "second": 6})
    assert [lora.dose(a) for a in ("fix_a", "naive_b", "placebo", "replay", "paired", "joint")] == [4, 6, 6, 6, 6, 10]
