from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import pytest
from cbmc_replay_support import project_with_compile
from record_layout_support import (
    DISAGREEMENT,
    HARNESS,
    NO_COMPARISON,
    UNION_TAIL,
    WINDOW_LENGTH,
    Shape,
    clang_index_is_outside_the_window,
    held_layout_problem,
    layout_error,
    layout_project,
    layout_refusal,
    tally_source,
    without_the_layout_step,
)

from leanc.backends.cbmc import gate as gate_module
from leanc.backends.cbmc import run_cbmc
from leanc.backends.cbmc.compile_flags import FORCED_INCLUDE_GAP
from leanc.backends.cbmc.record_layouts import RECORD_LAYOUT_RULE_ID
from leanc.foundation.models import StageResult
from leanc.foundation.status import Outcome
from leanc.toolchain.context import BackendContext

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
KEPT_DISAGREEING_RECORD = f"{UNION_TAIL}\nstatic struct w_frame keep;\n"
HARNESS_PROBE = '    LEANC_REACH("called");\n'
HARNESS_ASSUMPTION = "LEANC_ASSUME(count <= 4);"
HARNESS_ASSERTION = "assert(total <= 4u * 255u);"
HARNESS_ENTRY = "int main(void)"
HELPER_OF_THE_HARNESS = "unsigned w_helper(void) { return 1u; }\n"
HELPER_OF_THE_SOURCE = "unsigned w_helper(void) { return 2u; }\n"
FAILED_DEBUG_COMPILE_OF_THE_UNIT = "the debug-info compile of src/w.c failed"
SHORT_LOOP = "static unsigned spin(void) { unsigned s = 0; for (unsigned i = 0; i < 10; i++) { s += i; } return s; }\n"
SOURCE_WITHOUT_THE_TARGET = f'#include "w.h"\n{KEPT_DISAGREEING_RECORD}unsigned w_peek(void) {{ return keep.kind; }}\n'


def _harness_with(old: str, new: str) -> str:
    assert HARNESS.count(old) == 1
    return HARNESS.replace(old, new)


@dataclass(frozen=True)
class OtherVerdict:
    outcome: Outcome
    source: str
    harness: str = HARNESS
    held: str = DISAGREEMENT

    def project(self, tmp_path: Path) -> BackendContext:
        return layout_project(tmp_path, source=self.source, harness=self.harness)


OTHER_VERDICTS_UNDER_A_LAYOUT_PROBLEM = {
    "call of a function without a body": OtherVerdict(
        Outcome.INCONCLUSIVE, tally_source(f"{KEPT_DISAGREEING_RECORD}{FAR_PROTOTYPE}", f"({FAR_FUNCTION}(1u) & 3u)")
    ),
    "call of an undeclared function": OtherVerdict(
        Outcome.INCONCLUSIVE, tally_source(KEPT_DISAGREEING_RECORD, "(unsigned)(w_undeclared() & 3)"), held=FAILED_DEBUG_COMPILE_OF_THE_UNIT
    ),
    "loop longer than the unwinding": OtherVerdict(
        Outcome.INCONCLUSIVE, tally_source(f"{KEPT_DISAGREEING_RECORD}{SHORT_LOOP}", "(spin() & 3u)")
    ),
    "harness without a reachability probe": OtherVerdict(
        Outcome.INCONCLUSIVE, tally_source(KEPT_DISAGREEING_RECORD), _harness_with(HARNESS_PROBE, "")
    ),
    "harness whose assumption nothing satisfies": OtherVerdict(
        Outcome.INCONCLUSIVE, tally_source(KEPT_DISAGREEING_RECORD), _harness_with(HARNESS_ASSUMPTION, "LEANC_ASSUME(count <= 4 && count > 4);")
    ),
    "target function without a body": OtherVerdict(Outcome.INCONCLUSIVE, SOURCE_WITHOUT_THE_TARGET),
    "harness definition the source defines too": OtherVerdict(
        Outcome.ERROR,
        tally_source(KEPT_DISAGREEING_RECORD) + HELPER_OF_THE_SOURCE,
        _harness_with(HARNESS_ENTRY, f"{HELPER_OF_THE_HARNESS}{HARNESS_ENTRY}"),
    ),
    "harness assertion that fails": OtherVerdict(
        Outcome.FAIL, tally_source(KEPT_DISAGREEING_RECORD), _harness_with(HARNESS_ASSERTION, "assert(total <= 3u);")
    ),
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


@pytest.mark.parametrize("name", OTHER_VERDICTS_UNDER_A_LAYOUT_PROBLEM)
def test_a_verdict_that_is_not_a_pass_is_the_one_the_gate_gives_without_the_layout_step(tmp_path, needs_layout_tools, monkeypatch, name):
    case = OTHER_VERDICTS_UNDER_A_LAYOUT_PROBLEM[name]
    held = run_cbmc(case.project(tmp_path / "held"))
    assert held.outcome is case.outcome, held.summary
    held_layout_problem(held, case.held)
    without_the_layout_step(monkeypatch)
    plain = run_cbmc(case.project(tmp_path / "plain"))
    assert gate_module.RECORD_LAYOUT_PROBLEM not in plain.details
    assert (held.outcome, held.summary) == (plain.outcome, plain.summary)
    assert [failure.id for failure in held.failures] == [failure.id for failure in plain.failures]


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


FORCED_MACRO_INCLUDE = "-imacrosinclude/cbmc_fx.h"
FAILED_DEBUG_COMPILE = "the debug-info compile of src/impl.c failed"


def test_a_forced_macro_include_stays_inconclusive_and_the_failed_debug_compile_is_held(tmp_path, needs_layout_tools):
    ctx = project_with_compile(
        tmp_path, flags=["-Wall", FORCED_MACRO_INCLUDE], src="arr_get_ok", harness="arr_get_harness", function="arr_get"
    )
    res = run_cbmc(ctx)
    assert res.outcome is Outcome.INCONCLUSIVE, res.summary
    assert FORCED_MACRO_INCLUDE in res.summary and FORCED_INCLUDE_GAP in res.summary
    held_layout_problem(res, FAILED_DEBUG_COMPILE)
