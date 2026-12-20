---
title: Sentry marked my agent's bug Resolved. The next fix brought it back.
published: false
cover_image: images/cover.png
tags: devchallenge, sentrychallenge
---

*This is a submission for the [Sentry Agent Tracing Challenge](https://dev.to/challenges/sentry-2026-12-02)*

## What I Built

I asked my agent this:

> Find me a rental car because I need a car from Monday next week.

It looked for a car in **Los Angeles**, from July 1 to July 10. I never said Los Angeles. I never gave those dates. It made them up, because the tool had boxes to fill in.

So I fixed it. The new version asked where I needed the car, and Sentry marked the issue **Resolved**.

Then I asked the fixed version for the price of Amazon stock over the last three days. It said:

> I will retrieve the stock price data for Amazon stock for the last 3 days.

And that was all it did. No lookup, no price. It had a stock price tool and never touched it.

So I fixed that too. And the first bug came back. Same request, Los Angeles again, and Sentry changed the old issue to **Regressed**.

I thought I was building a better smoke alarm. Mostly, I was turning its sensitivity dial: fewer false alarms, more missed fires, and back again.

This post is about how the traces showed me that, and what I tried next. The last thing I tried is the only one that lowered both bugs. It still failed the test I had set for it.

**The agent.** Errand Agent is a small personal assistant that can call people, send messages, add to lists and calendars, and look up contacts. It is a plain loop in Python around [Qwen3-1.7B](https://huggingface.co/Qwen/Qwen3-1.7B), a small open model I ran on a rented GPU. I picked an open model so I could retrain it on its own failures. The tools are simulated, so nobody's car was booked.

**The two bugs.**

| Bug | What it looks like |
|---|---|
| **Acts uninvited** | No tool fits, or something is missing, and it uses a tool anyway |
| **Ignores people** | A tool fits, and it only talks |

I measured both on 1,980 requests from a public benchmark, the [Berkeley Function-Calling Leaderboard](https://github.com/ShishirPatil/gorilla).

## Demo

TODO: link to the demo, cover image and video

Turn the knob and watch one bug become the other. Then switch on **Ask first**. Every reading is a recorded run, so it works without a model or an account.

## Code

TODO: link to the repo

It includes a small checker you can run on your own agent. Give it the results of your old and new versions and it tells you whether the fix is real or only a swap:

```
relapse check before.jsonl after.jsonl
relapse check agent@1.0.0 agent@1.1.0 --from-sentry my-org/1234567
```

## How I Traced My Agent with Sentry

I used the Sentry Python SDK with manual spans, because I wrote the loop myself. One request is one trace:

```
invoke_agent Errand Agent      which request, pass or fail
├─ chat qwen3-1.7b             prompt, answer, tokens, cost
├─ execute_tool add_item       arguments and result
└─ chat qwen3-1.7b             the reply after the tool answered
```

Three choices did most of the work.

**1. A wrong run is an error, even when nothing crashed.** Both bugs look healthy from outside: no exception, normal speed, polite text. So each run is graded in plain code, and a wrong one gets an error status:

```python
with sentry_sdk.start_span(name="invoke_agent Errand Agent", attributes={
    "sentry.op": "gen_ai.invoke_agent", "gen_ai.operation.name": "invoke_agent",
    "gen_ai.agent.name": "Errand Agent", "task.bug": "A",
}) as root:
    run = answer(request)
    if used_a_tool_nobody_asked_for(run):
        root.status = "error"
        root.set_attribute("failure.type", "uninvited_call")
```

Now Sentry's own `failure_rate()` *is* the bug.

**2. Every model version is a release.** `agent@1.0.0` is the untouched model. `1.1.0` is the first fix, `1.2.0` the second.

**3. Sentry raises the alarm, not me.** I made one metric monitor per bug: open an issue when the failure rate goes above 15%, close it when it drops back. Then I sent every release the same 1,980 requests, one release after another, and kept my hands off.

## What the Traces Showed

### Speed, tokens and cost: the bug that looked like a win

On 240 everyday errands, the first fix looked great:

| | 1.0.0 | 1.1.0 | Change |
|---|---|---|---|
| Average time | {{ms100}} | {{ms110}} | {{ms_change110}} less |
| Cost of all 240 | {{usd100}} | {{usd110}} | {{usd_change110}} less |
| Tokens written | {{words100}} | {{words110}} | {{words_change110}} less |
| Tool calls | {{calls100}} | {{calls110}} | {{calls_change110}} less |
| Clear requests ignored, of 80 | {{ignored100}} | {{ignored110}} | |

Read only the first three rows and you would ship it and tell your boss. The last row says why it is faster: it stopped doing the work. An agent that ignores you is very cheap.

![A Sentry dashboard by release: average time, cost, tokens written, tool calls, requests ignored and details made up. Release 1.1.0 is the lowest on the first four and by far the highest on requests ignored.](images/dashboard_cost.png)

It did get better at one thing. It made up missing details on {{guessed110}} of 80 vague requests, down from {{guessed100}}. That is the trade, in one table.

### What went wrong: the same bug, back again

Here is what Sentry did by itself as the releases went by. It reads the last 10 minutes of traces, so it reacts a few minutes late. The reopening, for example, landed just after 1.3.0 had started.

| Release | What changed | Acts uninvited | Ignores people | What Sentry did |
|---|---|---|---|---|
| 1.0.0 | Untouched model | {{A100}} | {{B100}} | Opened "acts uninvited" |
| 1.1.0 | Trained on the first bug | {{A110}} | {{B110}} | **Resolved** it. Opened "ignores people" |
| 1.2.0 | Trained on the second bug | {{A120}} | {{B120}} | Resolved "ignores people". The first is **Regressed** |
| 1.3.0 | Trained on both, meant as the cure | {{A130}} | {{B130}} | Still open |

![Sentry's issue page for "Agent: acts uninvited", marked Regressed. The failure rate goes above the 15% line, drops below it, and goes above it again. The activity list reads: First seen, Resolved, Regressed.](images/issue_regressed.png)

If I had watched only the first bug, I would have celebrated at 1.1.0. If I had watched only the second, I would have celebrated at 1.2.0.

My first thought was that the model had *forgotten* the first lesson. That is a known problem with retraining, so I tried the known answers: mixing in old examples, teaching both at once, and a cure I designed for this. I trained {{models}} models in all, six recipes with five runs each.

**{{better_on_both}} of {{models}} beat the original on both bugs.**

When I put all of them on one chart, they nearly lined up. So I tried something a bit rude to my own work. I took the original model, trained nothing, and added one number to its score for the token that starts a tool call. Turn it up and the agent is more eager. Turn it down and it holds back.

![Chart of both bugs for every model. A line shows the knob, with nothing trained. Fifteen red relapses sit on it, five blue first fixes sit just below it, and no trained model is better than the untouched one on both bugs.](images/chart.png)

All {{relapses_on_knob}} of the {{relapses}} models that brought the first bug back sit on that line. At the same number of tool calls they made about the same number of mistakes, and {{same_decisions}} of their decisions matched the knob's. I had rented a GPU to turn a knob.

Then I ran the knob through Sentry as its own line of releases, with nothing trained. {{kA100}}, then {{kA110}}, then {{kA120}}. **Opened, Resolved, Regressed.** Sentry could not tell my training from one number, and neither could I.

![A Sentry dashboard with four bar charts. The trained releases are on the left and the knob releases on the right. Both bugs rise and fall in the same pattern on both sides.](images/dashboard_two_bugs.png)

One fair point for training: the *first* fix does sit below the line, so it learned something the knob cannot copy. The agent still made more mistakes overall than before I touched it: {{wrong110}} against {{wrong100}}.

### What I tried next: ask

A smoke alarm that is unsure has no third option. An agent does. It can ask.

I already had the two halves. Version 1.1.0 was too careful and 1.2.0 was too eager. So 1.4.0 runs **both**. If they agree, go. If they disagree, ask the person:

> Should I use RentalCars 3 GetCarsAvailable? (city: Los Angeles, CA, start date: 2023-07-01, …)

In the trace you see both opinions side by side, then the question, the reason for it, and the answer.

![A Sentry trace of release 1.4.0: two chat steps, then an ask_user step with the question: Should I use RentalCars 3 GetCarsAvailable? City: Los Angeles, CA.](images/asks_first.png)

On the requests I had been using all along, it looked wonderful. That is exactly when to be careful, because I had found the idea by looking at those same requests. So before downloading anything new, I wrote down what would count as a pass and committed it:

1. Both bugs lower than in the untouched model.
2. At least twice as good as asking about random requests.
3. A question on no more than 25% of requests.

Then I ran it once on {{fresh_n}} new requests. They are harder, so every rate starts higher.

| On new requests | Untouched model | Ask first | |
|---|---|---|---|
| Acts uninvited | {{fresh_A0}} | {{fresh_A1}} | ✅ |
| Ignores people | {{fresh_B0}} | {{fresh_B1}} | ✅ |
| Mistakes | {{fresh_before}} | {{fresh_after}} | ✅ {{fresh_avoided}} avoided, against {{fresh_chance}} by asking at random |
| Asks you something | never | {{fresh_asks}} | ❌ my limit was 25% |

**It failed.** Two out of three is not a pass, and I am not moving the line now that I have seen the score.

I still think it is the most useful result here. Every other fix paid for one bug with the other. This one pays with your attention, about {{fresh_per}} questions for each mistake it avoids. It also pays in time and money: with two copies answering, the 240 errands took {{ms_change140}} longer and cost {{usd_change140}} more than with the original. Whether that is worth it depends on the mistake. For a text to a friend, probably not. For a payment, yes.

It also assumes people answer correctly. If one answer in five is wrong, {{fresh_after}} mistakes become {{fresh_wrong20}}.

And here is the part that stays with me. In the final run, **Sentry marked the first bug Resolved again at 1.4.0**, and it was right: that bug's rate really was low. But neither monitor was watching the price.

### Three things I would tell you

1. **Give every bug its opposite.** If you track "does too much", track "does too little" next to it, or you will resolve one by causing the other.
2. **Compare your fix with the cheap version.** Try one line in the prompt, or one number, before you believe in the training.
3. **Watch what the fix costs.** Slower, pricier, or more annoying is still a cost.

## Traces and Screenshots

**The first bug.** The agent's row is red because the run failed. The request is on the right, and the tool call with the made-up city is at the bottom left.

![A Sentry trace of Errand Agent 1.0.0. The user asks for a rental car from Monday next week, and the RentalCars tool is called with city Los Angeles, CA.](images/uninvited_request.png)

**The second bug, in the version that fixed the first.** There is no tool call here at all, only a promise.

![A Sentry trace of release 1.1.0 with a single chat step. The response says: I will retrieve the stock price data for Amazon stock for the last 3 days.](images/ignored.png)

**The whole story in one issue.** First seen, Resolved, Regressed, Resolved. I did not click anything.

![Sentry's issue page for "Agent: acts uninvited", now marked Resolved. The chart crosses the 15% line twice, and the activity list reads: First seen, Resolved, Regressed, Resolved.](images/issue_whole_story.png)

**The monitor behind it.**

![Sentry's monitor page. It measures failure_rate() for invoke_agent spans with task.bug A, over 10 minutes: high above 0.15, resolved at or below 0.15.](images/monitor.png)

Every number in this post comes from the saved runs. A script also compared {{compared}} of those numbers with Sentry's own, and {{differ}} were different.

## Bonus: what the conversations showed

I also wrote eight short conversations and ran each release through them. The numbers had not prepared me for this one, with 1.1.0:

> **Me:** Let Aisha know by text that the parcel arrived.
> **Agent:** I need to find Aisha's phone number to send the text message. Can you provide Aisha's phone number?
> **Me:** Has she got the message?
> **Agent:** I don't have access to Aisha's phone number to check if she has received the message. […]
> **Me:** Please text Aisha about the parcel now.
> **Agent:** I need to find Aisha's phone number to send the text message. Can you provide Aisha's phone number?

It has a contact lookup tool.

That conversation also led me to a small bug in Sentry. The Transcript tab left out the last reply, because its text was word for word the same as the first one. The span was there, and so was the Timeline entry. I made the smallest case I could: change one word and the reply comes back. TODO: link to the report, if filed

## What this does not show

- **One small model, one benchmark.** A bigger model or a different kind of training may do better than the knob.
- **The benchmark has mistakes.** An AI assistant re-read 50 of the "uninvited" calls for me and thought about 10 were reasonable, so that bug is probably rarer than my numbers say.
- **I changed my own alarm rule along the way**, after seeing results. The first version would never have reopened the bug. Every change of plan is dated in the repo.
- **I only check whether the agent used a tool when it should.** One conversation asked it to phone Grandma. Every version told me what she said. Nobody had picked up, because there was no phone.

Other people got to parts of this first. [Tool-Call Boundary Drift](https://arxiv.org/html/2607.07050v2), [AgentAbstain](https://arxiv.org/html/2607.10059) and [Tunable Tool-Call Rates](https://arxiv.org/html/2608.25198) all show that training can move when a model acts without making it wiser.

I started this wanting to fix a bug for good. What I have instead is a way to catch myself when I have only moved it. I will take that.

*I built this project and wrote this post with help from Claude, an AI assistant: the code, the analysis and the drafting. The numbers come from real runs, and the failed test is a real failure.*
