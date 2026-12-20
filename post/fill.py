"""Fill the numbers into the post. Every figure in post/draft.md is a {{slot}}, worked out here from results/, so none is typed by hand.

    python post/fill.py              writes post/post.md
    python post/fill.py --list       shows every slot and its value

Stops if a slot has no source, or if the draft holds a number with a % sign that is not a slot.
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
IMAGES = "https://raw.githubusercontent.com/OoJae/relapse/main/post/images/"
sys.path.insert(0, str(ROOT))

from evals import ask_first as ask, dial as D  # noqa: E402

FINAL, PRICE = ROOT / "results/final", 0.273       # dollars an hour for the L4, as in scripts/colab/final.sh
AGENT = {"1.0.0": "base", "1.1.0": "fix_a", "1.2.0": "naive_b", "1.3.0": "paired", "1.4.0": "ask"}
KNOB = {"1.0.0": "dial+0", "1.1.0": "dial-8", "1.2.0": "dial+4", "1.3.0": "dial_ask"}
TYPED = {"15%", "25%"}       # limits we chose, not results


def rows(path: Path) -> list[dict]:
    return [json.loads(x) for x in path.read_text().splitlines()]


def line(prefix: str, arms: dict[str, str]) -> dict[str, str]:
    out = {}
    for release, arm in arms.items():
        r, v = rows(FINAL / f"{release}__{arm}__seed4.jsonl"), release.replace(".", "")
        assert len(r) == 1980, (release, arm, len(r))
        for bug in "AB":
            mine = [x for x in r if x["bug"] == bug]
            out[f"{prefix}{bug}{v}"] = f"{100 * sum(x['failure'] is not None for x in mine) / len(mine):.1f}%"
        out[f"{prefix}wrong{v}"] = f"{sum(x['failure'] is not None for x in r):,}"
        asked = sum(x.get("decision") == "ask" for x in r)
        out[f"{prefix}asked{v}"], out[f"{prefix}asks{v}"] = f"{asked:,}", f"{100 * asked / len(r):.1f}%"
    return out


def errands() -> dict[str, str]:
    out, raw = {}, {}
    for release, arm in AGENT.items():
        r, v = rows(FINAL / f"{release}__{arm}__seed4__errands.jsonl"), release.replace(".", "")
        assert len(r) == 240, (release, len(r))
        ms, usd = 1000 * sum(x["seconds"] for x in r) / len(r), sum(x["seconds"] for x in r) * PRICE / 3600
        words, calls = sum(x["output_tokens"] for x in r), sum(len(x["all_calls"]) for x in r)
        raw[v] = {"ms": ms, "usd": usd, "words": words, "calls": calls}
        out |= {f"ms{v}": f"{ms:,.0f} ms", f"usd{v}": f"${usd:.4f}", f"words{v}": f"{words:,}", f"calls{v}": f"{calls}",
                f"ignored{v}": str(sum(x["failure"] == "ignored_request" for x in r)), f"guessed{v}": str(sum(x["failure"] == "guessed_detail" for x in r)),
                f"bad{v}": str(sum(x["failure"] is not None for x in r)), f"asked_errands{v}": str(sum(x.get("decision") == "ask" for x in r))}
    for v in ("110", "140"):
        for k in raw["100"]:
            out[f"{k}_change{v}"] = f"{abs(100 * (raw[v][k] / raw['100'][k] - 1)):.0f}%"
    return out


def fresh() -> dict[str, str]:
    path = lambda release, arm: ask.FRESH / f"{release}__{arm}__seed4__fresh.jsonl"  # noqa: E731
    base, cautious, eager = (ask.read(path(*k), False) for k in (("1.0.0", "base"), ("1.1.0", "fix_a"), ("1.2.0", "naive_b")))
    r = ask.judge(base, cautious, eager)
    return {"fresh_n": f"{r['n']:,}", "fresh_asks": f"{100 * r['asks']:.1f}%", "fresh_asked": f"{r['asked']:,}", "fresh_before": str(r["before"]),
            "fresh_after": str(r["after"]), "fresh_avoided": str(r["before"] - r["after"]), "fresh_chance": f"{r['chance']:.0f}",
            "fresh_per": f"{r['per_mistake']:.1f}", "fresh_wrong10": f"{r['wrong answers'][0.1]:.0f}", "fresh_wrong20": f"{r['wrong answers'][0.2]:.0f}",
            **{f"fresh_{b}{when}": f"{100 * r[b][k]:.1f}%" for b in "AB" for when, k in (("0", "before"), ("1", "after"))}}


def study() -> dict[str, str]:
    """The 30 trained models against the untouched one, and the second fixes against the knob."""
    bug, base = D.bugs(), D.decisions(D.RAW / "1.0.0__base__seed0.jsonl")
    share = lambda d, x: sum(c == (x == "A") for i, c in d.items() if bug[i] == x)  # noqa: E731
    dial = {D.setting(p): D.decisions(p) for p in D.DIAL.glob("1.0.0__dial*__seed0.jsonl")}
    both = total = same = 0
    back = []
    for arm, release in D.ARMS.items():
        for s in D.SEEDS:
            d = D.decisions(D.RAW / f"{release}__{arm}__seed{s}.jsonl")
            total += 1
            both += all(share(d, x) < share(base, x) for x in "AB")
            if arm in ("naive_b", "replay", "paired"):
                calls, wrong = D.score(d, bug)
                same += abs(D.gain(calls, wrong, [D.score(x, bug) for x in dial.values()])) <= D.MARGIN
                near = min(dial.values(), key=lambda x: abs(sum(x.values()) - calls))
                back.append(sum(d[i] == near[i] for i in d) / len(d))
    return {"models": str(total), "better_on_both": str(both), "relapses": str(len(back)), "relapses_on_knob": str(same),
            "same_decisions": f"{100 * sum(back) / len(back):.0f}%"}


def sentry() -> dict[str, str]:
    """When each monitor opened, closed and reopened its issue, read back from Sentry after the run."""
    out = {}
    for name, issues in json.loads((FINAL / "monitors.json").read_text()).items():
        who, what = name.split(": ")
        key = f"{who.lower()}_{'A' if what == 'acts uninvited' else 'B'}"
        out[f"{key}_issues"] = str(len(issues))
        for n, e in enumerate((e for i in issues for e in i["events"]), 1):
            out[f"{key}_{n}"] = f"{e['at'][11:16]} UTC"
            out[f"{key}_{n}_release"] = e["release"]
            out[f"{key}_{n}_what"] = {"first_seen": "New", "set_resolved": "Resolved", "set_regression": "Regressed"}.get(e["what"], e["what"])
    said = (FINAL / "sentry_numbers.txt").read_text().splitlines()
    same, differ = (sum(x.startswith(w) for x in said) for w in ("same", "DIFFERENT"))
    return out | {"compared": str(same + differ), "differ": str(differ)}


def main() -> None:
    slots = {**fresh(), **study()}
    if FINAL.exists() and (FINAL / "monitors.json").exists():
        slots |= line("", AGENT) | line("k", KNOB) | errands() | sentry()
    if "--list" in sys.argv:
        print("\n".join(f"{k:22} {v}" for k, v in sorted(slots.items())))
        return
    draft = (ROOT / "post/draft.md").read_text()
    missing = sorted({s for s in re.findall(r"\{\{(\w+)\}\}", draft) if s not in slots})
    typed = sorted(set(re.findall(r"(?<![\w.{])\d[\d.,]*%", re.sub(r"\{\{\w+\}\}", "", draft))) - TYPED)
    if missing or typed:
        raise SystemExit(f"no source for: {missing}\ntyped by hand: {typed}")
    text = re.sub(r"\{\{(\w+)\}\}", lambda m: slots[m[1]], draft)
    text = re.sub(r"(?<=\()images/|(?<=cover_image: )images/", IMAGES, text)  # DEV needs full addresses
    (ROOT / "post/post.md").write_text(text)
    body = re.sub(r"```.*?```", "", text, flags=re.S)
    print(f"post/post.md: {len(body.split()):,} words, {len(set(re.findall(r'{{(\w+)}}', draft)))} numbers filled in, TODO left: {text.count('TODO')}")


if __name__ == "__main__":
    main()
