# Notes for the post

Findings worth using, with what still has to be checked before they are quoted.

- **The release that says it is doing it.** After the 2-step first fix (seed 99), about two thirds of ignored
  requests get an answer like "Sure! Let me check that for you." and no tool call (68% of 1,372 on the training
  pool, 67% of 125 on the spare prompts; 18% of 44 for the base model on the held-out test, which is a different
  set of prompts). The text looks healthy. Only the missing `execute_tool` span shows nothing happened.
  *To do:* this is a keyword count. Hand-check a sample, and recount on the held-out test from the pilot.
- **Dose.** 32 corrected failures (2 steps) took bug A from 20.3% to 1.7% on spare prompts, and bug B from 7.7%
  to 41.7%. The 57-step first attempt refused 98-99% of real requests on the held-out test.
