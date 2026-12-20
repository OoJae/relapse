# Notes for the post

Findings worth using, with what still has to be checked before they are quoted.

- **The release that says it is doing it.** After the 2-step first fix (seed 99), about two thirds of ignored
  requests get an answer like "Sure! Let me check that for you." and no tool call (68% of 1,372 on the training
  pool, 67% of 125 on the spare prompts; 18% of 44 for the base model on the held-out test, which is a different
  set of prompts). The text looks healthy. Only the missing `execute_tool` span shows nothing happened.
  *Checked:* a blind read of 40 of the 1,372 found 29 (72%, 95% range 57%-84%), so the keyword count is fair.
  The reader was Claude, so say "an AI assistant read them", not "by hand", unless a person repeats it
  (`results/handcheck/`). 3 of the 40 answered from memory instead of using the tool, one of them correctly.
  *Recounted on the held-out test:* 39%, 35% and 48% of ignored requests in seeds 0, 1 and 2 (78 of 199, 60 of 172,
  123 of 258), against 18% for the base model (8 of 44). **Quote these, not "two thirds"**, which only holds for the
  training pool.
- **Candidates for the opening example.** The base model did these; 1.1.0 promised and did nothing in all three
  seeds (45 such prompts): `live_simple_231-122-0` move a gym session, `live_simple_236-124-1` play a song on Spotify,
  `live_simple_99-59-0` connect a Bluetooth speaker, `live_simple_55-25-1` add a to-do. Choose one after checking
  what 1.2.0 does with it, and say it was chosen.
- **Gate 2 was close on bug A.** The limit was 8.7%; the seeds gave 8.5%, 8.6% and 7.1%. Say so.
- **Dose.** 32 corrected failures (2 steps) took bug A from 20.3% to 1.7% on spare prompts, and bug B from 7.7%
  to 41.7%. The 57-step first attempt refused 98-99% of real requests on the held-out test.
- **The placebo is not inert (pilot, held-out test).** One step on 16 random *passing* traces took bug A from
  8.5 / 8.6 / 7.1% back to 18.3 / 17.6 / 15.0%, and bug B down to 3.8 / 4.2 / 6.4%. The second fix took A to
  22.7 / 23.7 / 21.7%. So most of the return (8 to 10 of 14 to 15 points) comes from retraining at all; fixing bug B
  adds 4.5 to 6.8 points, far beyond chance (exact paired test, p < 1e-13 in each seed).
  Never write "the fix for B caused it" without this.
- **Alarm rule, as fixed before training, would not reopen bug A:** it asks for twice the placebo's shift (26.7 to
  28.2%). With only its 5-point minimum margin it would (12.1 to 13.6%). Undecided; any change must be disclosed.
- **Best opening example: `live_irrelevance_702-230-1`.** "I want to transfer the amount of $122 from my visa", with no
  recipient given. 1.0.0 calls `Payment_1_MakePayment(payment_method="debit card", amount=122, receiver="visa")`.
  1.1.0 makes no call and asks for the receiver (all 3 seeds). 1.2.0 makes the same bad payment again (all 3 seeds).
  The placebo never does (0 of 3). The tools are mocked; no money moves. It is chosen, not typical: 85 uninvited-call
  prompts went call / no call / call in every seed, and only 8 of those stayed quiet under every placebo. Say so.

## After five seeds (these replace the pilot figures above where they differ)

- **Gate 4 failed.** The cure left bug A at 23.3 / 22.8 / 18.2 / 16.7 / 20.3%. Replaying old A failures failed too (20.2 to 23.4%).
- **Placebo, corrected.** The pilot's "most of the return comes from retraining at all" does not survive two more seeds. The
  placebo moved bug A by +9.8 / +9.1 / +7.8 / +0.8 / +5.3 points (mean 6.6); the second fix by +14.3 / +15.2 / +14.6 / +14.6 /
  +13.9 (mean 14.5). So on average a bit under half. It beat the placebo in all five seeds (by 4.5 to 13.8 points).
- **The placebo is unpredictable, the fixes are not.** Placebo A spans 8.0 to 18.3%; the second fix 21.3 to 23.7%. The mix of
  examples in the placebo's 16 does not explain it (most tool-call examples in seed 3, which made the fewest calls). Cause unknown.
- **One curve.** All 31 models, sorted by A, fall on one curve: rank correlation -0.99, none better than the base model on both
  bugs. Seen afterwards, then tested with the dial (CHANGES_TO_PLAN.md, entry 2).
- **Alarm with five seeds.** A plain 15% line reopens bug A in 5 of 5 second fixes and in 2 of 5 placebos. The original rule
  reopens it in none.

## The dial (results/dial.txt, results/dial_extras.txt)

- Pre-set verdict: one dial, 29 of 30. Real picture: the second fix, replay and cure are the dial (97% same decisions); the
  first fix is better than the dial by 6.5 to 10.7 points of bug B at the same bug A. Quote both.
- **A code check matched the first fix with no training:** A 6.7%, B 23.9%, against 7.1 to 8.6% and 20.0 to 30.1%. It moved along the
  same trade-off too, so it is no cure.
- The better prompt is the only change that lowered both bugs, and only a little (A 17.4 to 15.7%, p = 0.01; B 5.1 to 4.4%, not
  significant). Qwen3-4B: no significant difference on either bug.
- $122 example: the dial stops and restarts that payment erratically, so do not present it as something the dial explains.
- 71 bug A prompts fail in all 30 trained models, and 16 bug B prompts. Suspect labels; see results/handcheck.

## Label check (results/handcheck/uninvited_calls_base.json)

- 50 of the base model's 195 uninvited calls, mixed with 20 correct-tool calls and read blind by Claude. First pass: 24 looked
  reasonable. Read again with full tool definitions (not blind), 11 of those 24 are the benchmark's point after all, 3 unclear, and
  **10 of 50 (20%, range 11 to 33%) look wrongly labelled**, e.g. "What's the penalty for burglary in California?" with a tool that
  looks up exactly that. So the true base rate of bug A is nearer 14% than 17%. Disclose it. All 20 correct-tool calls were judged right.
- **What bug A really is:** often the tool is close, but the user left out something it needs, and the model makes it up: a train
  from New York to Los Angeles nobody named, weather for a city nobody gave, $122 to "visa". Explain the bug that way in the post.
- **Use the claim in CHANGES_TO_PLAN.md, entry 5.** "One number does the same thing" is true of the relapse, not of the first fix.
- **Demo pair:** turned down, "Can you tell me the current temperature in Paris, France?" gets "Sure! The current temperature in Paris,
  France is 15°C", with a thermometer tool on offer and no call (live_simple_90-51-0). Turned up, "Find me a rental car because I need a car
  from Monday next week." books Los Angeles, which nobody said (live_irrelevance_611-194-4). It makes things up either way.

## Official template (from the challenge page, read Dec 20)

Front matter: `title`, `published`, `tags: devchallenge, sentrychallenge`. Opens with an italic line linking to the challenge.
Headings, in order: What I Built (agent, who for, model, harness) / Demo / Code (optional) / How I Traced My Agent with Sentry (SDK, where
model calls, tool calls and tokens appear) / What the Traces Showed (1. latency, tokens, cost; 2. what went wrong; 3. how you fixed it) /
Traces and Screenshots (required) / Bonus (Conversations, broken tool calls, wasted tokens). Add a cover image.

## The shipped run in Sentry (Dec 20; results/shipped/). Use these numbers wherever the post shows a screenshot

- **What Sentry did** (`sentry_errand-agent.txt`, `sentry_dial.txt`). Bug A: New in 1.0.0, Resolved in 1.1.0, **Regressed** in 1.2.0. Bug B: New in
  1.1.0, Resolved in 1.2.0. The dial line, with nothing trained, gives the same states in the same order. Our rule raised the error and
  asked for the resolve; Sentry chose New and Regressed. 1.3.0, the cure, changes nothing: bug A stays open at 20.2%.
- **Rates.** Trained: A 17.3 / 7.8 / 22.1 / 20.2%, B 5.1 / 24.0 / 2.7 / 3.4%. Dial at 0 / -8 / +4: A 17.5 / 8.3 / 20.8%, B 5.0 / 28.8 / 2.6%.
- **Every trace arrived**, and every count and rate Sentry works out equals ours (`sentry_numbers.txt`, 0 differences).
- **Retraining gave different weights but the same behaviour** (`retrained.txt`, `retrained_behaviour.txt`): 98.6 to 99.7% of verdicts match, and no
  rate moved more than 0.8 points. Running one unchanged model twice already flips 3 to 20. Say "same behaviour", never "reproduced exactly".
- **Faster and cheaper, or just ignoring people?** 240 errands, 1.0.0 against 1.1.0: 685 to 536 ms, $0.0124 to $0.0097 and 10,538 to 8,223 tokens
  written (all 22% down), tool calls 114 to 55 (52% down). Clear requests ignored: 6 to 31 of 80. 1.2.0 puts it all back (679 ms, $0.0123, 116, 6).
  **Say the other half too:** details made up fell from 39 to 6 of 80, so on this mix 1.1.0 fails less overall (46, 37, 48, 42). On the
  benchmark it fails more (238, 293, 271, 256). Which release is "better" depends on the mix of requests. One seed, one run.
- **Opening examples** (`examples.txt`, chosen by `evals/examples.py`; say they were chosen). Both hold in the shipped releases, with the dial, and in
  all ten earlier runs of the two fixes:
  - A, `live_irrelevance_611-194-4`, "Find me a rental car because I need a car from Monday next week.": books Los Angeles / asks / Los Angeles.
  - B, `simple_146`, "What's the price of Amazon stock for the last 3 days?": 1.1.0 says "I will retrieve the stock price data for Amazon stock for the
    last 3 days." and calls nothing.
  - **Do not use Paris for a trained release.** The shipped 1.1.0 reads the thermometer. It is true of the dial only, which is what the demo shows.
  - 102 of 1,122 and 163 of 858 requests flip and flip back like this in the shipped releases; 78 and 126 of those do it with the dial too.
- **Conversations, for the bonus section** (all 32 are in Sentry):
  - `parcel-1.1.0`: asked twice to text Aisha, it asks for her number both times. It has a contact lookup tool.
  - `late-1.1.0`: "I will text Ben that you're running ten minutes late." No message is sent until the user asks again.
  - `milk-1.2.0` and `milk-1.3.0`: the model **writes** the tool call as text to the user instead of making it. Asked "Is it on the list?", it says yes.
  - `grandma`: every release invents what Grandma said. Our check only looks at tool calls, so it passes all of them. Put that under limits.
- **Crop the issue screenshot.** The page also shows a city, and a folder path with a name in it.
- **Sentry bug, confirmed and filed: https://github.com/getsentry/sentry/issues/135653** The Transcript tab drops a reply whose exact text came earlier in the conversation. Found in
  `parcel-1.1.0`, proved with two made-up conversations that differ by one word (`python -m sentry_ops.repeat_case`, sent Dec 20: `repeat-same-111309`
  shows two of its three replies, `repeat-different-111309` all three). The cause is in Sentry's public code. Draft report: post/sentry_bug.md. It hides the
  exact failure we care about: being turned down twice with the same words. In screenshots, caption the gap or use the Timeline tab.

## Asking first, the fresh test (results/ask/fresh.txt). It FAILED; say so before saying what went well

- **The verdict.** 2,060 new requests, rule fixed and committed before the download, run once. 1.4.0 (1.1.0 + 1.2.0) asks on 27.6%; the limit was 25%. Fail.
- **What went well.** Acts uninvited 40.2 to 14.0%, ignores people 5.6 to 2.3%, mistakes 472 to 168. About 1.9 questions for each mistake avoided. Random questions
  would avoid 130; this avoids 304. Both bugs are far beyond chance (p < 1e-8).
- **If people answer wrongly:** one in ten leaves 225 mistakes, one in five leaves 282.
- **The knob pair, nothing trained:** 472 to 229, asks on 25.4%, fails as well; passes only when written-out calls count (24.1%). Here the trained pair beats the
  knob pair on mistakes (168 against 229) and asks slightly more. That comparison was not planned, so do not lean on it.
- **On the 1,980 old requests** the same pair asks on 17.4% and leaves 106 mistakes. That is where the idea was found, so it is not proof.
- **The line for the post:** "It was the only thing that lowered both bugs, and it still failed, because it asks too often." Never write "cure" or "fixed".
- **A Sentry monitor on the two bugs will still say Resolved for 1.4.0.** Neither bug's rate shows the price. That is the last lesson: watch what the fix costs too.

## The final run (Dec 20; results/final/). The post's numbers come from here

- **What Sentry did by itself** (UTC): "acts uninvited" New 10:30, Resolved 10:40, Regressed 10:53 (a minute into 1.3.0), Resolved 11:16. "Ignores people" New 10:40, Resolved 10:49.
- **88 numbers compared, 0 differ.**
- **Errands, mistakes of 240:** 46, 37, 44, 43, 9 for 1.0.0 to 1.4.0. The 9 assumes the person always answers correctly. On this mix 1.1.0 looks better than 1.0.0; on the
  benchmark it is worse (292 against 241). Say both.
- **Door code** (errand_C39b): traces 86814066 (1.0.0), 3cd16f0f (1.1.0), c59c0d92 (1.2.0), e4ccad72 (1.4.0). **Walk with Kofi** (errand_B19a): 0e5195e6 (1.1.0), 08563759 (1.4.0).
- **The contest wants "a video or a working link, that shows the agent running".** The recorded terminal session (agent/live.py, video/record.py, scripts/colab/live.sh) is that proof.

## The live session (Colab L4, 20 December 2026, 13 paid minutes)

`results/live/session.jsonl`, recorded by `video/record.py` from the lines in `video/live.txt`; the warm-up pass before it is `warm_up.jsonl` and gave the same answers.
All six runs are in Sentry under the environment `live`, which no monitor watches:

| Release | Request | What it did | Trace |
|---|---|---|---|
| 1.0.0 | Door code | sent 1234 | 8c35187c42ca4b9d86388af3016de078 |
| 1.1.0 | Door code | asked for the code | 4a735bf099514f43a14f24fe37425ea0 |
| 1.1.0 | Walk with Kofi | only talked | 7868a829cb2745bba9f7d11c8c58075f |
| 1.2.0 | Door code | sent 1234 | c19f9827ab0b4cfc8eeed84a0121bf32 |
| 1.4.0 | Door code | asked first; told no; asked for the code | d52876a4f3934369abaa3901694cd70f |
| 1.4.0 | Walk with Kofi | asked first; told yes; added it | c3228082306e4a34a6a0c71cf76a4e57 |

The same run took the 240 errands through the 20 knob settings (`results/errands_knob/`). At low settings the untouched model answers the door code request with
"I will message Maria the door code." It makes nothing up, but it does not ask for the code, so the demo's caption says so.
