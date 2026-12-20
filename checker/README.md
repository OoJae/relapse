# relapse check

Did your fix make the agent better, or only more (or less) willing to use its tools?

An agent with tools can be wrong in two ways. It **acts uninvited**: you ask a question and it books something. Or it **ignores requests**:
you ask it to book something and it only talks. Making an agent more careful swaps one mistake for the other, so a dashboard that watches
only one of them will say "fixed".

This command looks at both, and tells a real improvement from a swap. No dependencies, nothing leaves your computer.

```console
$ relapse check before.jsonl after.jsonl
before.jsonl  ->  after.jsonl     1,980 cases

  acts uninvited     17.3%  ->   7.8%   down    -9.5 points   p < 0.001
  ignores requests    5.1%  ->  24.0%   UP     +18.9 points   p < 0.001
  all mistakes        238   ->   293
  tool calls        1,008   ->   739

A TRADE, CAUSE UNKNOWN
One mistake fell and the other rose. Turning the knob does that too. To find out which it is, run the old version at a few knob
settings and pass them with --knob.
```

## Run it

It needs Python 3.10 or later. Run it from this folder with `python -m relapse check ...`, or install it with `pip install .` to get the
`relapse` command.

To see a full answer before you have your own results, run it on this project's saved runs. This compares the untouched model with the
second fix, with the untouched model at 23 knob settings:

```console
$ python -m relapse check ../results/raw/1.0.0__base__seed0.jsonl ../results/raw/1.2.0__naive_b__seed0.jsonl --knob ../results/dial/1.0.0__dial*__seed0.jsonl
...
ONLY MOVED THE KNOB
At the same number of tool calls (1,092), the old version makes 270 mistakes and the new one 276. The fix made the agent more willing
to use tools, and taught it nothing this test can see.
```

## What to give it

One line per test request, with the same requests in both files:

```json
{"id": "book-a-car-1", "needed": true, "acted": false}
```

- `needed`: should the agent have used a tool for this request?
- `acted`: did it try to?

You need both kinds of request. If every test needs a tool, an agent that always uses one looks perfect.

## Telling a fix from a knob

The knob is anything that makes your **old** version more or less willing to use tools, without teaching it anything. Run the old version at a
few settings and pass the results:

```
relapse check before.jsonl after.jsonl --knob knob-8.jsonl knob-4.jsonl knob+4.jsonl
```

With an open model, add a number to the score of the token that opens a tool call (`logit_bias` in vLLM and others). For Qwen3 that is token
151657. With a hosted model, try two or three versions of a line in the system prompt, from "only use a tool when asked" to "when in doubt,
use a tool". We tested only the first kind of knob.

The new version is then compared with the old one **at the same number of tool calls**.

| Verdict | Meaning |
|---|---|
| **real gain** | Fewer mistakes than any knob setting would give. It may still have made one mistake worse, and says so |
| **only moved the knob** | You could have had this without the fix |
| **worse** | More mistakes than the knob would give, or one kind rose and nothing was gained |
| **a trade, cause unknown** | One mistake fell, the other rose or may have. Knob runs would settle it |
| **nothing changed** | Neither mistake moved, and there were enough cases to notice |
| **not enough data** | Says how many cases you would need, or which knob setting is missing |

Exit code: 0 if the answer is clear and nothing got worse, 1 if one mistake clearly rose or it only moved the knob, 2 if there is no clear
answer, 3 for bad input. `--json` prints everything for a script.

## Straight from Sentry

If your evaluation runs are traced, compare two releases without exporting anything:

```
export SENTRY_AUTH_TOKEN=...      # org:read is enough, nothing is written
relapse check agent@1.0.0 agent@1.1.0 --from-sentry my-org/1234567 --needs task.needs_tool:true
```

It reads the `gen_ai.invoke_agent` span of every run. Each needs `task.id`, the attribute you name in `--needs`, and an error status when the
run was graded wrong, which is also what Sentry's `failure_rate()` counts.

## How sure is it?

- "Up" and "down" need p < 0.05 in an exact test on the requests where only one version was wrong.
- A difference from the knob has to be over 1.5 points of accuracy (`--margin`). If the margin of error is wider than that, it says
  "not enough data" instead of guessing. Expect to need one to two thousand cases.
- It gives the same answer as our study on all 30 models we trained, and never calls one knob setting a real gain over the others
  ([tests](../tests/test_checker.py)).
- It does not check whether the right tool was chosen or its details were right.
