"""Step 2 of the plan: how does a Sentry monitor behave when a bug goes away and comes back? Made-up runs, no model.

    python -m sentry_ops.dry_run

Needs a monitor whose name starts with "Dry run", made in Sentry's own page (our access token can read monitors, not make them).
Sends three pretend releases, 17%, 8% and 22% failing, into the sweep project under the environment "dryrun", and writes down
every minute what Sentry says. Then it sends nothing for a while: does silence count as fixed?
"""
from __future__ import annotations

import itertools
import os
import time

import sentry_sdk

from agent import telemetry as t
from evals.graders import UNINVITED
from sentry_ops.check_live import ROOT, load_env
from sentry_ops.client import Sentry
from sentry_ops.monitors import Monitors

PHASES = [("1.0.0", 17), ("1.1.0", 8), ("1.2.0", 22), ("silence", None)]     # release, failures in every 100 runs
MINUTES, EVERY = 8, 0.5


def pretend(fails: bool) -> None:
    with sentry_sdk.isolation_scope():
        sentry_sdk.new_trace()
        with t.agent_span({"task.bug": "A", "task.id": "dryrun"}) as root:
            if fails:
                t.fail(root, UNINVITED, "made up, for the dry run")


def main() -> None:
    load_env()
    client, dsn, log = Sentry(), os.environ["SENTRY_DSN_SWEEP"], []
    monitors = Monitors(client)
    names = [n for n in monitors.all() if n.startswith("Dry run")]
    if not names:
        raise SystemExit("make the monitor first")

    def say(line: str) -> None:
        log.append(f"{time.strftime('%H:%M:%S')}  {line}")
        print(log[-1], flush=True)
        (ROOT / "results/shipped/monitor_dry_run.txt").write_text("\n".join(log) + "\n")

    for release, bad in PHASES:
        t.init(f"dryrun@{release}", "dryrun", dsn=dsn)
        say(f"release {release}: {bad}% of runs fail" if bad else "nothing sent from here on")
        # Spread the failures evenly, so every window sees the same rate.
        fails, end, said = itertools.cycle([(i * (bad or 0)) % 100 < (bad or 0) for i in range(100)]), time.time() + 60 * MINUTES, 0.0
        while time.time() < end:
            if bad:
                pretend(next(fails))
            time.sleep(EVERY)
            if time.time() - said > 60:
                said = time.time()
                found = monitors.all()
                for name in names:
                    g = found[name]["latestGroup"]
                    say(f"  {name}: " + (f"{g['shortId']} {g['status']}/{g['substatus']}" if g else "quiet"))
        sentry_sdk.flush(timeout=30)


if __name__ == "__main__":
    main()
