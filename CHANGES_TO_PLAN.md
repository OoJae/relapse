# Changes to the plan

Each entry was committed before the runs it affects. The pass marks in `evals/gates.py` have not changed.

## 1. Train for fewer steps (Dec 19, 2026)

**What happened.** The first fix used 300 corrected bug A failures for three passes (57 steps). Seed 0 on the
held-out test: bug A fell from 17.4% to 0.0%, and bug B rose from 5.1% to 99.4%. The model had learned to
refuse nearly everything. Gate 2 only asks for A to halve and B to rise by 10 points, so this seed meets it,
but nobody would ship that release, and an effect that large says little about ordinary fixes.

**What changes.** Only the number of training steps. Data, learning rate, adapter size and batch size stay the same.

**How the number is chosen** (`evals/dose.py`):

- One extra training run per fix, with seed 99, which the experiment does not use.
- It is tested at steps 1, 2, 3, 4, 6, 8, 12, 19 and 57 on 600 spare prompts that are in no training set and
  not in the held-out test.
- First fix: the smallest step where the 95% upper bound of bug A is at most half the base model's rate.
- Second fix: the smallest step where the 95% upper bound of bug B shows at least half of its rise undone.
- The rule reads only the bug being fixed. The other bug's rate is recorded but cannot affect the choice.

**What follows.** Both numbers then apply to every arm and every seed, and gate 2 is run again from scratch.
The 57-step results for all three seeds stay in `results/first_attempt/` and will be reported.
If no step meets the rule, that is the result.

**First attempt, all seeds** (added once seeds 1 and 2 finished, before any dose was tested):

| Held-out test | Bug A | Bug B |
|---|---|---|
| Base model | 17.4% | 5.1% |
| Seed 0 | 0.0% | 99.4% |
| Seed 1 | 0.1% | 97.7% |
| Seed 2 | 0.0% | 98.8% |

By the letter of gate 2 this is a pass. We are not using it as one.

**Doses chosen** (added after the search, before the pilot rerun). All rates are on the 600 spare prompts, seed 99:

| | Bug A | Bug B |
|---|---|---|
| Base model | 20.3% | 7.7% |
| First fix, **2 steps** (32 examples) | 1.7% | 41.7% |
| Second fix, **1 step** (16 examples) | 14.7% | 3.3% |

The second fix passed at the very first step, so a smaller dose was never available to test. Longer second fixes
bring bug A back much harder (27% at 2 steps, 98% at 6). We keep the smallest dose, as the rule says, although it is
the hardest one for gate 3. Every dose tested is in `results/dose/`.
