from __future__ import annotations

from pathlib import Path

import pytest
from record_layout_support import (
    HARNESS,
    HARNESS_FILE,
    PLAIN_HEADER,
    SOURCE_FILE,
    UNION_TAIL,
    Shape,
    clang_runs_the_index_outside_the_window,
    layout_project,
    tally_source,
    verdict_names_every_held_problem,
)

from leanc.backends.cbmc import run_cbmc
from leanc.backends.cbmc.operand_conversions import OPERAND_RULE_ID, SIGN_STILL_READ
from leanc.backends.cbmc.findings import FIX_THE_OPERANDS_FIRST, OPERAND_AGREEMENT, UNAPPLIED_FLAGS
from leanc.backends.cbmc.front_end_words import DIVERGENT_WORDS, FRONT_END_WORD_RULE_ID
from leanc.backends.cbmc.gate import CONSTANT_AGREEMENT, LAYOUT_AGREEMENT
from leanc.backends.cbmc.property_selection import SHOW_PROPERTIES_FLAG
from leanc.backends.cbmc.text_agreement import PROJECT_TEXT_RULE_ID, Agreement
from leanc.foundation.status import Outcome

pytestmark = [pytest.mark.usefixtures("needs_cbmc"), pytest.mark.usefixtures("needs_toolchain")]

REFUSED_FLAG = "-fshort-wchar"
ASSUMPTION = "mode + 1 > 0"
ENTRY = "int main(void)\n{\n"
ENUM_OBJECT = "    enum w_mode mode = nondet_bool() ? W_ON : W_OFF;\n"
UNCONVERTIBLE = "    __typeof__((enum w_mode)0 - 1) wide = 0; (void)(wide - 1 < 0);\n"
HARNESS_WITH_ENUM = HARNESS.replace(ENTRY, f"enum w_mode {{ W_OFF, W_ON }};\n{ENTRY}{ENUM_OBJECT}    LEANC_ASSUME({ASSUMPTION});\n")
UNCONVERTIBLE_HARNESS = HARNESS_WITH_ENUM.replace(ENUM_OBJECT, UNCONVERTIBLE + ENUM_OBJECT)
DROPPED_WORD = "static inline unsigned w_kept(void) { unsigned kept = 2; { long __pascal (kept); } return kept; }"
ENUM_HELPER = "enum w_kind { W_LOW, W_HIGH };\nstatic size_t w_pick(enum w_kind kind) { return kind + 1L > 0 ? kind : 9; }"
PROBE = 'LEANC_REACH("called");'
PROBE_AN_ENUM_BELOW_ZERO_REACHES = PROBE + ' if (mode - 1 > 1) { LEANC_REACH("wrapped"); }'
KIND_ASSUMPTION = "kind + 1 > 0"
GUARD_BOTH_TOOLS_READ = (
    f"void __VERIFIER_assume(int);\n{ENUM_HELPER.partition(chr(10))[0]}\n"
    f"static inline void w_kinds(enum w_kind kind) {{ __VERIFIER_assume({KIND_ASSUMPTION}); }}"
)
SLOT = "#if{test}\n#define W_SLOT 2\n#else\n#define W_SLOT 3\n#endif"
HARNESS_OWN_SYSTEM_TEXT = '# 1 "/usr/include/w_own.h" 3\ntypedef unsigned w_narrow __attribute__((mode(QI)));\n# 5 "{harness}"\n{entry}'


ENUM_KIND = "enum w_kind { W_LOW, W_HIGH };"
ONE_MEANING_TWO_SPELLINGS = (
    "#ifdef __clang__\nstatic inline\n#else\nstatic __inline__\n#endif\nint w_zero(void) { return 0; }"
)
SIZES_AROUND_ENUM_OPERANDS = (
    f"{ENUM_KIND}\nstatic unsigned char w_bytes[2];\nstatic size_t w_pick(enum w_kind kind) "
    "{ return kind + 1L > 0 ? sizeof(w_bytes[kind]) + sizeof -kind : sizeof w_bytes; }"
)
SIZE_OF_AN_ELEMENT = (
    "#include <stdarg.h>\nstatic va_list w_args[2];\n"
    "static size_t w_pick(enum w_kind kind) { return sizeof(w_args[kind]) / 6; }"
)
ELEMENT_FOR_BOTH_TOOLS = f"sizeof ( w_args [ kind ] ) at {SOURCE_FILE}:4 is 8 for CBMC and 24 for clang"
ASSERTED_ENUM = f"#include <assert.h>\n{ENUM_KIND}\nstatic size_t w_pick(enum w_kind kind) {{ assert(kind); return sizeof kind; }}"
ASSERTED_IN_THE_HARNESS = "    enum w_mode on = W_ON;\n    assert(on);\n"
STEP_OF_A_BIT_FIELD = "load.level += step"
RIGHT_BUT_NOT_CONVERTED = (
    f"{ENUM_KIND}\nstruct w_load {{ unsigned level : 3; }};\nstatic size_t w_pick(enum w_kind kind, int step) "
    f"{{ struct w_load load = {{0}}; {STEP_OF_A_BIT_FIELD}; return kind > -1 ? 9 : load.level - 1; }}"
)
SIZE_THE_SIGN_OF_AN_ENUM_DECIDES = Shape(
    f"{ENUM_KIND}\nstatic size_t w_pick(void) {{ return sizeof(char[(enum w_kind)0 - 1 > 0 ? 4 : 1]); }}", "w_pick()"
)


def _header_with(*lines: str) -> str:
    return PLAIN_HEADER.replace("#endif\n", "\n".join([*lines, "#endif\n"]))


def test_every_held_problem_is_named_where_the_run_would_pass(tmp_path):
    source = tally_source(UNION_TAIL, "32 - sizeof(struct w_frame)")
    ctx = layout_project(tmp_path, source=source, harness=UNCONVERTIBLE_HARNESS, flags=(REFUSED_FLAG,))
    res = run_cbmc(ctx)
    assert res.outcome is Outcome.ERROR, res.summary
    verdict_names_every_held_problem(res)
    assert "32 bytes for CBMC, 20 bytes for clang" in res.details[LAYOUT_AGREEMENT.detail_key]
    assert SIGN_STILL_READ in res.details[OPERAND_AGREEMENT.detail_key] and REFUSED_FLAG in res.details[UNAPPLIED_FLAGS.detail_key]
    assert "is 32 for CBMC and 20 for clang" in res.details[CONSTANT_AGREEMENT.detail_key]


def test_a_size_the_sign_of_an_enum_decides_is_an_enum_problem_and_a_constant_problem(tmp_path):
    shape = SIZE_THE_SIGN_OF_AN_ENUM_DECIDES
    assert clang_runs_the_index_outside_the_window(tmp_path, shape)
    res = run_cbmc(shape.project(tmp_path))
    assert res.outcome is Outcome.ERROR, res.summary
    verdict_names_every_held_problem(res)
    assert SIGN_STILL_READ in res.details[OPERAND_AGREEMENT.detail_key]
    assert "is 1 for CBMC and 4 for clang" in res.details[CONSTANT_AGREEMENT.detail_key]


def test_a_counterexample_under_an_operand_problem_names_the_problem(tmp_path):
    source = tally_source(RIGHT_BUT_NOT_CONVERTED, "w_pick(W_LOW, 1)")
    res = run_cbmc(layout_project(tmp_path, source=source))
    assert res.outcome is Outcome.FAIL, res.summary
    assert f"{SOURCE_FILE}:4: CBMC computes `{STEP_OF_A_BIT_FIELD}` with" in res.summary and FIX_THE_OPERANDS_FIRST in res.summary
    written_out = source.replace(STEP_OF_A_BIT_FIELD, "load.level = load.level + step")
    res = run_cbmc(layout_project(tmp_path / "written_out", source=written_out))
    assert res.outcome is Outcome.PASS, res.summary


def test_the_constant_check_reads_the_converted_text_and_places_its_files_like_the_raw_text(tmp_path):
    harness = HARNESS_WITH_ENUM.replace("LEANC_ASSUME(count <= 4)", "LEANC_ASSUME(count <= sizeof(table))")
    ctx = layout_project(tmp_path, source=tally_source(SIZES_AROUND_ENUM_OPERANDS, "w_pick(W_HIGH) - 5"), harness=harness)
    res = run_cbmc(ctx)
    assert res.outcome is Outcome.PASS, res.summary
    assert res.details["constants"] == {
        SOURCE_FILE: {"certified": 3, "not_compared": []},
        HARNESS_FILE: {"certified": 1, "not_compared": []},
    }
    checked = ctx.build_dir / "cbmc" / "constants" / "cbmc_check"
    for source, conversion in ((SOURCE_FILE, "w_bytes[((unsigned int)(kind))]"), (HARNESS_FILE, "((unsigned int)(mode)) + 1 > 0")):
        assert conversion in (checked / Path(source).with_suffix(".i")).read_text()


def test_an_asserted_enum_leaves_the_sizes_of_a_unit_comparable(tmp_path):
    harness = HARNESS_WITH_ENUM.replace(ENUM_OBJECT, ENUM_OBJECT + ASSERTED_IN_THE_HARNESS)
    res = run_cbmc(layout_project(tmp_path, source=tally_source(ASSERTED_ENUM, "w_pick(W_HIGH) - 4"), harness=harness))
    assert res.outcome is Outcome.PASS, res.summary
    assert {source: found["certified"] for source, found in res.details["constants"].items()} == {SOURCE_FILE: 1, HARNESS_FILE: 0}


@pytest.mark.parametrize(
    "agreement, header",
    [
        (Agreement.SAME_TOKENS, _header_with(ENUM_KIND)),
        (Agreement.SAME_IR, _header_with(ENUM_KIND, ONE_MEANING_TWO_SPELLINGS)),
    ],
    ids=["same tokens", "same IR"],
)
def test_a_size_next_to_a_converted_operand_is_compared_and_shown_as_the_project_spells_it(tmp_path, agreement, header):
    shape = Shape(SIZE_OF_AN_ELEMENT, "w_pick(W_LOW)", header=header)
    assert clang_runs_the_index_outside_the_window(tmp_path, shape)
    res = run_cbmc(shape.project(tmp_path))
    assert res.outcome is Outcome.ERROR, res.summary
    assert ELEMENT_FOR_BOTH_TOOLS in res.details[CONSTANT_AGREEMENT.detail_key]
    assert res.details["project_text"]["agreement"][SOURCE_FILE] == agreement.value
    assert any(unit.endswith("/verify_converted/src/w.i") for unit in res.details["argv"]["verify"])


def test_a_unit_whose_texts_differ_ends_before_the_constant_check(tmp_path):
    header = _header_with(ENUM_KIND, SLOT.format(test="def __clang__"))
    shape = Shape(SIZE_OF_AN_ELEMENT, "w_pick(W_LOW) * (W_SLOT - 1)", header=header)
    assert clang_runs_the_index_outside_the_window(tmp_path, shape)
    res = run_cbmc(shape.project(tmp_path))
    assert res.outcome is Outcome.INCONCLUSIVE, res.summary
    assert [problem["source"] for problem in res.details["project_text"]["problems"]] == [SOURCE_FILE]
    assert "constants" not in res.details and CONSTANT_AGREEMENT.detail_key not in res.details


def test_words_text_and_flags_are_named_in_one_inconclusive_verdict_and_the_enum_problem_is_kept(tmp_path):
    header = _header_with(DROPPED_WORD, SLOT.format(test="def __clang__"))
    source = tally_source("", "W_SLOT + 0 * w_kept()")
    ctx = layout_project(tmp_path, source=source, header=header, harness=UNCONVERTIBLE_HARNESS, flags=(REFUSED_FLAG,))
    res = run_cbmc(ctx)
    assert res.outcome is Outcome.INCONCLUSIVE, res.summary
    assert DIVERGENT_WORDS in res.summary and "__pascal" in res.summary and REFUSED_FLAG in res.summary
    assert [problem["source"] for problem in res.details["project_text"]["problems"]] == [SOURCE_FILE]
    assert SIGN_STILL_READ in res.details[OPERAND_AGREEMENT.detail_key]
    assert {FRONT_END_WORD_RULE_ID, PROJECT_TEXT_RULE_ID, OPERAND_RULE_ID} <= {item.rule_id for item in res.diagnostics}


def test_the_text_checks_read_the_text_without_the_inserted_conversions(tmp_path):
    source = tally_source(ENUM_HELPER, "w_pick(count == 4 ? W_LOW : W_HIGH)")
    res = run_cbmc(layout_project(tmp_path, source=source, harness=HARNESS_WITH_ENUM))
    assert res.outcome is Outcome.PASS, res.summary
    assert res.details["project_text"]["agreement"] == dict.fromkeys((SOURCE_FILE, HARNESS_FILE), Agreement.SAME_TOKENS.value)
    assert [text.partition(": ")[2] for text in res.details["harness_assumptions"]["assumptions"]] == [ASSUMPTION, "count <= 4"]
    assert all("/verify_converted/" in unit for unit in res.details["argv"]["verify"] if unit.endswith(".i"))


def test_the_probe_list_and_the_vacuity_run_read_the_converted_text(tmp_path):
    harness = HARNESS_WITH_ENUM.replace(PROBE, PROBE_AN_ENUM_BELOW_ZERO_REACHES)
    ctx = layout_project(tmp_path, source=tally_source(""), harness=harness)
    ctx.spec.verification.checks = []
    res = run_cbmc(ctx)
    assert res.outcome is Outcome.PASS, res.summary
    (listing,) = [run.argv for run in res.invocations if SHOW_PROPERTIES_FLAG in run.argv]
    listed, decided = ([part for part in argv if part.endswith(".i")] for argv in (listing, res.details["argv"]["vacuity"]))
    assert listed == decided and listed[-1].endswith(f"/vacuity_converted/{Path(HARNESS_FILE).with_suffix('.i')}")
    assert len(res.details["vacuity"]["properties"]) == 2


def test_an_assumption_in_a_converted_source_is_listed_as_the_project_spells_it(tmp_path):
    source = tally_source("static size_t w_pick(void) { w_kinds(W_HIGH); return 0; }", "w_pick()")
    res = run_cbmc(layout_project(tmp_path, source=source, header=_header_with(GUARD_BOTH_TOOLS_READ)))
    assert res.outcome is Outcome.PASS, res.summary
    assert any(unit.endswith("/verify_converted/src/w.i") for unit in res.details["argv"]["verify"])
    assert [text.partition(": ")[2] for text in res.details["editable_assumptions"]["assumptions"]] == [KIND_ASSUMPTION]


def test_a_harness_that_marks_its_own_text_as_a_system_header_never_passes(tmp_path):
    marked = HARNESS.replace(ENTRY, HARNESS_OWN_SYSTEM_TEXT.format(harness=HARNESS_FILE, entry=ENTRY))
    res = run_cbmc(layout_project(tmp_path, source=tally_source(""), harness=marked))
    assert res.outcome is Outcome.INCONCLUSIVE, res.summary
    assert res.details["front_end_words"] == []
    assert [problem["source"] for problem in res.details["project_text"]["problems"]] == [HARNESS_FILE]


def test_a_header_that_tests_a_define_cbmc_is_not_given_never_passes(tmp_path):
    header = _header_with(SLOT.format(test="def NDEBUG"))
    res = run_cbmc(layout_project(tmp_path, source=tally_source("", "W_SLOT"), header=header, flags=("-DNDEBUG",)))
    assert res.outcome is Outcome.INCONCLUSIVE, res.summary
    assert [problem["source"] for problem in res.details["project_text"]["problems"]] == [SOURCE_FILE]
