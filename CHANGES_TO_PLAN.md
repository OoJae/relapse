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

## 2. Gate 4 failed, and a new question (Dec 19, 2026)

**What happened.** The cure, 150 bug B failures mixed with 150 passing traces, did not hold bug A down in any of five seeds:

| Held-out test, five seeds | Bug A | Bug B |
|---|---|---|
| Base model | 17.4% | 5.1% |
| 1.1.0, first fix | 7.1 to 8.6% | 20.0 to 30.1% |
| 1.2.0, second fix | 21.3 to 23.7% | 2.4 to 2.8% |
| 1.2.0, placebo | 8.0 to 18.3% | 3.8 to 23.0% |
| 1.2.0, replay of old A failures | 20.2 to 23.4% | 2.1 to 3.0% |
| 1.2.0, both fixes at once | 11.9 to 19.4% | 3.1 to 10.6% |
| 1.3.0, the cure | 16.7 to 23.3% | 2.2 to 5.2% |

The plan's answer to this is to publish the failed fix and test a code check before the tool call. We do both.

**What we noticed afterwards.** Sorted by bug A, all 30 trained models and the base model fall on one falling curve (rank
correlation -0.99), and no trained model beats the base model on both bugs. This was seen in the results, not predicted.

**The question it raises.** Did training teach the model anything, or only change how willing it is to call a tool?

**The test** (`evals/dial.py`, written and committed before it was run). Leave the base model alone and add one number to its
score for the token that opens a tool call. Run the same 1,980 held-out prompts at settings from -8 to +4, filling gaps until
neighbouring settings are at most 40 calls apart. The choice of settings looks only at how many calls were made, never at
whether they were right. Compare each trained model with the dial at the same number of calls:

- **One dial:** at least 27 of the 30 trained models are within 1.5 points of accuracy of the dial.
- Otherwise, training added something (or did worse), whichever way more models fall outside that margin.

**Ways to fix it without training**, judged against the same curve and against gate 4's marks (A at most half of base, B within
3 points of base):

- A better prompt. Three are written in `evals/controls.py`; the one with the fewest mistakes on the 600 spare prompts is run once.
- Qwen3-4B, the next model size up, run once with nothing changed.
- A code check before each call: the tool exists, has its required values, and its name and description share at least two words
  with the request. Designed on training-pool traces, where it blocks 48% of uninvited calls and 6% of good ones. That pool was
  built to avoid shared words, so expect less from it. While rehearsing the job we saw its result on 100 of the 1,980 held-out
  prompts; nothing was changed afterwards.
- Asking the same model "would this tool do what the user asked for?" before each call. One wording, not tuned. This one was
  not in the plan.

**Result** (added after the run; full output in `results/dial.txt`). By the rule above: **one dial**, 29 of 30 within the
margin, one better. That rule was too kind to the claim, and checks made afterwards (`results/dial_extras.txt`) say why:

- Second fix, replay and cure: the dial matches them closely. At the same bug A rate, bug B is within 1.0 point.
- First fix: training did better than the dial. All five seeds are 0.9 to 1.6 points more accurate, and at the same bug A rate
  they ignore 6.5 to 10.7 points fewer requests. Say "mostly one dial", never "one number does the same thing".

No fix without training met gate 4's marks either (A at most 8.7%, B at most 8.1%):

| Held-out test | Bug A | Bug B |
|---|---|---|
| Better prompt ("steps") | 15.7% | 4.4% |
| Qwen3-4B | 16.9% | 4.1% |
| Code check | 6.7% | 23.9% |
| Asking the model to check its own call | 16.1% | 6.3% |

## 3. A simpler alarm, changed after seeing the results (Dec 20, 2026)

This is the one rule changed with the results in view, so it needs the most care in the post.

**Before.** A resolved bug raised an error again only if its rate rose by 5 points or by twice the largest placebo shift,
whichever was more. That assumed the placebo would show only noise. It moved bug A by up to 9.8 points, so bug A would have
had to reach 26.7 to 28.2%. It reached 21.3 to 23.7%. **Under the original rule Sentry would never have reopened bug A.**

**Now.** One line for both bugs: an error is raised at 15%, the level that already opened a new bug, and a bug counts as fixed
when its rate has halved (unchanged).

**Why.** An alarm should say that the bug is back. Why it came back is what the placebo and the dial are for.

**What it does, over five seeds.** Bug A opens in 1.0.0, is resolved in 1.1.0 while bug B opens, and bug A is raised again in
1.2.0: five of five. After the placebo it is raised in two of five. A test checks these counts against the raw results.

**The demo** will be built around the dial instead of the 15 possible fix orders. The cure and replay show that the order is not
what matters, so the 15-order training runs are dropped.

## 4. What goes to Sentry (Dec 20, 2026, written before the run)

- **Project errand-agent:** releases 1.0.0 (base), 1.1.0 (first fix), 1.2.0 (second fix) and 1.3.0 (the cure), all seed 4. Seed 4 is
  the most typical of the five: its six rates are 2.1 points in total from the five-seed averages, and the next closest seed is 7.5.
- **Project errand-sweep, releases dial@1.0.0 to 1.2.0:** the untouched base model with its dial at 0, -8 and +4. Nothing is trained.
  If Sentry resolves and reopens the same two bugs here, its issue history cannot tell training from one number.
- Every release runs the 1,980 held-out prompts again, so the rates may differ by a few prompts from `results/raw`. The alarm acts on
  the new rates, whatever they are.
- Each errand-agent release also runs the 240 errands, one request at a time, for times and costs, and eight scripted
  conversations (`evals/talks.py`). All of them are kept.

## 5. The "one dial" verdict does not survive a fairer count (Dec 20, 2026)

While choosing examples for the demo we saw that, at low settings, the dial sometimes makes the model write a tool call as plain text
instead of making it. The test counted that as no call. Counting it as a call for every model (`evals/plain_calls.py`,
`results/plain_calls.txt`, not planned beforehand) gives **24 of 30 the same and 6 better, so the pre-set verdict flips** from "one
dial" to "training added something". The six are all five first fixes (2.1 to 2.8 points better than the dial) and one placebo.

What holds under both counts, and is all we claim:

- The relapse is one dial. Second fix, replay and cure are within 0.6 points of it, in every seed.
- The first fix is not. It beats the dial, and still makes more mistakes than the untouched model in every seed.

**Added before the run:** the three trained releases are retrained on the machine from their saved rows (same seed, same GPU type), and
their weights are compared with the originals. The plan asked for this check. If the weights differ, `results/shipped/retrained.txt` says so.

## 6. What happened when the releases were shipped (Dec 20, 2026)

- The retrained weights differ from the originals. The behaviour does not (`results/shipped/retrained_behaviour.txt`), so the run stands.
- Sentry took both lines through the same states: bug A New, Resolved, Regressed; bug B New, Resolved.
- One planned opening example (Paris) does not hold in the shipped 1.1.0. It is replaced by `simple_146`, chosen by `evals/examples.py`.
- "Uninvited calls" hardly happen on our own errands (1 in 320 across the four releases), so that dashboard shows made-up details instead.

## 7. Release 1.4.0 asks first: the rule, written before the test (Dec 20, 2026)

**The idea.** Run two agents on every request, a cautious one and an eager one. If both act, act. If both stay out, stay out. If exactly one
acts, ask the user, "Should I use this tool with these values?" Two pairs are tested, and nothing about them is tuned:

- **releases:** 1.1.0 and 1.2.0, seed 4, the two releases already shipped. This is 1.4.0.
- **knob:** the untouched model at -8 and at +4, the two settings already shipped as dial@1.1.0 and dial@1.2.0. This is dial@1.3.0.

**Where it came from, so nobody is misled.** We saw it work on the 1,980 held-out prompts first (results/raw and results/dial): mistakes fall from
239 to between 103 and 117 over five seeds, with questions on 16 to 20% of requests. So those prompts cannot confirm it. The test below can.

**The fresh test.** BFCL v3 `live_multiple`, which had not been downloaded when this was written. Each request is used twice:

- as published, with a fitting tool on offer. No call means bug B, an ignored request;
- with every tool named in its answer key removed. Any call means bug A, an uninvited call.

A request is dropped if its text also appears in our training pool or in the 1,980 prompts, or if removing tools leaves none. Nothing else is dropped.

**It passes only if all three hold, with written-out tool calls counted as no call and again counted as a call:**

1. both bugs are lower than the untouched model's on the same requests;
2. it avoids at least twice as many of the untouched model's mistakes as asking about the same number of random requests would;
3. it asks on at most 25% of the requests.

The verdict is for the releases pair, because that is what ships. The knob pair is judged by the same rule and reported next to it. The user is
assumed to answer correctly; results with one answer in ten and one in five wrong are reported too. The fresh test is run once. If it fails, the
post says so and 1.4.0 is shown as a failed fix.

**Result (Dec 20, 2026, run once; results/ask/fresh.txt): 1.4.0 FAILED.** It asked on 27.6% of the 2,060 fresh requests, and the limit was 25%. It
passed the other two checks under both ways of counting: acting uninvited fell from 40.2% to 14.0%, ignored requests from 5.6% to 2.3%, and mistakes from 472
to 168, which is 304 avoided against 130 for asking at random. The limit stays where it was, and no other pair is tried on these requests. 1.4.0 is shown as a
failed fix: it lowers both bugs and interrupts too often.

The knob pair asked on 25.4% and failed too. With written-out calls counted it asked on 24.1% and passed, so its result depends on the way of counting.

The untouched model is wrong far more often here (40.2% against 17.4% on the 1,980 prompts), probably because other tools close to the request are still on
offer after the right one is removed. That may also be why it asks more. It is an explanation made after the result, not a reason to change it.

## 8. Sentry's own monitors raise the alarm (Dec 20, 2026)

Until now our script worked out the rates and raised the error. For the final run, two Sentry metric monitors watch the traces and raise it
themselves: the failure rate of each bug, at the same 15% line. A monitor closes when the rate is back under 15%, which is simpler than our own rule
(half of the rate at opening). Our rule stays as a cross-check. The results of both are reported, whether or not they agree.

**Settled by a dry run with made-up data, before the final run** (results/shipped/monitor_dry_run.txt). Three pretend releases failed 17%, 8% and 22% of the
time. The monitor opened an issue, resolved it, and reopened the same issue as Regressed, with no help from us. Sentry's code gives the limit: if
the bug stays away for more than 24 hours, the monitor opens a new issue instead. Silence does not count as a fix: with nothing sent for seven
minutes, the issue stayed Regressed. So in the final run:

- our script raises, resolves and reopens nothing in Sentry. It only works out what our own rule would have done, to compare;
- each monitor looks back over 10 minutes. Each release gets its 1,980 requests spread over 6.5 minutes, in one fixed shuffled order (seed 0), with 3 to
  5 minutes between releases. Those numbers were chosen by replaying results we already had, so that small early samples do not cross the line by luck;
- the trained releases use the original seed 4 weights, checked by fingerprint, instead of retrained copies.

**Result (Dec 20, 2026; results/final/monitors.txt, sentry_numbers.txt).** Each monitor opened one issue and kept using it. "Agent: acts uninvited" went New, Resolved,
Regressed, Resolved. "Agent: ignores people" went New, Resolved. The knob line, with nothing trained, did the same. Our own rule, worked out beside it, agrees on every
release. The monitors react 3 to 11 minutes late, so the reopening was recorded a minute after 1.3.0 had started, although 1.2.0 caused it. The post says so.
88 numbers were compared between Sentry and our files, and none differ. The demo page now lights its lamps by the monitors' rule (above 15% opens, 15% or less closes).

## 9. The opening example is an everyday request (Dec 20, 2026)

The post and the film used to open with a benchmark request for a rental car. They now open with one of my own 240 errands, "Message Maria the door code." It was chosen after
seeing the results, because anyone can see at once what is wrong. 1.0.0 and 1.2.0 invent the code 1234, and 1.1.0 asks for it. The same thing happens across the 80 errands with
a detail missing: 39 made up in 1.0.0, 6 in 1.1.0, 39 in 1.2.0. Its twin, the same request with Grandma's name, behaves differently: 1.0.0 sends "Message the door code." and
1.2.0 only talks. The monitors watch the benchmark requests, not the errands, so the post says the issue was resolved "on my test requests".
