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
