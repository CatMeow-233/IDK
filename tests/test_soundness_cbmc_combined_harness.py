from __future__ import annotations

from pathlib import Path

import pytest
from record_layout_support import (
    HARNESS,
    HARNESS_FILE,
    HEADER_FILE,
    PLAIN_HEADER,
    SOURCE_FILE,
    UNION_TAIL,
    layout_project,
    tally_source,
    verdict_names_every_held_problem,
)

from leanc.backends.cbmc import run_cbmc
from leanc.backends.cbmc.gate import LAYOUT_AGREEMENT, SHARED_MEANING
from leanc.backends.cbmc.program_inputs import EDITABLE_DEPENDENCE_RULE_ID
from leanc.foundation.models import StageResult
from leanc.foundation.reasons import Reason
from leanc.foundation.status import Outcome
from leanc.pipeline.reason_codes import stage_reason_codes

pytestmark = [pytest.mark.usefixtures("needs_cbmc"), pytest.mark.usefixtures("needs_toolchain")]

ENTRY = "int main(void)\n{\n"
BOUND = "    LEANC_ASSUME(count <= 4);\n"
ENUM = "enum w_mode { W_OFF, W_ON };"
ENUM_OBJECT = "    enum w_mode mode = nondet_bool() ? W_ON : W_OFF;\n    LEANC_ASSUME(mode + 1 > 0);\n"
CONVERTED_OPERAND = "((unsigned int)(mode)) + 1 > 0"
HARNESS_WITH_ENUM = HARNESS.replace(ENTRY, f"{ENUM}\n{ENTRY}{ENUM_OBJECT}")
ADDED_LINE = HARNESS_WITH_ENUM[: HARNESS_WITH_ENUM.index(BOUND) + len(BOUND)].count("\n") + 1
DEAD_CHECK = "    if (mode > W_ON) assert(mode == 5);\n"
MARKED_LINE = "    if (mode > W_ON) assert(W_OFF);\n"
ONE_KEPT_BODY = "#ifndef W_STEP\n#define W_STEP 0\n#endif\ninline unsigned w_step(void) { return W_STEP; }\nextern unsigned w_step(void);"
SOURCE_ONLY_CHECK = (
    f"#ifdef W_SOURCE\nextern void __VERIFIER_assume(int);\n{ENUM}\n"
    "static inline void w_need(enum w_mode mode) { __VERIFIER_assume(mode = W_ON); }\n#endif"
)
SHARED_ENUM_BODY = (
    f"{ENUM}\ninline unsigned w_above(enum w_mode mode) {{ return mode + 1 > 0; }}\nextern unsigned w_above(enum w_mode mode);"
)
PRESENCE = f'#if __has_include("../{SOURCE_FILE}")\n#define W_LIMIT 4\n#else\n#define W_LIMIT 3\n#endif'


def _header_with(lines: str) -> str:
    return PLAIN_HEADER.replace("#endif\n", f"{lines}\n#endif\n")


def _after_the_bound(statement: str) -> str:
    return HARNESS_WITH_ENUM.replace(BOUND, BOUND + statement)


def _checked(tmp_path: Path, *, harness: str = HARNESS_WITH_ENUM, source: str = tally_source(""), **project) -> StageResult:
    result = run_cbmc(layout_project(tmp_path, source=source, harness=harness, **project))
    assert any(unit.endswith(".i") and "/verify_converted/" in unit for unit in result.details["argv"]["verify"])
    return result


def _codes(result: StageResult) -> list[tuple[Reason, str | None, int | None]]:
    return [(code.code, code.location.file, code.location.line) for code in stage_reason_codes(result) if code.location]


def test_a_harness_with_converted_enum_operands_is_compared_with_the_approved_view_as_it_was_read(tmp_path):
    ctx = layout_project(tmp_path, source=tally_source(""), harness=HARNESS_WITH_ENUM)
    result = run_cbmc(ctx)
    assert result.outcome is Outcome.PASS, result.summary
    build = ctx.build_dir / "cbmc"
    read, run = ((build / part / HARNESS_FILE).with_suffix(".i").read_text() for part in ("verify", "verify_converted"))
    assert CONVERTED_OPERAND in run and CONVERTED_OPERAND not in read
    (alone,) = [item for item in result.invocations if item.cwd == str(ctx.approved_dir)]
    assert "--preprocess" in alone.argv


def test_a_harness_with_converted_enum_operands_that_needs_an_editable_file_never_passes(tmp_path):
    harness = HARNESS_WITH_ENUM.replace("count <= 4", "count <= W_LIMIT")
    result = _checked(tmp_path, harness=harness, header=_header_with(PRESENCE))
    assert result.outcome is Outcome.ERROR, result.summary
    assert EDITABLE_DEPENDENCE_RULE_ID in {item.rule_id for item in result.diagnostics}


@pytest.mark.parametrize(
    "statement, shown",
    [
        ("LEANC_ASSUME(mode = W_ON)", "LEANC_ASSUME(mode = W_ON)"),
        ("LEANC_ASSUME(__extension__ (mode = W_ON))", "LEANC_ASSUME(__extension__ (mode = W_ON))"),
        ('__CPROVER_assert(__extension__ (mode = W_ON), "on")', "__CPROVER_assert(__extension__ (mode = W_ON))"),
        ("assert(mode = W_ON)", "gcc -Wparentheses"),
    ],
)
def test_an_assigning_condition_on_an_enum_is_found_without_the_warning_the_conversion_hides(tmp_path, statement, shown):
    result = _checked(tmp_path, harness=_after_the_bound(f"    {statement};\n"))
    assert result.outcome is Outcome.INCONCLUSIVE, result.summary
    assert _codes(result) == [(Reason.HARNESS_CONDITION_ASSIGNS, HARNESS_FILE, ADDED_LINE)]
    assert shown in result.details["assigned_conditions"][0]["text"] and result.details["cbmc_warnings"] == []


def test_an_assigning_condition_of_a_header_only_the_editable_code_includes_is_found(tmp_path):
    source = "#define W_SOURCE 1\n" + tally_source("", "0 * (w_need(W_ON), 1)")
    result = _checked(tmp_path, source=source, harness=HARNESS, header=_header_with(SOURCE_ONLY_CHECK))
    assert result.outcome is Outcome.INCONCLUSIVE, result.summary
    ((code, file, _),) = _codes(result)
    assert (code, file) == (Reason.HARNESS_CONDITION_ASSIGNS, HEADER_FILE)


def test_a_dead_assertion_on_an_enum_is_vacuous_and_a_constant_false_enumerator_marks_a_line(tmp_path):
    dead = _checked(tmp_path / "dead", harness=_after_the_bound(DEAD_CHECK))
    assert dead.outcome is Outcome.INCONCLUSIVE, dead.summary
    assert _codes(dead) == [(Reason.VACUOUS_HARNESS, HARNESS_FILE, ADDED_LINE)]
    marked = _checked(tmp_path / "marked", harness=_after_the_bound(MARKED_LINE))
    assert marked.outcome is Outcome.PASS, marked.summary
    assert marked.details["vacuity"]["assertions"]["constant_false"] == [f"{HARNESS_FILE}:{ADDED_LINE}"]


def test_a_dead_assertion_is_named_although_a_problem_is_held(tmp_path):
    source = tally_source(UNION_TAIL, "32 - sizeof(struct w_frame)")
    result = _checked(tmp_path, source=source, harness=_after_the_bound(DEAD_CHECK))
    assert result.outcome is Outcome.INCONCLUSIVE and "vacuous harness" in result.summary, result.summary
    assert "32 bytes for CBMC, 20 bytes for clang" in result.details[LAYOUT_AGREEMENT.detail_key]


def test_a_shared_definition_is_a_held_problem_beside_a_layout_and_nothing_is_compared_or_reported_after_it(tmp_path):
    source = "#define W_STEP 1\n" + tally_source(UNION_TAIL, "32 - sizeof(struct w_frame)")
    result = _checked(tmp_path, source=source, header=_header_with(ONE_KEPT_BODY))
    assert result.outcome is Outcome.ERROR, result.summary
    verdict_names_every_held_problem(result)
    assert "w_step" in result.details[SHARED_MEANING.detail_key] and LAYOUT_AGREEMENT.detail_key in result.details
    assert result.details["vacuity"]["assertions"]["reached"] == 1
    assert result.details["unreached_code"] is None and "coverage" not in result.details["argv"]
    assert EDITABLE_DEPENDENCE_RULE_ID not in {item.rule_id for item in result.diagnostics}


def test_a_shared_definition_with_converted_enum_operands_means_the_same_in_every_unit(tmp_path):
    harness = HARNESS.replace(BOUND, BOUND + "    assert(w_above(W_OFF) == 1);\n")
    ctx = layout_project(tmp_path, source=tally_source("", "0 * w_above(W_ON)"), harness=harness, header=_header_with(SHARED_ENUM_BODY))
    result = run_cbmc(ctx)
    assert result.outcome is Outcome.PASS, result.summary
    for source in (SOURCE_FILE, HARNESS_FILE):
        assert CONVERTED_OPERAND in (ctx.build_dir / "cbmc" / "verify_converted" / source).with_suffix(".i").read_text()
