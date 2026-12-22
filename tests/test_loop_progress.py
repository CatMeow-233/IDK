from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest
from cbmc_support import FIX, make_cbmc_project
from cbmc_words_support import run_tool

from leanc.backends.cbmc import run_cbmc
from leanc.backends.counterexample.loop_progress import repeated_iterations
from leanc.foundation.models import StageResult, VerificationResult
from leanc.foundation.status import Outcome, Status
from leanc.pipeline.repair_loop import STALLED_LOOP_NOTE, repair_loop
from leanc.specs.loader import load_spec
from leanc.toolchain.tools import find_cbmc

LOOPS = "loops_with_and_without_progress.c"
UNWIND = 5
CHANGED_NOTHING = "changed nothing"
LOOP_UNWIND_SPEC = Path(__file__).resolve().parent.parent / "examples" / "loop_unwind" / "spec.yaml"
LOOP_LINE = {"file": "src/a.c", "function": "f", "line": "3"}


@pytest.fixture(scope="module")
def failed_loops(tmp_path_factory) -> dict[str, dict]:
    if find_cbmc() is None:
        pytest.skip("cbmc not installed")
    work = tmp_path_factory.mktemp("loops")
    shutil.copyfile(FIX / "src" / LOOPS, work / LOOPS)
    bounds = ["--unwind", str(UNWIND), "--unwinding-assertions", "--no-self-loops-to-assumptions"]
    shown = run_tool([find_cbmc(), LOOPS, *bounds, "--trace", "--json-ui"], work)
    results = next(entry["result"] for entry in json.loads(shown.stdout) if "result" in entry)
    return {
        result["property"].partition(".")[0]: result
        for result in results
        if ".unwind." in result["property"] and result["status"] == "FAILURE"
    }


@pytest.mark.parametrize("name", ["stuck_while", "stuck_do", "stuck_for", "stuck_call", "stuck_empty"])
def test_a_loop_that_writes_the_same_values_again_is_counted(failed_loops, name):
    assert UNWIND - 3 <= repeated_iterations(failed_loops[name]) < UNWIND


@pytest.mark.parametrize(
    "name",
    ["moving_while", "moving_static", "moving_shadowed", "moving_through_memmove", "toggling", "fresh_input"],
)
def test_a_loop_that_changes_something_or_reads_new_input_is_not_counted(failed_loops, name):
    assert repeated_iterations(failed_loops[name]) == 0


def _write(value: object, name: str = "x") -> dict:
    return {"stepType": "assignment", "lhs": name, "value": value, "sourceLocation": LOOP_LINE}


def _result(*iterations: list[dict], before: tuple[dict, ...] = ()) -> dict:
    head = {"stepType": "loop-head", "sourceLocation": LOOP_LINE}
    steps = [step for iteration in iterations for step in (head, *iteration)]
    failure = {"stepType": "failure", "property": "f.unwind.0", "sourceLocation": LOOP_LINE}
    return {"property": "f.unwind.0", "sourceLocation": LOOP_LINE, "trace": [*before, *steps, failure]}


def test_only_the_last_iterations_of_the_failing_call_count():
    one, two = [_write({"data": "1"})], [_write({"data": "2"})]
    call = {"stepType": "function-call", "function": {"identifier": "f"}}
    earlier_call = tuple(_result(one, one, one)["trace"][:-1])
    assert repeated_iterations(_result(two, one, one, one)) == 2
    assert repeated_iterations(_result(one, one, two)) == 0
    assert repeated_iterations(_result(one)) == 0
    assert repeated_iterations(_result(one, before=(call, *earlier_call, call))) == 0


def test_a_value_the_trace_does_not_show_is_never_called_unchanged():
    hidden = [_write({"elements": [{"index": 0, "value": {"name": "unknown"}}]})]
    assert repeated_iterations(_result(hidden, hidden, hidden)) == 0
    assert repeated_iterations({}) == repeated_iterations(None) == repeated_iterations({"trace": [1, "x"]}) == 0


def test_the_gate_points_at_the_code_and_keeps_its_verdict(tmp_path, needs_cbmc):
    ctx = make_cbmc_project(
        tmp_path, src="count_zeros_spin_local", harness="count_zeros_harness", function="count_zeros", unwind=10
    )
    result = run_cbmc(ctx)
    assert result.outcome is Outcome.INCONCLUSIVE and result.status is Status.UNKNOWN
    (failure,) = result.failures
    assert failure.kind == "unwind" and CHANGED_NOTHING not in failure.description
    assert CHANGED_NOTHING in failure.explanation and "re-approved spec" in failure.explanation
    assert CHANGED_NOTHING in result.summary and "bound 10 is insufficient" in result.summary
    assert result.details["unwind_failures"][0]["repeated_iterations"] >= 2


def test_a_loop_of_the_harness_gets_the_bound_message_only(tmp_path, needs_cbmc):
    ctx = make_cbmc_project(
        tmp_path, src="count_zeros", harness="count_zeros_spin_harness", function="count_zeros", unwind=10
    )
    result = run_cbmc(ctx)
    assert result.details["unwind_failures"][0]["property"] == "main.unwind.0", result.summary
    assert CHANGED_NOTHING not in result.summary + result.failures[0].explanation


@pytest.mark.parametrize("repeated,noted", [(0, False), (3, True)])
def test_repair_does_not_start_and_names_the_loop_that_changed_nothing(tmp_path, repeated, noted):
    unwind_failure = {"property": "f.unwind.0", "repeated_iterations": repeated}
    stage = StageResult(stage="cbmc", outcome=Outcome.INCONCLUSIVE, details={"unwind_failures": [unwind_failure]})
    initial = VerificationResult(run_id="r", status=Status.UNKNOWN, stages=[stage])
    spec = load_spec(LOOP_UNWIND_SPEC)
    outcome = repair_loop(LOOP_UNWIND_SPEC, spec, LOOP_UNWIND_SPEC.parent, None, initial, run_dir=tmp_path)
    assert outcome.status is Status.UNKNOWN and outcome.rounds == []
    assert (STALLED_LOOP_NOTE in outcome.message) is noted and "is not repairable" in outcome.message
