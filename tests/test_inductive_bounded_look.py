from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from leanc.backends.inductive import bounded_look
from leanc.backends.inductive.bounded_look import LOOK_S, REFUTED, BoundedLook, look_without_contracts, shown_refutations
from leanc.backends.inductive.steps import StepRun
from leanc.foundation.runner import Limits, ProcResult
from leanc.rules.inserted_checks import KNOWN_OBJECT

VIOLATED = {"property": "main.assertion.1", "description": "assertion c == n", "status": "FAILURE"}
NO_ANSWERS = {
    "stopped after its time": {"exit_code": None, "timed_out": True},
    "no output": {"exit_code": 10, "stdout": ""},
    "no results": {"exit_code": 10, "stdout": "[]"},
    "an error": {"exit_code": 6, "stdout": json.dumps([{"result": [VIOLATED]}])},
    "every check holds": {"exit_code": 0, "stdout": json.dumps([{"result": [{**VIOLATED, "status": "SUCCESS"}]}])},
    "a check of what CBMC itself knows fails": {"exit_code": 10, "stdout": json.dumps([{"result": [VIOLATED, {**VIOLATED, "description": KNOWN_OBJECT}]}])},
    "nothing decided": {"exit_code": 10, "stdout": json.dumps([{"result": [{**VIOLATED, "status": "UNKNOWN"}]}])},
}


def _look(monkeypatch, **answer) -> BoundedLook:
    proc = ProcResult(**{"argv": [], "cwd": "", "exit_code": 10, "signal": None, "timed_out": False, "output_truncated": False, "duration_s": 0.0, "stdout": "", "stderr": "", **answer})
    steps = SimpleNamespace(limits=Limits(timeout_s=600), run=lambda tool, label, argv, *, dump_limits: StepRun(label, proc) if dump_limits.timeout_s == LOOK_S else None)
    monkeypatch.setattr(bounded_look, "_argv", lambda *given: [])
    return look_without_contracts(steps, Path("program.goto"), 4)


@pytest.mark.parametrize("name", NO_ANSWERS)
def test_no_answer_of_the_run_without_the_contracts_changes_nothing(monkeypatch, name):
    assert _look(monkeypatch, **NO_ANSWERS[name]).refuted == ()


def test_a_stopped_run_is_told_in_the_details(monkeypatch):
    assert _look(monkeypatch, **NO_ANSWERS["stopped after its time"]).ended == "stopped after 10 s of CPU time"


def test_a_violated_check_of_the_run_without_the_contracts_is_told(monkeypatch):
    refuted = _look(monkeypatch, stdout=json.dumps([{"result": [VIOLATED, VIOLATED, VIOLATED]}])).refuted
    assert refuted == (VIOLATED,) * 3
    assert shown_refutations(refuted, 4) == REFUTED.format(unwind=4) + "assertion c == n; assertion c == n (+1 more)"
