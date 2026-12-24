from __future__ import annotations

import pytest
from record_layout_support import HARNESS, HARNESS_FILE, HEADER_FILE, PLAIN_HEADER, SOURCE_FILE, layout_project, tally_source

from leanc.backends.cbmc import run_cbmc
from leanc.backends.cbmc.gate_state import ASSIGNED_CONDITION_WARNING
from leanc.backends.cbmc.implicit_int import ASSIGNED_CONDITION_TEXT, parse_gcc_diagnostics
from leanc.foundation.models import Location, StageResult
from leanc.foundation.reasons import Reason
from leanc.foundation.status import Outcome, Status
from leanc.pipeline.reason_codes import stage_reason_codes
from leanc.rules.assigned_conditions import (
    ASSIGNED_CONDITION_RULE_ID,
    CHECK_BUILTINS,
    AssignedCondition,
    assigned_condition_sites,
    refused_conditions,
)
from leanc.rules.unit_view import UnitView

GCC_MESSAGE = "warning: suggest parentheses around assignment used as truth value"
BOUND = "LEANC_ASSUME(count <= 4)"
CHECK = "assert(total <= 4u * 255u)"
MAIN = "int main(void)\n"
VERIFIER_ASSUME = "extern void __VERIFIER_assume(int);\n"
CHECK_MACRO = "#define W_CHECK(x) assert(x)\n"
BOOL_CHAIN = "unsigned last; _Bool seen = last = total; assert(seen || !last)"
UNREPORTED_HELPERS = (
    '#define W_PARENTHESES(c) do { if (!(c)) __CPROVER_assert(0, "check"); } while (0)\n#define W_MESSAGE(c) assert((c) && "message")\n'
    "static void w_need(int ok) { LEANC_ASSUME(ok); }\n"
)
UNREPORTED_ASSUMPTIONS = (
    "LEANC_ASSUME((_Bool)(count = 4)); LEANC_ASSUME((0, count = 4)); LEANC_ASSUME(count == 4 && (count = 4)); w_need(count = 4)"
)
UNREPORTED_CHECKS = "W_PARENTHESES(total = 1u); W_MESSAGE(total = 1u); assert((total = 1u)); assert(total |= 1u); assert(total++); "
UNREPORTED_ATOMIC_CHECK = "_Atomic unsigned shared = total; assert(shared = 1u)"
HARMLESS_WRITE = "    if (count == 4 && table[0] == 0xA7) {\n        window[0] = 0;\n    }\n"
OUT_OF_BOUNDS_WRITE = "    if (count == 4) {\n        window[count] = 1;\n    }\n"


def _sites(statement: str) -> list[str]:
    pp = f'# 1 "{HARNESS_FILE}"\nint main(void)\n{{\n{statement}\n}}\n'
    return [item.describe() for item in assigned_condition_sites(pp, UnitView(pp))]


@pytest.mark.parametrize(
    "condition",
    ["n = 8", "(n = 8)", "(( n = 8 ))", "__extension__ (n = 8)", "(__extension__((n = 8)))", "p = next()", "s->n = 8", "a[i == 1] = 2", "n = m == 3", "n = m ? 1 : 2", "n |= 1", "n <<= 1", "n -= 1"],
)
def test_an_outermost_assignment_is_found_in_every_condition_builtin(condition):
    spelled = " ".join(condition.split())
    assert _sites(f"__CPROVER_assume({condition});") == [f"{HARNESS_FILE}:3: LEANC_ASSUME({spelled})"]
    assert _sites(f"__VERIFIER_assume({condition});") == [f"{HARNESS_FILE}:3: __VERIFIER_assume({spelled})"]
    for check in CHECK_BUILTINS:
        assert _sites(f'{check}({condition}, "a = b, c");') == [f"{HARNESS_FILE}:3: {check}({spelled})"]


@pytest.mark.parametrize(
    "condition",
    [
        "n == 8", "n <= 8", "n >= 8", "n != 8", "(n = next()) <= 8", "(p = next()) != 0", "ok(n = 8)", "a[n = 1]", "m ? (n = 1) : 0",
        "({ int t; t = n; t > 0; })", "((struct s){ .n = 1 }).n", "c == '='", 'same(s, "a = b")', "n << 1 >= 2", "n == -8", "n == *p",
        "n == 8 && (n = 8)", "!(n = 8)", "n++", "__extension__ (n = 8) == 8",
    ],
)
def test_other_conditions_are_not_assignments(condition):
    assert _sites(f"__CPROVER_assume({condition}); __CPROVER_assert({condition}, \"a = b\"); n = 8;") == []


def test_a_declaration_of_an_assumption_function_is_no_condition():
    assert _sites("extern void __VERIFIER_assume(int cond);") == []


def test_gcc_names_only_the_assignment_among_its_parentheses_warnings():
    parsed = parse_gcc_diagnostics(
        f"h.c:7:4: {GCC_MESSAGE} [-Wparentheses]\n"
        "h.c:8:4: warning: suggest parentheses around '&&' within '||' [-Wparentheses]\n"
        f"include/w.h:3:9: {GCC_MESSAGE} [-Werror=parentheses]\n"
    )
    assert parsed.assigned_conditions == (
        AssignedCondition(Location(file="h.c", line=7, column=4), ASSIGNED_CONDITION_TEXT),
        AssignedCondition(Location(file="include/w.h", line=3, column=9), ASSIGNED_CONDITION_TEXT),
    )
    assert parsed.implicit_int == () and parsed.errors == () and not parsed.unrecoverable


def test_only_editable_files_are_left_out_and_one_line_counts_once():
    def at(file: str | None, line: int = 3) -> AssignedCondition:
        return AssignedCondition(Location(file=file, line=line) if file else None, f"from {file}")

    left_out = [at("src/w.c"), at("./src/w.c")]
    kept = [at(HARNESS_FILE), at(HEADER_FILE), at("renamed_by_a_line_directive.c"), at("/renamed/by/a/line/directive.c"), at(None)]
    assert refused_conditions([*left_out, *kept, at(HARNESS_FILE)], [SOURCE_FILE]) == kept


def _bounded(tmp_path, harness: str = HARNESS, **project) -> StageResult:
    return run_cbmc(layout_project(tmp_path, source=project.pop("source", tally_source("")), harness=harness, **project))


def _assert_refused(result: StageResult, file: str, line: int) -> None:
    assert result.outcome is Outcome.INCONCLUSIVE and result.status is Status.UNKNOWN, result.summary
    codes = stage_reason_codes(result)
    assert [(code.code, code.location.file, code.location.line) for code in codes] == [(Reason.HARNESS_CONDITION_ASSIGNS, file, line)]
    flagged = [item for item in result.diagnostics if item.rule_id == ASSIGNED_CONDITION_RULE_ID]
    assert [(item.location.file, item.location.line) for item in flagged] == [(file, line)]
    assert f"{file}:{line}" in result.summary and "converted to _Bool" in result.summary and "(x = f()) != 0" in result.summary


def _assert_not_reported(result: StageResult) -> None:
    assert result.outcome is Outcome.PASS, result.summary
    assert result.details["assigned_conditions"] == []


@pytest.mark.usefixtures("needs_layout_tools")
@pytest.mark.parametrize(
    "old, new, before, line",
    [
        (BOUND, "LEANC_ASSUME(count = 4)", "", 9),
        (BOUND, "__VERIFIER_assume(count = 4)", VERIFIER_ASSUME, 10),
        (CHECK, "assert(total = 1u)", "", 15),
        (CHECK, "W_CHECK(total = 1u)", CHECK_MACRO, 16),
        (CHECK, '__CPROVER_assert(total = 1u, "total")', "", 15),
        (CHECK, "if (total = 1u) assert(total <= 4u * 255u)", "", 15),
        (CHECK, BOOL_CHAIN, "", 15),
    ],
)
def test_an_assigning_harness_condition_never_passes(tmp_path, old, new, before, line):
    harness = HARNESS.replace(MAIN, before + MAIN).replace(old, new)
    _assert_refused(_bounded(tmp_path, harness), HARNESS_FILE, line)


@pytest.mark.usefixtures("needs_layout_tools")
def test_an_assignment_in_a_cover_goal_is_reported_by_its_call_and_by_cbmc(tmp_path):
    result = _bounded(tmp_path, HARNESS.replace(BOUND, f"{BOUND}; __CPROVER_cover(count = 4)"))
    _assert_refused(result, HARNESS_FILE, 9)
    assert result.details["assigned_conditions"][0]["text"] == "__CPROVER_cover(count = 4)"
    assert ASSIGNED_CONDITION_WARNING in result.details["cbmc_warnings"]


@pytest.mark.usefixtures("needs_layout_tools")
def test_a_protected_header_helper_counts_as_harness_code(tmp_path):
    helper = "static inline int w_is_one(unsigned value) { if (value = 1u) return 1; return 0; }\n#endif\n"
    result = _bounded(tmp_path, header=PLAIN_HEADER.replace("#endif\n", helper))
    _assert_refused(result, HEADER_FILE, 5)


@pytest.mark.usefixtures("needs_layout_tools")
def test_assignments_compared_explicitly_and_editable_conditions_still_pass(tmp_path):
    harness = HARNESS.replace(BOUND, "LEANC_ASSUME((count = nondet_size_t()) <= 4)").replace(CHECK, "unsigned seen; assert((seen = total) <= 4u * 255u)")
    source = tally_source("").replace("    return total;\n", "    unsigned last;\n    if (last = total)\n        return last;\n    return total;\n")
    _assert_not_reported(_bounded(tmp_path, harness, source=source))


@pytest.mark.usefixtures("needs_layout_tools")
def test_open_gap_assignments_that_no_source_reports_pass(tmp_path):
    harness = HARNESS.replace(MAIN, UNREPORTED_HELPERS + MAIN).replace(BOUND, UNREPORTED_ASSUMPTIONS).replace(CHECK, UNREPORTED_CHECKS + UNREPORTED_ATOMIC_CHECK)
    _assert_not_reported(_bounded(tmp_path, harness))


@pytest.mark.usefixtures("needs_layout_tools")
def test_a_counterexample_still_wins_over_an_assigning_condition(tmp_path):
    source = tally_source("").replace(HARMLESS_WRITE, OUT_OF_BOUNDS_WRITE)
    result = _bounded(tmp_path, HARNESS.replace(BOUND, "LEANC_ASSUME(count = 4)"), source=source)
    assert result.outcome is Outcome.FAIL and result.status is Status.COUNTEREXAMPLE_FOUND, result.summary
    assert Reason.HARNESS_CONDITION_ASSIGNS in [code.code for code in stage_reason_codes(result)]
