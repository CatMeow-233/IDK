from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pytest
from contracted_loops_support import HARNESS, function, prepared

from leanc.backends.cbmc.argv import SLICE_FORMULA
from leanc.backends.cbmc.execution import cbmc_limits
from leanc.backends.counterexample.trace import steps_of
from leanc.backends.inductive import run_inductive
from leanc.backends.inductive import bounded_look
from leanc.backends.inductive.bounded_look import (
    LOOK_LABEL, LOOK_S, REFUTED, WITH_EVERY_INPUT, BoundedLook, look_without_contracts, shown_refutations,
)
from leanc.backends.inductive.steps import StepRun, ToolSteps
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


def _look(monkeypatch, with_every_input: dict | None = None, **answer) -> tuple[BoundedLook, dict[str, bool]]:
    done: dict[str, bool] = {}

    def run(tool: str, label: str, argv: list[str], *, dump_limits: Limits) -> StepRun:
        assert dump_limits.timeout_s == LOOK_S and label not in done
        done[label] = SLICE_FORMULA in argv
        given = answer if label == LOOK_LABEL or with_every_input is None else with_every_input
        ended = {"argv": [], "cwd": "", "exit_code": 10, "signal": None, "timed_out": False, "output_truncated": False, "duration_s": 0.0, "stdout": "", "stderr": ""}
        return StepRun(label, ProcResult(**{**ended, **given}))

    monkeypatch.setattr(bounded_look, "_argv", lambda *given: [])
    return look_without_contracts(SimpleNamespace(limits=Limits(timeout_s=600), run=run), Path("program.goto"), 4), done


@pytest.mark.parametrize("name", NO_ANSWERS)
def test_no_answer_of_the_run_without_the_contracts_changes_nothing(monkeypatch, name):
    look, done = _look(monkeypatch, **NO_ANSWERS[name])
    assert look.refuted == () and done == {LOOK_LABEL: True}


def test_a_stopped_run_is_told_in_the_details(monkeypatch):
    assert _look(monkeypatch, **NO_ANSWERS["stopped after its time"])[0].ended == "stopped after 10 s of CPU time"


def _refuted(*inputs: str) -> dict:
    return {"stdout": json.dumps([{"result": [{**VIOLATED, "trace": [name]} for name in inputs]}])}


def test_a_violated_check_of_the_run_without_the_contracts_is_told(monkeypatch):
    look, _ = _look(monkeypatch, **_refuted("n", "n", "n"))
    assert len(look.refuted) == 3
    assert shown_refutations(look.refuted, 4) == REFUTED.format(unwind=4) + "assertion c == n; assertion c == n (+1 more)"


def test_a_violated_check_is_found_a_second_time_with_every_input_for_the_native_replay(monkeypatch):
    look, done = _look(monkeypatch, _refuted("every input"), **_refuted("n"))
    assert [found["trace"] for found in look.refuted] == [["every input"]] and done == {LOOK_LABEL: True, WITH_EVERY_INPUT: False}


@pytest.mark.parametrize("name", NO_ANSWERS)
def test_a_violated_check_counts_without_every_input_too(monkeypatch, name):
    look, _ = _look(monkeypatch, NO_ANSWERS[name], **_refuted("n"))
    assert [found["trace"] for found in look.refuted] == [["n"]]


COUNTED = function("    int s = 0;\n    for (int i = 0; i < n; i++) {\n        s += a[i] < x;\n    }\n    return s;")
LOOP = ("for (int i = 0;", ["0 <= i", "i <= n", "0 <= s", "s <= i"], ["i", "s"], "n - i")


@pytest.mark.usefixtures("needs_cbmc", "needs_clang")
@pytest.mark.parametrize("claim, is_refuted", [("c <= n", False), ("c < 3", True)])
def test_cbmc_refutes_a_wrong_claim_without_the_contracts_and_shows_every_input(tmp_path, claim, is_refuted):
    ctx = prepared(tmp_path, COUNTED, [LOOP], claim, harness=HARNESS.replace("    int c =", "    int spare = nondet_int();\n    int c ="))
    run_inductive(ctx)
    [program], steps = ctx.build_dir.glob("inductive/verify/program.goto"), ToolSteps.start(ctx, cbmc_limits(ctx))
    look = look_without_contracts(steps, program, 6)
    assert [found["description"] for found in look.refuted] == [f"assertion {claim}"] * is_refuted, look.ended
    assert list(steps.argv) == [LOOK_LABEL, WITH_EVERY_INPUT][: 1 + is_refuted]
    if is_refuted:
        sliced = bounded_look._look(steps, LOOK_LABEL, [*steps.argv[WITH_EVERY_INPUT], SLICE_FORMULA])
        shown = [{step.get("lhs") for step in steps_of(found.refuted[0]["trace"])} for found in (sliced, look)]
        assert [("c" in names, "spare" in names) for names in shown] == [(True, False), (True, True)]
