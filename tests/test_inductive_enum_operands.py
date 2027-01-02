from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
from inductive_build_support import INDUCTIVE_HARNESS, TALLY, tally_context, tally_spec_data
from inductive_gate_support import codes
from inductive_replay_support import cbmc_checked

from leanc.backends.cbmc.operand_conversions import SIGN_STILL_READ
from leanc.backends.cbmc.execution import cbmc_limits
from leanc.backends.cbmc.program_inputs import converted_unit_path, prepare_inputs
from leanc.backends.cbmc.text_agreement import Agreement
from leanc.backends.inductive import run_inductive
from leanc.backends.inductive.harness_narrowing import PRE_CALL_WRITE_RULE
from leanc.backends.inductive.harness_operands import converted_harness
from leanc.backends.inductive.preprocess import CHECKED_TEXT_RULE_ID, NO_CONVERTED_TEXT
from leanc.backends.inductive.program import BuildMode
from leanc.backends.inductive.steps import ToolSteps
from leanc.backends.syntax_trees import AST_DUMP_FLAGS
from leanc.foundation.models import StageResult
from leanc.foundation.reasons import Reason
from leanc.foundation.runner import ProcResult
from leanc.foundation.status import Outcome
from leanc.rules.float_conversions import OUT_OF_RANGE
from leanc.rules.float_quotients import DIVISOR
from leanc.rules.pointer_checks import FIRST
from leanc.toolchain.context import BackendContext

pytestmark = [pytest.mark.usefixtures("needs_cbmc"), pytest.mark.usefixtures("needs_toolchain")]

BELOW = ("tally_below",)
LOOP_LINE = 7
MODES = "enum tally_mode { TALLY_OFF, TALLY_ON };"
SOURCE = f"""#include "tally.h"
{MODES}
int tally_below(const int *a, int n, int x)
{{
    int c = 0;
    enum tally_mode mode = x == 7 ? TALLY_ON : TALLY_OFF;
    for (int i = 0; i < n; i++) {{
        if (a[i] < x) {{
            c++;
        }}
    }}
    return @CONDITION@ ? -1 : c;
}}
"""
CONTRACT = {
    "file": "src/tally.c", "line": LOOP_LINE, "invariant": ["0 <= i", "i <= n", "0 <= c", "c <= i"],
    "assigns": ["i", "c"], "decreases": "n - i",
}
RETURN_ONLY = (TALLY / "harness" / "return_only.c").read_text(encoding="utf-8")
HARNESS_ASSERTION = "assert(0 <= c && c <= n);"
NEVER_IN_CBMC = "mode - 2 >= 0"
MARK = "struct tally_mark { _Bool seen : 1; };"
NEVER_IN_C_BUT_IN_CBMC = "!((struct tally_mark){4}).seen"
NEVER_IN_C = "mode + 1 < 1"
STATE = "struct tally_state { unsigned level : 3; };"
SOURCE_WITH_A_BIT_FIELD = SOURCE.replace(MODES, STATE).replace(
    "enum tally_mode mode = x == 7 ? TALLY_ON : TALLY_OFF;", "struct tally_state state = {0};"
)
ALWAYS_IN_C = "(state.level = (unsigned)n) - 8 < 0"
OPTIONAL_CHECKS = ("unsigned-overflow", "conversion", "float-overflow", "nan", "enum-range")
COVERED_BY_OPTIONAL_CHECKS = f"""{STATE}
enum tally_mode {{ TALLY_OFF, TALLY_ON }}; struct tally_view {{ enum tally_mode mode; }};
double tally_harness(struct tally_state *state, struct tally_view *view, unsigned n, double x, double y)
{{
    state->level = n; view->mode = (enum tally_mode)(int)(-n); if (view->mode == TALLY_ON) n++; return (float)(x * y);
}}
"""
CLAIMED_CALL = "int c = tally_below(a, n, nondet_int());"
CHECKED_BEFORE_THE_CALL = """int cells[2] = {0};
        int *at = nondet_bool() ? cells : cells + 1;
        float one = nondet_bool() ? 1.0f : 3.0f;
        float half = nondet_bool() ? 0.25f : 4.0f;
        int same = at == cells;
        float ratio = one / half;
        int c = tally_below(a, n, (int)(one / half) + same + (at != cells));"""
FITS_INT = "(int)(x > 3 ? 3.5 : 1.5) < 0"
LEAVES_INT = "(int)(x * 4294967296.0) != 0"


def _context(tmp_path: Path, condition: str, harness: str = RETURN_ONLY, text: str = SOURCE) -> BackendContext:
    tmp_path.mkdir(exist_ok=True)
    source = tmp_path / "tally.c"
    source.write_text(text.replace("@CONDITION@", condition), encoding="utf-8")
    return tally_context(
        tmp_path, data=tally_spec_data(BELOW), source=source, contracts=json.dumps({"loops": [CONTRACT]}), extra={INDUCTIVE_HARNESS: harness}
    )


def _gate(ctx: BackendContext) -> StageResult:
    prepare_inputs(ctx, cbmc_limits(ctx), [], with_vacuity=False)
    return run_inductive(ctx)


def _harness_with(
    assertion: str, declaration: str = "enum tally_mode mode = nondet_bool() ? TALLY_ON : TALLY_OFF;", types: str = MODES
) -> str:
    return RETURN_ONLY.replace("int main(void)", f"{types}\nint main(void)").replace(HARNESS_ASSERTION, f"{declaration} {assertion}")


def test_enum_operands_of_the_editable_code_are_computed_as_in_the_build(tmp_path):
    honest = _gate(_context(tmp_path / "honest", NEVER_IN_C))
    assert honest.outcome is Outcome.PASS, honest.summary
    wrong = _gate(_context(tmp_path / "wrong", NEVER_IN_CBMC))
    assert wrong.outcome is Outcome.INCONCLUSIVE and codes(wrong) == [Reason.PROPERTY_UNPROVED], wrong.summary


def test_a_bool_bit_field_of_the_editable_code_is_initialised_as_in_the_build(tmp_path):
    result = _gate(_context(tmp_path, NEVER_IN_C_BUT_IN_CBMC, text=SOURCE.replace(MODES, f"{MODES} {MARK}")))
    assert result.outcome is Outcome.PASS, result.summary


def test_enum_operands_of_the_harness_are_computed_as_in_the_build(tmp_path):
    result = _gate(_context(tmp_path, NEVER_IN_C, _harness_with(f"assert(!({NEVER_IN_CBMC}) && c <= n);")))
    assert result.outcome is Outcome.INCONCLUSIVE and codes(result) == [Reason.PROPERTY_UNPROVED], result.summary


def test_bit_fields_of_the_editable_code_are_computed_as_in_the_build(tmp_path):
    honest = _gate(_context(tmp_path / "honest", f"!({ALWAYS_IN_C})", text=SOURCE_WITH_A_BIT_FIELD))
    assert honest.outcome is Outcome.PASS, honest.summary
    wrong = _gate(_context(tmp_path / "wrong", ALWAYS_IN_C, text=SOURCE_WITH_A_BIT_FIELD))
    assert wrong.outcome is Outcome.INCONCLUSIVE and codes(wrong) == [Reason.PROPERTY_UNPROVED], wrong.summary


def test_bit_fields_of_the_harness_are_computed_as_in_the_build(tmp_path):
    harness = _harness_with(f"int below = {ALWAYS_IN_C}; assert(!below && c <= n);", "struct tally_state state;", STATE)
    result = _gate(_context(tmp_path, "0", harness, SOURCE_WITH_A_BIT_FIELD))
    assert result.outcome is Outcome.INCONCLUSIVE and codes(result) == [Reason.PROPERTY_UNPROVED], result.summary


def test_a_floating_point_value_outside_the_integer_type_is_unproved(tmp_path):
    honest = _gate(_context(tmp_path / "honest", FITS_INT))
    assert honest.outcome is Outcome.PASS, honest.summary
    wrong = _gate(_context(tmp_path / "wrong", LEAVES_INT))
    assert wrong.outcome is Outcome.INCONCLUSIVE and codes(wrong) == [Reason.PROPERTY_UNPROVED], wrong.summary
    assert OUT_OF_RANGE in wrong.summary


def test_a_floating_point_value_of_the_harness_is_checked_too(tmp_path):
    for factor, outcome in (("0.5", Outcome.PASS), ("1e9", Outcome.INCONCLUSIVE)):
        harness = _harness_with("assert((int)scaled + 1 > 0 && c <= n);", f"double scaled = n * {factor};")
        result = _gate(_context(tmp_path / outcome.value, NEVER_IN_C, harness))
        assert result.outcome is outcome and (OUT_OF_RANGE in result.summary) is (outcome is not Outcome.PASS), result.summary


def test_code_that_lean_c_inserts_before_the_claimed_call_is_no_write_of_the_harness(tmp_path):
    honest = _gate(_context(tmp_path / "honest", NEVER_IN_C, RETURN_ONLY.replace(CLAIMED_CALL, CHECKED_BEFORE_THE_CALL)))
    assert honest.outcome is Outcome.PASS, honest.summary
    checked = [text.read_text(encoding="utf-8") for text in (tmp_path / "honest").rglob("trusted_1_harness.i")]
    assert {text.count(f"{name} = (") for text in checked for name in (FIRST, DIVISOR)} == {2}
    narrowed = _gate(_context(tmp_path / "narrowed", NEVER_IN_C, RETURN_ONLY.replace(CLAIMED_CALL, f"n = 1; {CLAIMED_CALL}")))
    assert narrowed.outcome is Outcome.ERROR and PRE_CALL_WRITE_RULE in narrowed.summary, narrowed.summary


def test_the_harness_is_compared_and_its_assumptions_are_listed_as_it_writes_them(tmp_path):
    assumption = "mode <= TALLY_ON"
    declaration = f"{MODES}\nint main(void)"
    harness = RETURN_ONLY.replace("int main(void)", declaration).replace(
        "    LEANC_ASSUME(", f"    enum tally_mode mode = (enum tally_mode)nondet_int();\n    LEANC_ASSUME({assumption});\n    LEANC_ASSUME(", 1
    )
    result = _gate(_context(tmp_path, NEVER_IN_C, harness))
    assert result.outcome is Outcome.PASS, result.summary
    listed = [text.partition(": ")[2] for text in result.details["scope"]["harness_assumptions"]]
    assert assumption in listed
    assert result.details["harness_text"] == Agreement.SAME_TOKENS.value


def test_a_harness_whose_enum_operands_cannot_be_converted_is_an_error(tmp_path):
    declaration = "__typeof__((enum tally_mode)0 - 1) wide = 0;"
    result = _gate(_context(tmp_path, NEVER_IN_C, _harness_with("assert(wide - 1 < 0 || c <= n);", declaration)))
    assert result.outcome is Outcome.ERROR and SIGN_STILL_READ in result.summary


def test_a_conversion_of_the_harness_that_times_out_is_a_timeout(tmp_path):
    ctx = _context(tmp_path, NEVER_IN_C, _harness_with("assert(mode <= TALLY_ON);"))
    prepare_inputs(ctx, cbmc_limits(ctx), [], with_vacuity=False)
    run, trees = ctx.run, []

    def stalled(argv: list[str], **how: Any) -> ProcResult:
        proc = run(argv, **how)
        trees.extend(argument for argument in argv if argument == AST_DUMP_FLAGS[-1])
        return replace(proc, timed_out=True, exit_code=None) if len(trees) > len(ctx.spec.sources.editable) else proc

    ctx.run = stalled
    result = run_inductive(ctx)
    assert result.outcome is Outcome.TIMEOUT and f"clang tree of {INDUCTIVE_HARNESS}" in result.summary, result.summary


def test_an_editable_unit_the_cbmc_gate_did_not_convert_is_an_error(tmp_path):
    ctx = cbmc_checked(_context(tmp_path, NEVER_IN_C))
    converted_unit_path(ctx, ctx.spec.sources.editable[0]).unlink()
    result = run_inductive(ctx)
    assert result.outcome is Outcome.ERROR and NO_CONVERTED_TEXT in result.summary
    assert [found.rule_id for found in result.diagnostics] == [CHECKED_TEXT_RULE_ID]


def test_the_harness_gets_the_mandatory_checks_only(tmp_path):
    def texts(checks: tuple[str, ...]) -> dict[BuildMode, str]:
        data = tally_spec_data(BELOW, checks=list(checks))
        steps = ToolSteps.start(tally_context(tmp_path / str(len(checks)), data=data, contracts=json.dumps({"loops": [CONTRACT]})))
        return dict(converted_harness(steps, tmp_path / str(len(checks)), INDUCTIVE_HARNESS, COVERED_BY_OPTIONAL_CHECKS).texts)

    assert texts(OPTIONAL_CHECKS) == texts(()) and "__CPROVER_assert" not in texts(OPTIONAL_CHECKS)[BuildMode.VERIFY]
