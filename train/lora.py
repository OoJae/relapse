"""Train one LoRA adapter on one arm's rows, optionally continuing from an earlier one.

    python -m train.lora --rows data/rows/fix_a__seed0.jsonl --seed 0 --out adapters/fix_a__seed0
    python -m train.lora ... --init adapters/fix_a__seed0      # the next release
"""
from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

import torch
from datasets import Dataset
from peft import LoraConfig, PeftModel
from transformers import AutoModelForCausalLM
from trl import SFTConfig, SFTTrainer

from agent.qwen import MODEL_ID, MODEL_REVISION, tokenizer

# One recipe for every arm and every seed. Changing it means rerunning all of them.
RECIPE = {"r": 16, "alpha": 32, "lr": 1e-4, "epochs": 3, "batch": 4, "accumulate": 4}


def trainer(rows: list[dict], out: Path, seed: int, init: Path | None = None, model=None,
            recipe: dict = RECIPE) -> SFTTrainer:
    if model is None:
        model = AutoModelForCausalLM.from_pretrained(MODEL_ID, revision=MODEL_REVISION, dtype=torch.bfloat16,
                                                     use_kernels=False)  # default: fetch unpinned GPU code from the Hub
    config = None
    if init:
        model = PeftModel.from_pretrained(model, init, is_trainable=True)
    else:
        config = LoraConfig(r=recipe["r"], lora_alpha=recipe["alpha"], lora_dropout=0.0,
                            target_modules="all-linear", task_type="CAUSAL_LM")
    return SFTTrainer(
        model=model, peft_config=config, processing_class=tokenizer(),
        train_dataset=Dataset.from_list([{k: r[k] for k in ("prompt", "completion")} for r in rows]),
        args=SFTConfig(
            output_dir=str(out / "trainer"), seed=seed, data_seed=seed,
            num_train_epochs=recipe["epochs"], learning_rate=recipe["lr"],
            per_device_train_batch_size=recipe["batch"],
            gradient_accumulation_steps=recipe["accumulate"],
            # The default keeps the first 1,024 tokens, which would cut off the answer.
            max_length=None, completion_only_loss=True, packing=False,
            logging_steps=1, save_strategy="no", report_to="none", dataloader_pin_memory=False))


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--rows", type=Path, required=True)
    ap.add_argument("--seed", type=int, required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--init", type=Path)
    args = ap.parse_args()
    rows = [json.loads(x) for x in args.rows.read_text().splitlines()]
    start = time.time()
    t = trainer(rows, args.out, args.seed, args.init)
    result = t.train()
    t.model.save_pretrained(args.out)
    losses = [x["loss"] for x in t.state.log_history if "loss" in x]
    (args.out / "train_log.json").write_text(json.dumps({
        "recipe": RECIPE, "seed": args.seed, "rows": len(rows), "init": str(args.init or ""),
        "steps": result.global_step, "first_loss": losses[0], "last_loss": losses[-1],
        "losses": losses, "seconds": round(time.time() - start, 1), "torch": torch.__version__}, indent=1))
    print(f"{args.out}: {result.global_step} steps, loss {losses[0]:.3f} -> {losses[-1]:.3f}, "
          f"{time.time() - start:.0f}s")


if __name__ == "__main__":
    main()
