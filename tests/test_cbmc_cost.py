from __future__ import annotations

import json

import pytest
from cbmc_support import make_cbmc_project, wall_clock_out_of_reach
from library_model_support import run_tool

from leanc.backends.cbmc import run_cbmc
from leanc.backends.cbmc.cost import BUILDING_THE_FORMULA, READING, SOLVING, UNWINDING, cost_figures, seconds_on_the_arrays, where_it_stopped
from leanc.backends.cbmc.execution import STOPPED_RUN_RULE
from leanc.backends.cbmc.output import CbmcOutput, interpret_output
from leanc.foundation.models import StageResult
from leanc.foundation.status import Outcome
from leanc.pipeline.reason_codes import stage_reason_codes
from leanc.pipeline.repair_progress import _reason_code_key
from leanc.toolchain.tools import find_cbmc

START = "Starting Bounded Model Checking"
FIRST_LOOP = "Unwinding loop main.0 iteration 3 file harness/h.c line 9 function main thread 0"
LAST_LOOP = "Not unwinding loop sum.0 iteration 40 file src/a b.c line 12 function sum thread 0"
STEPS = "size of program expression: 132 steps"
CONDITIONS = "Generated 7 VCC(s), 2 remaining after simplification"
REDUCTION = "Passing problem to propositional reduction"
SOLVER = "Solving with MiniSAT 2.2.1 with simplifier"
FORMULA = "2192 variables, 5432 clauses"
LATER_FORMULA = "2300 variables, 5500 clauses"
FIGURES = {"program_steps": 132, "conditions": 2, "variables": 2300, "clauses": 5500}
ENDLESS_LOOP = """#include "cbmc_fx.h"
int arr_get(const int *arr, size_t len, size_t idx, int *out)
{
    size_t i = 0;
    while (i != idx)
        i++;
    if (i >= len)
        return ARR_ERR_RANGE;
    *out = arr[i];
    return ARR_OK;
}
"""


def _output(*texts: str) -> CbmcOutput:
    return interpret_output(json.dumps([{"messageText": text, "messageType": "STATUS-MESSAGE"} for text in texts]))


def test_the_figures_of_a_finished_run():
    assert cost_figures(_output(START, FIRST_LOOP, STEPS, CONDITIONS, REDUCTION, SOLVER, FORMULA, LATER_FORMULA)) == FIGURES


def test_an_unknown_message_leaves_the_figures_empty():
    output = _output("size of program expression: many steps", "variables: 3", "another version of CBMC")
    assert cost_figures(output) == {} and where_it_stopped(output) == READING
    assert where_it_stopped(CbmcOutput()) == READING


@pytest.mark.parametrize(
    "texts, where",
    [
        ((START,), UNWINDING),
        ((START, FIRST_LOOP, LAST_LOOP), f"{UNWINDING}, last at sum.0 iteration 40 (src/a b.c:12)"),
        ((START, FIRST_LOOP, STEPS, CONDITIONS, REDUCTION), f"{BUILDING_THE_FORMULA} (132 program steps, 2 conditions)"),
        ((START, STEPS, CONDITIONS, REDUCTION, SOLVER, FORMULA), f"{SOLVING} (132 program steps, 2 conditions, 2192 variables, 5432 clauses)"),
    ],
)
def test_the_phase_a_stopped_run_was_in(texts, where):
    assert where_it_stopped(_output(*texts)) == where


def test_the_time_for_the_arrays_is_known_once_the_formula_is_written():
    assert seconds_on_the_arrays(_output(START, REDUCTION, "Post-processing")) is None
    assert seconds_on_the_arrays(_output(REDUCTION, "Runtime Post-process: 3.29397s", SOLVER)) == 3.29397
    assert seconds_on_the_arrays(_output(REDUCTION, "Runtime Post-process: 6.2e-05s", SOLVER)) == 6.2e-05


def test_cbmc_prints_the_time_for_the_arrays(tmp_path, needs_cbmc):
    (tmp_path / "unit.c").write_text("int main(void) { unsigned n, i, j; __CPROVER_assume(j < n && i < n); int a[n]; a[i] = 1; __CPROVER_assert(a[j] > 0, \"\"); }\n")
    done = run_tool([str(find_cbmc()), "unit.c", "--json-ui"], tmp_path)
    seconds = seconds_on_the_arrays(interpret_output(done.stdout))
    assert done.returncode == 10 and seconds is not None and 0 < seconds < 60


def _stopped(result: StageResult) -> str:
    (diagnostic,) = [item for item in result.diagnostics if item.rule_id == STOPPED_RUN_RULE]
    return diagnostic.message


def test_two_timeouts_in_different_phases_name_the_phase_outside_the_summary_and_share_the_progress_key(tmp_path, needs_cbmc, monkeypatch):
    wall_clock_out_of_reach(monkeypatch)
    solving = make_cbmc_project(tmp_path / "solving", src="mul_div", harness="mul_div_harness", function="mul_div", timeout_s=4)
    unwinding = make_cbmc_project(
        tmp_path / "unwinding", src="arr_get_ok", harness="arr_get_harness", function="arr_get", timeout_s=4, unwind=100_000
    )
    (unwinding.snapshot_dir / "src/impl.c").write_text(ENDLESS_LOOP, encoding="utf-8")
    results = [run_cbmc(solving), run_cbmc(unwinding)]
    assert [result.outcome for result in results] == [Outcome.TIMEOUT] * 2, [result.summary for result in results]
    assert SOLVING in _stopped(results[0]) and "arr_get.0 iteration" in _stopped(results[1])
    assert results[0].details["cost"]["verify"]["program_steps"] > 0 and results[1].details["cost"] == {"verify": {}}
    keys = {_reason_code_key(code) for result in results for code in stage_reason_codes(result)}
    assert len(keys) == 1, keys


def test_the_figures_of_every_run_of_a_pass_are_recorded(tmp_path, needs_cbmc):
    result = run_cbmc(make_cbmc_project(tmp_path, src="arr_get_ok", harness="arr_get_harness", function="arr_get"))
    assert result.outcome is Outcome.PASS, result.summary
    assert set(result.details["cost"]) == {"verify", "vacuity", "coverage"}
    assert all(set(figures) == set(FIGURES) for figures in result.details["cost"].values())
