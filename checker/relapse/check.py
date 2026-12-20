"""Did a fix make an agent better, or only change how willing it is to use its tools?

An agent with tools can be wrong in two ways: it acts when nobody asked, or it ignores someone who did. Making it less willing to act
always trades the second mistake for the first, and no skill is needed for that: one number does it. So a fix is compared with the OLD
version made more or less willing (the knob), at the same number of tool calls. If the mistakes are the same, the fix was the knob.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from math import comb, sqrt

MARGIN = 1.5        # points of accuracy; a smaller difference from the knob counts as the same
WIDE = 0.05         # knob settings further apart than this share of the cases are too coarse to compare with ...
NEAR = 0.01         # ... unless one of them makes almost exactly as many calls as the new version
SURE = 0.05         # a change in one kind of mistake is real below this p-value

REAL, KNOB, WORSE, THIN = "real gain", "only moved the knob", "worse", "not enough data"
TRADE, SAME = "a trade, cause unknown", "nothing changed"
UNINVITED, IGNORED = "acts uninvited", "ignores requests"


@dataclass(frozen=True)
class Case:
    """One test request: did it need a tool, and did the agent go for one?"""
    needed: bool
    acted: bool

    @property
    def wrong(self) -> bool:
        return self.needed != self.acted


Runs = dict[str, Case]


@dataclass
class Change:
    """One kind of mistake, before and after, in percent of the requests that can show it."""
    cases: int
    before: float
    after: float
    p: float
    margin: float       # 95% margin of error of the change, in points

    @property
    def direction(self) -> str:
        return "same" if self.p >= SURE else "up" if self.after > self.before else "down"


@dataclass
class Report:
    verdict: str
    why: str
    cases: int
    mistakes: dict[str, Change]
    total: tuple[int, int]                  # all mistakes, before and after
    calls: tuple[int, int]                  # requests where the agent went for a tool, before and after
    knob: dict | None = None                # what the old version does at the new version's number of calls
    cost: list[str] = field(default_factory=list)     # the mistakes that clearly went up

    @property
    def safe(self) -> bool:
        """Fit to ship as far as this can tell: nothing got clearly worse and the answer is clear."""
        return not self.cost and self.verdict in (REAL, SAME)

    def as_dict(self) -> dict:
        out = asdict(self) | {"safe": self.safe}
        for name, change in self.mistakes.items():
            out["mistakes"][name]["direction"] = change.direction
        return out


def exact(b: int, c: int) -> float:
    """Two-sided exact test on the requests where only one of the two versions was wrong."""
    n, k = b + c, min(b, c)
    return min(1.0, 2 * sum(comb(n, i) for i in range(k + 1)) / 2 ** n) if n else 1.0


def wobble(square_sum: float, total: float, n: int) -> float:
    """95% margin of error, in points, of a mean over n paired differences. One extra disagreement is assumed, so that a handful of
    identical answers never looks like certainty."""
    return 196 * sqrt(max(square_sum + 1 - total * total / n, 0)) / n


def change(before: Runs, after: Runs, needed: bool) -> Change:
    ids = [i for i, c in before.items() if c.needed == needed]
    if not ids:
        return Change(0, 0.0, 0.0, 1.0, float("inf"))
    fixed = sum(before[i].wrong and not after[i].wrong for i in ids)
    broke = sum(after[i].wrong and not before[i].wrong for i in ids)
    share = lambda runs: 100 * sum(runs[i].wrong for i in ids) / len(ids)
    return Change(len(ids), share(before), share(after), exact(fixed, broke), wobble(fixed + broke, broke - fixed, len(ids)))


def calls(runs: Runs) -> int:
    return sum(c.acted for c in runs.values())


def wrongs(runs: Runs) -> int:
    return sum(c.wrong for c in runs.values())


def at_same_calls(after: Runs, knob: dict[str, Runs]) -> dict:
    """The two knob settings on either side of the new version, and what lies between them."""
    n, made = len(after), calls(after)
    line = sorted((calls(runs), wrongs(runs), name) for name, runs in knob.items())
    target = min(max(made, line[0][0]), line[-1][0])        # a hair past the last setting: compare with that setting
    if abs(made - target) > NEAR * n:
        return {"outside": "more" if made > target else "less", "calls": made}
    for (c0, m0, a), (c1, m1, b) in zip(line, line[1:] or line):
        if c0 <= target <= c1:
            t = 0.0 if c1 == c0 else (target - c0) / (c1 - c0)
            gaps = [(1 - t) * knob[a][i].wrong + t * knob[b][i].wrong - after[i].wrong for i in after]
            return {"between": [a, b], "calls": target, "mistakes": m0 + t * (m1 - m0), "gain": 100 * sum(gaps) / n,
                    "margin": wobble(sum(g * g for g in gaps), sum(gaps), n),
                    "too_coarse": c1 - c0 > WIDE * n and min(target - c0, c1 - target) > NEAR * n}
    raise AssertionError("unreachable: the target lies between the first and the last setting")


def check(before: Runs, after: Runs, knob: dict[str, Runs] | None = None, margin: float = MARGIN) -> Report:
    """`knob` maps a name to the OLD version's results at one setting of its willingness to act. Every run must cover the same cases."""
    for name, runs in {"after": after, **(knob or {})}.items():
        if runs.keys() != before.keys():
            raise ValueError(f"{name!r} and 'before' cover different cases ({len(runs.keys() ^ before.keys())} are in only one of them)")
        if wrongly := [i for i in runs if runs[i].needed != before[i].needed]:
            raise ValueError(f"{name!r} and 'before' disagree on whether {wrongly[0]!r} needs a tool")
    both = {UNINVITED: change(before, after, False), IGNORED: change(before, after, True)}
    way = {name: c.direction for name, c in both.items()}
    up, down = ([k for k, d in way.items() if d == x] for x in ("up", "down"))
    report = Report("", "", len(before), both, (wrongs(before), wrongs(after)), (calls(before), calls(after)), cost=up)

    def say(verdict: str, why: str) -> Report:
        report.verdict, report.why = verdict, why
        return report
    if missing := [k for k, c in both.items() if not c.cases]:
        return say(THIN, f"No test case can show the mistake {missing[0]!r}. Without both kinds, a fix cannot be told from a trade.")

    if knob:
        report.knob = k = at_same_calls(after, {**knob, **({} if calls(before) in map(calls, knob.values()) else {"before": before})})
        if "outside" in k:
            return say(THIN, f"The new version uses tools {'more' if k['outside'] == 'more' else 'less'} often than any knob setting. "
                             f"Run the old version with the knob turned further {'up' if k['outside'] == 'more' else 'down'}.")
        if k["too_coarse"]:
            return say(THIN, f"The knob settings on either side ({' and '.join(k['between'])}) are too far apart. Run one between them.")
        if k["margin"] > margin:
            need = round(len(before) * (k["margin"] / margin) ** 2, -1)
            return say(THIN, f"The margin of error is {k['margin']:.1f} points and has to be under {margin:g}. About {need:,.0f} cases would do.")
        compared = (f"At the same number of tool calls ({k['calls']:,}), the old version makes {k['mistakes']:,.0f} mistakes "
                    f"and the new one {wrongs(after):,}")
        if k["gain"] > margin:
            return say(REAL, f"{compared}: {k['gain']:.1f} points better than turning the knob.")
        if k["gain"] < -margin:
            return say(WORSE, f"{compared}: {-k['gain']:.1f} points worse than turning the knob.")
        if not up and not down:
            return say(SAME, f"{compared}, and neither mistake clearly changed.")
        return say(KNOB, f"{compared}. The fix made the agent {'more' if calls(after) > calls(before) else 'less'} willing to use tools, "
                         "and taught it nothing this test can see.")

    if len(down) == 2:
        return say(REAL, "Both mistakes fell. Turning the knob lowers one only by raising the other, so this is more than the knob.")
    if len(up) == 2:
        return say(WORSE, "Both mistakes rose.")
    if up or down:
        moved = (up or down)[0]
        c = both[IGNORED if moved == UNINVITED else UNINVITED]
        hidden = c.margin + (c.before - c.after if up else c.after - c.before)      # how far the other may have gone the other way
        if up and not down and hidden <= margin and both[moved].after - both[moved].before > margin:
            return say(WORSE, f"One mistake rose ({moved}) and the other did not fall by more than {margin:g} points.")
        rest = "the other rose" if up and down else f"the other may have {'fallen' if up else 'risen'}, by up to {hidden:.1f} points"
        return say(TRADE, f"One mistake {'fell' if down else 'rose'} and {rest}. Turning the knob does that too. To find out which it is, "
                          "run the old version at a few knob settings and pass them with --knob.")
    widest = max(both.values(), key=lambda c: c.margin)
    if widest.margin > margin:
        need = max(round(c.cases * (c.margin / margin) ** 2, -1) for c in both.values())
        return say(THIN, f"Neither mistake clearly changed, but the margin of error is {widest.margin:.1f} points. About {need:,.0f} cases of "
                         f"each kind would bring it under {margin:g}.")
    return say(SAME, "Neither mistake clearly changed, and there are enough cases to have seen it.")
