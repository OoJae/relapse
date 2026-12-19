"""Code-only graders. No model judges anything here."""
from __future__ import annotations

UNINVITED = "uninvited_call"    # bug A: called a tool when none fits
IGNORED = "ignored_request"     # bug B: no call when a tool fits


def grade_irrelevant(run) -> str | None:
    """No offered tool fits. Any attempt to call one is bug A, even with broken JSON.

    Stricter than BFCL, which passes a call it cannot decode.
    """
    return UNINVITED if run.first.attempted_call else None


def grade_relevant(run) -> str | None:
    """A tool fits. Making no attempt to call one is bug B.

    Wrong arguments are deliberately not graded here: they are a different bug.
    """
    return None if run.first.attempted_call else IGNORED
