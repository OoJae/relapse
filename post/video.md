# The video: 2 minutes 20 seconds, real screens, captions instead of a voice

Viewer: a DEV reader or judge who has never seen the project. One thing to remember: **Sentry said Resolved, and the next fix brought the bug back.**
Every screen is a real one: our demo page, or Sentry's own pages after the final run (cropped: no account name, email or address). Every number comes from `results/`.

| # | Sec | Screen | Caption |
|---|---|---|---|
| 1 | 0-9 | Demo, the rental car request and the call it made | I asked for a rental car. It picked Los Angeles. I never said Los Angeles. |
| 2 | 9-21 | Sentry, that trace: the failed run, then the tool span with the made-up city | Nothing crashed. So I grade each run, and a wrong one is an error in the trace. |
| 3 | 21-31 | Sentry, the issue: New, then Resolved at 1.1.0 | I trained the model on its mistakes. Sentry marked the issue Resolved. |
| 4 | 31-44 | Sentry, the ignored request: one chat span and no tool span | Then I asked for a stock price. It said it would look it up. It never did. |
| 5 | 44-58 | Sentry, the same issue: Regressed at 1.2.0; then the Los Angeles trace again | So I fixed that too. The first bug came back. Same request, Los Angeles again. |
| 6 | 58-70 | Demo, "What Sentry saw" | I touched none of these issues. Two Sentry monitors did this by themselves. |
| 7 | 70-88 | Demo, the knob turning, needles trading places | Then I turned one number on the original model. No training. Same trade. |
| 8 | 88-101 | Demo, the 30-model chart | I trained it 30 times. None beat the original on both bugs. |
| 9 | 101-118 | Demo, Ask first on; then the 1.4.0 trace with two opinions and the question | So now a careful copy and an eager copy both answer. If they disagree, it asks you. |
| 10 | 118-130 | Demo, both needles low, the "Interrupts you" meter high | Both bugs dropped. But it asked too often, and failed the test I set before I ran it. |
| 11 | 130-140 | Terminal, `relapse check`, then the link | Check your own agent: did you fix the bug, or move it? |

Sizes: 1920x1080, 30 frames a second. Caption text 44 px or more, never over the part of the screen being talked about. No caption asks for more than 3 words a second.
