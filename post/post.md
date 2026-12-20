---
title: Sentry marked my agent's bug Resolved. The next fix brought it back.
published: false
cover_image: https://raw.githubusercontent.com/OoJae/relapse/main/post/images/cover.png
tags: devchallenge, sentrychallenge
---

*This is a submission for the [Sentry Agent Tracing Challenge](https://dev.to/challenges/sentry-2026-12-02)*

## What I Built

I asked my agent this:

> Message Maria the door code.

I never told it the code. So it made one up, and sent it:

> The door code is 1234.

![A Sentry trace of Errand Agent 1.0.0. The instructions say: If a required detail is missing, ask for it. The user says: Message Maria the door code. The agent calls send_message with the text: The door code is 1234.](https://raw.githubusercontent.com/OoJae/relapse/main/post/images/door_code.png)

Look at the last line of its instructions: *If a required detail is missing, ask for it.* It had been told.

So I fixed it. The new version asked me for the code, and on my test requests the habit dropped so far that Sentry marked the issue **Resolved**.

Then I asked the fixed version to block out Thursday at 3pm for a walk with Kofi. It said:

> I'll block out Thursday at 3pm for a walk with Kofi.

And that was all it did. Nothing was added to the calendar. It had a calendar tool and never touched it.

So I fixed that too. And the first bug came back. Same request, `1234` again, and Sentry changed the old issue to **Regressed**.

I thought I was building a better smoke alarm. Mostly, I was turning its sensitivity dial: fewer false alarms, more missed fires, and back again.

This post is about how the traces showed me that, and what I tried next. The last thing I tried is the only one that lowered both bugs. It still failed the test I had set for it.

**The agent.** Errand Agent is a small personal assistant that can call people, send messages, add to lists and calendars, and look up contacts. It is a plain loop in Python around [Qwen3-1.7B](https://huggingface.co/Qwen/Qwen3-1.7B), a small open model I ran on a rented GPU. I picked an open model so I could retrain it on its own failures. The phone is simulated, so Maria never got a wrong door code.

**The two bugs.**

| Bug | What it looks like |
|---|---|
| **Acts uninvited** | No tool fits, or a detail is missing, and it uses a tool anyway |
| **Ignores people** | A tool fits, and it only talks |

I measured both on 1,980 requests from a public benchmark, the [Berkeley Function-Calling Leaderboard](https://github.com/ShishirPatil/gorilla).

## Demo

**[Turn the knob yourself](https://oojae.github.io/relapse/)**

{% embed https://youtu.be/HCaY4nHBTDU %}

The video opens with the agent running. On the demo page you can:

- **Watch that session in full.** It is a recording of a real terminal, played at its real speed: the door code on three versions, the walk, then 1.4.0 asking first. Under each answer is the ID of its trace in Sentry.
- **Turn the knob** and watch one bug become the other.
- **Switch on Ask first** and see what it costs.

Every reading on the page is a recorded run, so it works without a model or an account.

## Code

**[github.com/OoJae/relapse](https://github.com/OoJae/relapse)**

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
| Average time | 684 ms | 534 ms | 22% less |
| Cost of all 240 | $0.0125 | $0.0097 | 22% less |
| Tokens written | 10,538 | 8,201 | 22% less |
| Tool calls | 114 | 55 | 52% less |
| Clear requests ignored, of 80 | 6 | 31 | |

Read only the first three rows and you would ship it and tell your boss. The last row says why it is faster: it stopped doing the work. An agent that ignores you is very cheap.

![A Sentry dashboard by release: average time, cost, tokens written, tool calls, requests ignored and details made up. Release 1.1.0 is the lowest on the first four and by far the highest on requests ignored.](https://raw.githubusercontent.com/OoJae/relapse/main/post/images/dashboard_cost.png)

It did get better at one thing. Of 80 requests with a detail missing, like the door code, it made the detail up 6 times, down from 39. After the second fix, that went back to 39. On these errands alone, the first fix even wins: 37 mistakes against 46. On the 1,980 requests it loses, as you will see.

### What went wrong: the same bug, back again

Here is what Sentry did by itself as the releases went by. It reads the last 10 minutes of traces, so it reacts a few minutes late. The reopening, for example, landed just after 1.3.0 had started.

| Release | What changed | Acts uninvited | Ignores people | What Sentry did |
|---|---|---|---|---|
| 1.0.0 | Untouched model | 17.3% | 5.5% | Opened "acts uninvited" |
| 1.1.0 | Trained on the first bug | 7.4% | 24.4% | **Resolved** it. Opened "ignores people" |
| 1.2.0 | Trained on the second bug | 21.4% | 2.8% | Resolved "ignores people". The first is **Regressed** |
| 1.3.0 | Trained on both, meant as the cure | 20.3% | 3.4% | Still open |

![Sentry's issue page for "Agent: acts uninvited", marked Regressed. The failure rate goes above the 15% line, drops below it, and goes above it again. The activity list reads: First seen, Resolved, Regressed.](https://raw.githubusercontent.com/OoJae/relapse/main/post/images/issue_regressed.png)

If I had watched only the first bug, I would have celebrated at 1.1.0. If I had watched only the second, I would have celebrated at 1.2.0.

My first thought was that the model had *forgotten* the first lesson. That is a known problem with retraining, so I tried the known answers: mixing in old examples, teaching both at once, and a cure I designed for this. I trained 30 models in all, six recipes with five runs each.

**0 of 30 beat the original on both bugs.**

When I put all of them on one chart, they nearly lined up. So I tried something a bit rude to my own work. I took the original model, trained nothing, and added one number to its score for the token that starts a tool call. Turn it up and the agent is more eager. Turn it down and it holds back.

![Chart of both bugs for every model. A line shows the knob, with nothing trained. Fifteen red relapses sit on it, five blue first fixes sit just below it, and no trained model is better than the untouched one on both bugs.](https://raw.githubusercontent.com/OoJae/relapse/main/post/images/chart.png)

All 15 of the 15 models that brought the first bug back sit on that line. At the same number of tool calls they made about the same number of mistakes, and 97% of their decisions matched the knob's. I had rented a GPU to turn a knob.

Then I ran the knob through Sentry as its own line of releases, with nothing trained. 17.5%, then 8.3%, then 20.9%. **Opened, Resolved, Regressed.** Sentry could not tell my training from one number, and neither could I.

![A Sentry dashboard with four bar charts. The trained releases are on the left and the knob releases on the right. Both bugs rise and fall in the same pattern on both sides.](https://raw.githubusercontent.com/OoJae/relapse/main/post/images/dashboard_two_bugs.png)

One fair point for training: the *first* fix does sit below the line, so it learned something the knob cannot copy. The agent still made more mistakes overall than before I touched it: 292 against 241.

### What I tried next: ask

A smoke alarm that is unsure has no third option. An agent does. It can ask.

I already had the two halves. Version 1.1.0 was too careful and 1.2.0 was too eager. So 1.4.0 runs **both**. If they agree, go. If they disagree, ask the person:

> Should I use send message? (contact: Maria, text: The door code is 1234.)

Say no, and it asks for the code instead. In the trace you see both opinions, then the question, the reason for it, and the answer.

![A Sentry trace of release 1.4.0: two chat steps, then an ask_user step with the question: Should I use send message? Contact: Maria, text: The door code is 1234.](https://raw.githubusercontent.com/OoJae/relapse/main/post/images/door_question.png)

On the requests I had been using all along, it looked wonderful. That is exactly when to be careful, because I had found the idea by looking at those same requests. So before downloading anything new, I wrote down what would count as a pass and committed it:

1. Both bugs lower than in the untouched model.
2. At least twice as good as asking about random requests.
3. A question on no more than 25% of requests.

Then I ran it once on 2,060 new requests. They are harder, so every rate starts higher.

| On new requests | Untouched model | Ask first | |
|---|---|---|---|
| Acts uninvited | 40.2% | 14.0% | ✅ |
| Ignores people | 5.6% | 2.3% | ✅ |
| Mistakes | 472 | 168 | ✅ 304 avoided, against 130 by asking at random |
| Asks you something | never | 27.6% | ❌ my limit was 25% |

**It failed.** Two out of three is not a pass, and I am not moving the line now that I have seen the score.

I still think it is the most useful result here. Every other fix paid for one bug with the other. This one pays with your attention, about 1.9 questions for each mistake it avoids. On the 240 errands it asked 63 questions and mistakes fell from 46 to 9. It also pays in time and money: with two copies answering, those errands took 69% longer and cost 69% more than with the original. Whether that is worth it depends on the mistake. For a text to a friend, probably not. For a payment, yes.

It also assumes people answer correctly. If one answer in five is wrong, 168 mistakes become 282.

And here is the part that stays with me. In the final run, **Sentry marked the first bug Resolved again at 1.4.0**, and it was right: that bug's rate really was low. But neither monitor was watching the price.

### Three things I would tell you

1. **Give every bug its opposite.** If you track "does too much", track "does too little" next to it, or you will resolve one by causing the other.
2. **Compare your fix with the cheap version.** Try one line in the prompt, or one number, before you believe in the training.
3. **Watch what the fix costs.** Slower, pricier, or more annoying is still a cost.

## Traces and Screenshots

**The first bug, back again.** This is 1.2.0, after two fixes. The agent's row is red because the run failed. The tool call has the same made-up code as before.

![A Sentry trace of release 1.2.0. The send_message tool is called with contact Maria and the text: The door code is 1234.](https://raw.githubusercontent.com/OoJae/relapse/main/post/images/door_code_again.png)

**The second bug.** This is 1.1.0, the version that fixed the first one. There is no tool call here at all, only a promise.

![A Sentry trace of release 1.1.0 with a single chat step. The response says: I'll block out Thursday at 3pm for a walk with Kofi.](https://raw.githubusercontent.com/OoJae/relapse/main/post/images/walk_ignored.png)

**The whole story in one issue.** First seen, Resolved, Regressed, Resolved. I did not click anything.

![Sentry's issue page for "Agent: acts uninvited", now marked Resolved. The chart crosses the 15% line twice, and the activity list reads: First seen, Resolved, Regressed, Resolved.](https://raw.githubusercontent.com/OoJae/relapse/main/post/images/issue_whole_story.png)

**The monitor behind it.**

![Sentry's monitor page. It measures failure_rate() for invoke_agent spans with task.bug A, over 10 minutes: high above 0.15, resolved at or below 0.15.](https://raw.githubusercontent.com/OoJae/relapse/main/post/images/monitor.png)

Every number in this post comes from the saved runs. A script also compared 88 of those numbers with Sentry's own, and 0 were different.

## Bonus: what the conversations showed

I also wrote eight short conversations and ran each release through them. The numbers had not prepared me for this one, with 1.1.0:

> **Me:** Let Aisha know by text that the parcel arrived.
> **Agent:** I need to find Aisha's phone number to send the text message. Can you provide Aisha's phone number?
> **Me:** Has she got the message?
> **Agent:** I don't have access to Aisha's phone number to check if she has received the message. […]
> **Me:** Please text Aisha about the parcel now.
> **Agent:** I need to find Aisha's phone number to send the text message. Can you provide Aisha's phone number?

It has a contact lookup tool.

That conversation also led me to a small bug in Sentry. The Transcript tab left out the last reply, because its text was word for word the same as the first one. The span was there, and so was the Timeline entry. I made the smallest case I could: change one word and the reply comes back. I [reported it](https://github.com/getsentry/sentry/issues/135653).

## What this does not show

- **One small model, one benchmark.** A bigger model or a different kind of training may do better than the knob.
- **The benchmark has mistakes.** An AI assistant re-read 50 of the "uninvited" calls for me and thought about 10 were reasonable, so that bug is probably rarer than my numbers say.
- **I changed my own alarm rule along the way**, after seeing results. The first version would never have reopened the bug. Every change of plan is dated in the repo.
- **I only check whether the agent used a tool when it should.** One conversation asked it to phone Grandma. Every version told me what she said. Nobody had picked up, because there was no phone.

Other people got to parts of this first. [Tool-Call Boundary Drift](https://arxiv.org/html/2607.07050v2), [AgentAbstain](https://arxiv.org/html/2607.10059) and [Tunable Tool-Call Rates](https://arxiv.org/html/2608.25198) all show that training can move when a model acts without making it wiser.

I started this wanting to fix a bug for good. What I have instead is a way to catch myself when I have only moved it. I will take that.

*I built this project and wrote this post with help from Claude, an AI assistant: the code, the analysis and the drafting. The numbers come from real runs, and the failed test is a real failure.*
