import json

import pytest

from evals import dose
from evals.harvest import pool


def arm(a: float, b: float, spread: float = 0.03) -> dict:
    return {k: {"rate": r, "ci95": [r - spread, r + spread]} for k, r in (("A", a), ("B", b))}


BASE = arm(0.18, 0.05)


def test_first_fix_takes_the_smallest_dose_that_surely_halves_the_bug():
    tried = {1: arm(0.17, 0.05), 2: arm(0.08, 0.06), 3: arm(0.05, 0.30), 4: arm(0.0, 0.9)}
    assert dose.choose("first", BASE, BASE, tried) == 3          # step 2 is under half, but not surely


def test_the_other_bug_never_sways_the_choice():
    tried = {3: arm(0.05, 0.30), 4: arm(0.01, 0.06)}
    swapped = {3: arm(0.05, 0.99), 4: arm(0.01, 0.0)}
    assert dose.choose("first", BASE, BASE, tried) == dose.choose("first", BASE, BASE, swapped) == 3
    before = arm(0.04, 0.45)
    assert dose.choose("second", BASE, before, {2: arm(0.0, 0.2), 6: arm(0.9, 0.2)}) \
        == dose.choose("second", BASE, before, {2: arm(0.9, 0.2), 6: arm(0.0, 0.2)}) == 2


def test_second_fix_must_undo_half_of_the_rise():
    before = arm(0.04, 0.45)
    assert dose.limit("second", BASE, before) == pytest.approx(0.25)
    assert dose.choose("second", BASE, before, {1: arm(0.04, 0.24), 2: arm(0.05, 0.2)}) == 2


def test_no_dose_works():
    assert dose.choose("first", BASE, BASE, {1: arm(0.18, 0.05)}) is None


def test_spare_prompts_are_in_no_training_set():
    spare = {r["id"] for r in pool("AB", "unseen")}
    assert len(spare) == 600 and not spare & {r["id"] for r in pool("AB", "train")}


def test_reads_the_files_the_runner_writes(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(dose, "FOLDER", tmp_path)
    monkeypatch.setattr("sys.argv", ["dose", "first"])

    def write(name, a, b):
        rows = [{"bug": bug, "split": "spare", "failure": "x" if i < n else None, "malformed": 0, "capped": False,
                 "output_tokens": 1} for bug, n in (("A", a), ("B", b)) for i in range(300)]
        (tmp_path / f"{name}__seed99__spare.jsonl").write_text("\n".join(map(json.dumps, rows)))
    write("1.0.0__base", 54, 15)
    for step in dose.STEPS[:-1]:
        write(f"1.1.0__fix_a_step{step}", max(0, 54 - 9 * step), 20)
    with pytest.raises(SystemExit, match="57"):
        dose.main()
    write("1.1.0__fix_a_step57", 0, 299)
    dose.main()
    assert capsys.readouterr().out.splitlines()[-1] == "6"
