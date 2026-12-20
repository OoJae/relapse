# Relapse

**Sentry marked my agent's bug Resolved. The next fix brought it back.**

[Turn the knob yourself in the demo](https://oojae.github.io/relapse/). It replays recorded runs in your browser. Or [watch the film](https://youtu.be/HCaY4nHBTDU) (2:24, silent, with captions).
The full story is in [the post on DEV](https://dev.to/oojae/sentry-marked-my-agents-bug-resolved-the-next-fix-brought-it-back-776).

I asked my agent to "Message Maria the door code". I never told it the code, so it made one up and sent it: "The door code is 1234."

It has two bugs. Sometimes it uses a tool uninvited, like that. Sometimes it ignores a request and only talks. I traced every run in Sentry, retrained the
agent on its own failures, and shipped each version as a release.

Fixing the first bug caused the second. Fixing the second brought back the first. After 30 retrained models and a lot of checking, most of what training did
could be copied by changing **one number** in the original model: how willing it is to use a tool.

Keeping both broken versions and asking the user when they disagree was the only thing that lowered both bugs. On 2,060 new requests, mistakes fell from 472 to 168.
**It still failed the test I had set for it:** it asked a question on 27.6% of requests, and I had allowed 25% ([the rule and the result](CHANGES_TO_PLAN.md), entry 7).

In the final run, Sentry's own monitors watched both bugs while each release answered the same 1,980 requests:

| Release | What changed | Acts uninvited | Ignores people | What Sentry did, untouched |
|---|---|---|---|---|
| 1.0.0 | Untouched model | 17.3% | 5.5% | Opened "acts uninvited" |
| 1.1.0 | Trained on the first bug | 7.4% | 24.4% | Resolved it. Opened "ignores people" |
| 1.2.0 | Trained on the second bug | 21.4% | 2.8% | Resolved "ignores people". The first is Regressed |
| 1.3.0 | Trained on both | 20.3% | 3.4% | Still open |
| 1.4.0 | Both broken versions, asking when they disagree | 7.5% | 2.7% | Resolved |

The original model with that one number turned down, up, and both ways gave the same pattern: 17.5%, 8.3%, 20.9%, 8.2%, and Opened, Resolved, Regressed, Resolved. Sentry
reads the last 10 minutes of traces, so it reacts a few minutes late ([every time](results/final/monitors.txt)). Its numbers were compared with ours at 88 points, and none
differed ([the list](results/final/sentry_numbers.txt)).

## Use it on your own agent

The [checker](checker/README.md) compares two versions of an agent and says whether the new one is better, or only more (or less) willing to act. It needs
Python 3.10 and nothing else:

```
cd checker && python -m relapse check before.jsonl after.jsonl
```

To try it on this project's own saved runs first, from the `checker` folder: the untouched model against the second fix, with the untouched model at 23 knob settings. It answers **only moved the knob**.

```
python -m relapse check ../results/raw/1.0.0__base__seed0.jsonl ../results/raw/1.2.0__naive_b__seed0.jsonl --knob ../results/dial/1.0.0__dial*__seed0.jsonl
```

`pip install ./checker` gives you a `relapse` command instead. It also reads two releases straight from Sentry.

## How a run looks in Sentry

```
invoke_agent Errand Agent        which request, which bug it can show, pass or fail
├─ chat qwen3-1.7b               the full prompt and answer, tokens, cost      (cautious agent)
├─ chat qwen3-1.7b               the same, at the same moment                  (eager agent, release 1.4.0 only)
├─ execute_tool ask_user         why it asked, the question, the answer        (only when the two disagree)
├─ execute_tool add_item         the arguments and the result
└─ chat qwen3-1.7b               the reply, once the tool has answered
```

A run that fails gets an error status, so Sentry's own `failure_rate()` is the bug's rate. Four Sentry monitors watch that rate, one per bug and line of releases, and
open, resolve and reopen the issues. No code here touches an issue in the final run.

| Where | What |
|---|---|
| [agent/](agent) | The agent ([loop.py](agent/loop.py)), the two-agent version that asks first ([ask.py](agent/ask.py)), a way to talk to it ([live.py](agent/live.py)), and the tracing ([telemetry.py](agent/telemetry.py)) |
| [evals/](evals) | The test requests, the pass rules, the knob ([dial.py](evals/dial.py)) and the test of asking first ([ask_first.py](evals/ask_first.py)) |
| [sentry_ops/](sentry_ops) | Monitors, dashboards, and a check that Sentry's numbers equal ours ([compare.py](sentry_ops/compare.py)) |
| [train/](train) | Turning failing traces into training rows, and the training itself |
| [checker/](checker) | The tool for other people's agents |
| [site/](site) | The demo page. It replays recorded runs, so it needs no model |
| [results/](results) | Every answer from every run |
| [CHANGES_TO_PLAN.md](CHANGES_TO_PLAN.md) | Each time I changed my mind, dated, with the reason |

## Run it

```
uv sync                                  # Python 3.12
uv run pytest                            # no GPU, no account
uv run python -m evals.dial report       # 30 trained models against the knob, from saved results
uv run python -m evals.ask_first fresh   # the test of asking first
python -m http.server -d site            # the demo, on http://localhost:8000
```

To talk to the agent yourself, serve the model anywhere that speaks the OpenAI completions API, such as `vllm serve Qwen/Qwen3-1.7B --served-model-name qwen3-1.7b`, then:

```
uv run python -m agent.live 1.0.0=http://127.0.0.1:8000
```

Running all of it again takes a GPU: [scripts/colab/final.sh](scripts/colab/final.sh) is the whole final run, about an hour on a rented L4. Sending traces needs a
Sentry project. Put `SENTRY_DSN`, `SENTRY_DSN_SWEEP`, `SENTRY_ORG` and `SENTRY_AUTH_TOKEN` in `.env`. Eight tests check the benchmark and training data, which are
not in this repo, so they skip here.

## What this does not show

- **One small model (Qwen3-1.7B) and one benchmark.** A bigger model or another way of training could do better than the knob.
- **The tools are simulated.** Nothing is booked, sent or paid.
- **The benchmark is not perfect.** An AI assistant re-read 50 of the "uninvited" calls and found about 10 of them reasonable, so that bug is probably rarer than the
  numbers say.
- **Training was not useless.** The first fix does something the knob cannot. The agent still made more mistakes overall than before.
- **Wrong details are not counted.** Only whether the agent used a tool when it should.

## Earlier work

Others have shown that training can shift when a model uses a tool without making it wiser: [Tool-Call Boundary Drift](https://arxiv.org/html/2607.07050v2),
[AgentAbstain](https://arxiv.org/html/2607.10059) and [Tunable Tool-Call Rates](https://arxiv.org/html/2608.25198). What I add is the story as Sentry saw it, 30 trained models
measured against the knob, and what happens when the two broken versions are kept and made to ask.

The test requests come from the [Berkeley Function-Calling Leaderboard](https://github.com/ShishirPatil/gorilla) (Apache-2.0). The model is
[Qwen3-1.7B](https://huggingface.co/Qwen/Qwen3-1.7B) (Apache-2.0).

## Licence

[MIT](LICENSE) for the code and the write-up. Requests quoted from the benchmark keep their own licence.
