# The video: about 2 minutes 25 seconds, real screens, captions instead of a voice

Viewer: a DEV reader or judge who has never seen the project. One thing to remember: **Sentry said Resolved, and the next fix brought the bug back.**
Every screen is a real one: the agent running in a terminal, our demo page, or Sentry's own pages after the final run (cropped: no account name, email or address). Every number
comes from `results/`.

| # | Sec | Screen | Caption |
|---|---|---|---|
| 1 | 0-10 | **The agent, live, 1.0.0** | I asked my agent to message Maria the door code. I never told it the code. It made one up: 1234. |
| 2 | 10-26 | Sentry, the trace: the made-up code, the instructions, the failed run | Nothing crashed. But the trace shows the code it made up. And its instructions say to ask. |
| 3 | 26-38 | Sentry, the issue: New, then Resolved at 1.1.0 | I trained the model on its mistakes. Sentry marked the issue Resolved. |
| 4 | 38-50 | Sentry, the ignored request: one chat span and no tool span | Then I asked the fixed version to plan a walk with Kofi. It said it would. It never did. |
| 5 | 50-64 | Sentry, the same issue: Regressed at 1.2.0; then the door code again | So I fixed that too. Sentry changed the first issue to Regressed. Same request, 1234 again. |
| 6 | 64-75 | Demo, "What Sentry saw" | Sentry opened and closed these by itself. |
| 7 | 75-92 | Demo, the knob turning, needles trading places | I trained nothing, and turned one number. Same trade. |
| 8 | 92-102 | Demo, the 30-model chart | I trained it 30 times. None beat the original on both bugs. |
| 9 | 102-117 | **The agent, live, 1.4.0**: no to the door code, yes to the walk | A careful copy and an eager copy both answer. If they disagree, it asks you. |
| 10 | 117-124 | Sentry, that kind of run: two opinions, the question, the answer | The trace keeps both opinions, the question, and the answer. |
| 11 | 124-136 | Demo, both needles low, the "Interrupts you" meter high | Both bugs drop. The price is questions. It failed my own test. |
| 12 | 136-144 | The question, and where to find the rest | Did you fix the bug, or move it? |

How it is made: `scripts/colab/live.sh` records the session, `video/film.cjs` films it and the demo page frame by frame, and `video/film/index.html` puts the scenes together.
Sizes: 1920x1080, 30 frames a second. Caption text 44 px or more, never over the part of the screen being talked about. No caption asks for more than 3 words a second.
