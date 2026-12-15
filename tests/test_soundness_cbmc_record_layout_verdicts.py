from __future__ import annotations

import pytest
from record_layout_support import (
    DISAGREEMENT,
    NO_COMPARISON,
    UNION_TAIL,
    WINDOW_LENGTH,
    Shape,
    clang_index_is_outside_the_window,
    held_layout_problem,
    layout_error,
    layout_refusal,
    without_the_layout_step,
)

from leanc.backends.cbmc import gate as gate_module
from leanc.backends.cbmc import run_cbmc
from leanc.backends.cbmc.record_layouts import RECORD_LAYOUT_RULE_ID
from leanc.foundation.models import StageResult
from leanc.foundation.status import Outcome

RECORD_INSIDE_SIZEOF = "sizeof(struct w_measured { char c; int n; })"
UNLISTED_RECORD = "clang laid out 1 record(s) named struct w_measured and its debug information lists 0"
FAR_FUNCTION = "w_far"
FAR_PROTOTYPE = f"unsigned {FAR_FUNCTION}(unsigned);"
OUTSIDE_FOR_BOTH_TOOLS = str(WINDOW_LENGTH)
SAME_INDEX_FOR_BOTH_TOOLS = f"0 * {RECORD_INSIDE_SIZEOF}"
DISAGREEING = Shape(UNION_TAIL)
WIDE_INTRINSICS_HEADER = Shape("#include <immintrin.h>")
INTRINSICS_HELPER_RECORDS = "named struct __loadu_"
UNDECLARED_BUILTIN = "__builtin_ia32_"
NOT_COMPARABLE = Shape("", SAME_INDEX_FOR_BOTH_TOOLS)
REAL_BUGS_UNDER_A_LAYOUT_PROBLEM = {
    "records the tools lay out differently": (Shape(UNION_TAIL, OUTSIDE_FOR_BOTH_TOOLS), DISAGREEMENT),
    "records that cannot be compared": (Shape("", f"{OUTSIDE_FOR_BOTH_TOOLS} + {SAME_INDEX_FOR_BOTH_TOOLS}"), UNLISTED_RECORD),
}
UNMODELLED_CALLS_UNDER_A_LAYOUT_PROBLEM = {
    "records the tools lay out differently": (Shape(f"{UNION_TAIL}\n{FAR_PROTOTYPE}", f"0 * {FAR_FUNCTION}(1u)"), DISAGREEMENT),
    "records that cannot be compared": (Shape(FAR_PROTOTYPE, f"{FAR_FUNCTION}(1u) * {SAME_INDEX_FOR_BOTH_TOOLS}"), UNLISTED_RECORD),
}


def _counterexamples(res: StageResult) -> list[str]:
    return [failure.kind for failure in res.failures if failure.kind == "counterexample"]


@pytest.mark.parametrize("name", REAL_BUGS_UNDER_A_LAYOUT_PROBLEM)
def test_a_violation_stays_a_counterexample_under_a_layout_problem(tmp_path, needs_layout_tools, name):
    shape, fragment = REAL_BUGS_UNDER_A_LAYOUT_PROBLEM[name]
    assert clang_index_is_outside_the_window(tmp_path, shape)
    res = run_cbmc(shape.project(tmp_path))
    assert res.outcome is Outcome.FAIL, res.summary
    assert _counterexamples(res)
    held_layout_problem(res, fragment)


@pytest.mark.parametrize("name", REAL_BUGS_UNDER_A_LAYOUT_PROBLEM)
def test_without_the_layout_step_the_same_violation_is_the_same_counterexample(tmp_path, needs_layout_tools, monkeypatch, name):
    shape, _ = REAL_BUGS_UNDER_A_LAYOUT_PROBLEM[name]
    held = run_cbmc(shape.project(tmp_path / "held"))
    without_the_layout_step(monkeypatch)
    plain = run_cbmc(shape.project(tmp_path / "plain"))
    assert (held.outcome, held.summary) == (plain.outcome, plain.summary)
    assert [failure.id for failure in held.failures] == [failure.id for failure in plain.failures]


@pytest.mark.parametrize("name", UNMODELLED_CALLS_UNDER_A_LAYOUT_PROBLEM)
def test_an_inconclusive_verdict_is_kept_under_a_layout_problem(tmp_path, needs_layout_tools, name):
    shape, fragment = UNMODELLED_CALLS_UNDER_A_LAYOUT_PROBLEM[name]
    res = run_cbmc(shape.project(tmp_path))
    assert res.outcome is Outcome.INCONCLUSIVE, res.summary
    assert FAR_FUNCTION in res.summary and fragment not in res.summary
    assert _counterexamples(res) == []
    held_layout_problem(res, fragment)


def test_a_disagreement_is_the_verdict_when_every_property_holds(tmp_path, needs_layout_tools):
    layout_error(run_cbmc(DISAGREEING.project(tmp_path)), "32 bytes for CBMC, 20 bytes for clang")


def test_records_that_cannot_be_compared_are_the_verdict_when_every_property_holds(tmp_path, needs_layout_tools):
    res = run_cbmc(NOT_COMPARABLE.project(tmp_path))
    layout_refusal(res, UNLISTED_RECORD)
    assert NO_COMPARISON in res.details[gate_module.RECORD_LAYOUT_PROBLEM]


def test_the_diagnostics_of_a_held_disagreement_are_reported_once(tmp_path, needs_layout_tools):
    shape, _ = REAL_BUGS_UNDER_A_LAYOUT_PROBLEM["records the tools lay out differently"]
    res = run_cbmc(shape.project(tmp_path))
    messages = [diagnostic.message for diagnostic in res.diagnostics if diagnostic.rule_id == RECORD_LAYOUT_RULE_ID]
    assert messages and len(messages) == len(set(messages))



def test_a_unit_that_includes_the_wide_intrinsics_header_stays_inconclusive(tmp_path, needs_layout_tools):
    res = run_cbmc(WIDE_INTRINSICS_HEADER.project(tmp_path))
    assert res.outcome is Outcome.INCONCLUSIVE, res.summary
    assert UNDECLARED_BUILTIN in res.summary
    held_layout_problem(res, INTRINSICS_HELPER_RECORDS)


def test_without_the_layout_step_the_wide_intrinsics_header_is_inconclusive_too(tmp_path, needs_layout_tools, monkeypatch):
    without_the_layout_step(monkeypatch)
    res = run_cbmc(WIDE_INTRINSICS_HEADER.project(tmp_path))
    assert res.outcome is Outcome.INCONCLUSIVE, res.summary
    assert UNDECLARED_BUILTIN in res.summary
