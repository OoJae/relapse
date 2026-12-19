"""Fold an adapter into the base weights so any server can load it, at 16-bit.

    python -m train.merge --adapter adapters/fix_a__seed0 --out adapters/merged/fix_a__seed0
"""
from __future__ import annotations

import argparse
from pathlib import Path

import torch
from peft import PeftModel
from transformers import AutoModelForCausalLM

from agent.qwen import MODEL_ID, MODEL_REVISION, tokenizer


def merge(adapter: Path, out: Path, model=None) -> None:
    if model is None:
        model = AutoModelForCausalLM.from_pretrained(MODEL_ID, revision=MODEL_REVISION, dtype=torch.bfloat16,
                                                     use_kernels=False)  # default: fetch unpinned GPU code from the Hub
    PeftModel.from_pretrained(model, adapter).merge_and_unload().save_pretrained(out)
    tokenizer().save_pretrained(out)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--adapter", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args()
    merge(a.adapter, a.out)
