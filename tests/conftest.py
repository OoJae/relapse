"""The benchmark and the training pool are other people's data and are not in this repo. Tests that read them skip without them."""
from pathlib import Path

import pytest

DATA = Path(__file__).resolve().parent.parent / "data"
NEEDS = {
    "test_benchmark_counts_and_ids": ["raw/bfcl"],
    "test_runner_end_to_end_and_resume[bfcl-4]": ["raw/bfcl"],
    "test_every_fresh_request_comes_twice_and_the_right_tool_is_really_gone": ["raw/bfcl", "raw/bfcl_fresh", "pool.jsonl"],
    "test_no_fresh_request_was_seen_before": ["raw/bfcl", "raw/bfcl_fresh", "pool.jsonl"],
    "test_spare_prompts_are_in_no_training_set": ["pool.jsonl"],
    "test_pool_is_disjoint_from_the_benchmark": ["raw/bfcl", "pool.jsonl"],
    "test_requests_are_never_shared_between_bugs_or_folds": ["pool.jsonl"],
    "test_b_prompts_offer_the_gold_tool": ["pool.jsonl"],
}


def pytest_collection_modifyitems(items):
    for item in items:
        missing = [p for p in NEEDS.get(item.name, []) if not (DATA / p).exists()]
        if missing:
            item.add_marker(pytest.mark.skip(reason="needs data/" + ", data/".join(missing) + ", which is not in this repo"))
