from __future__ import annotations

import pytest
from record_layout_support import (
    HARNESS,
    HARNESS_FILE,
    PLAIN_HEADER,
    SOURCE_FILE,
    layout_project,
    tally_source,
    verdict_names_every_held_problem,
)

from leanc.backends.cbmc import run_cbmc
from leanc.backends.cbmc.enum_conversions import ENUM_RULE_ID, SIGN_STILL_READ
from leanc.backends.cbmc.findings import UNAPPLIED_FLAGS
from leanc.backends.cbmc.front_end_words import DIVERGENT_WORDS, FRONT_END_WORD_RULE_ID
from leanc.backends.cbmc.gate import ENUM_AGREEMENT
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
SLOT = "#if{test}\n#define W_SLOT 2\n#else\n#define W_SLOT 3\n#endif"
HARNESS_OWN_SYSTEM_TEXT = '# 1 "/usr/include/w_own.h" 3\ntypedef unsigned w_narrow __attribute__((mode(QI)));\n# 5 "{harness}"\n{entry}'


def _header_with(*lines: str) -> str:
    return PLAIN_HEADER.replace("#endif\n", "\n".join([*lines, "#endif\n"]))


def test_every_held_problem_is_named_where_the_run_would_pass(tmp_path):
    ctx = layout_project(tmp_path, source=tally_source(""), harness=UNCONVERTIBLE_HARNESS, flags=(REFUSED_FLAG,))
    res = run_cbmc(ctx)
    assert res.outcome is Outcome.ERROR, res.summary
    verdict_names_every_held_problem(res)
    assert SIGN_STILL_READ in res.details[ENUM_AGREEMENT.detail_key] and REFUSED_FLAG in res.details[UNAPPLIED_FLAGS.detail_key]


def test_words_text_and_flags_are_named_in_one_inconclusive_verdict_and_the_enum_problem_is_kept(tmp_path):
    header = _header_with(DROPPED_WORD, SLOT.format(test="def __clang__"))
    source = tally_source("", "W_SLOT + 0 * w_kept()")
    ctx = layout_project(tmp_path, source=source, header=header, harness=UNCONVERTIBLE_HARNESS, flags=(REFUSED_FLAG,))
    res = run_cbmc(ctx)
    assert res.outcome is Outcome.INCONCLUSIVE, res.summary
    assert DIVERGENT_WORDS in res.summary and "__pascal" in res.summary and REFUSED_FLAG in res.summary
    assert [problem["source"] for problem in res.details["project_text"]["problems"]] == [SOURCE_FILE]
    assert SIGN_STILL_READ in res.details[ENUM_AGREEMENT.detail_key]
    assert {FRONT_END_WORD_RULE_ID, PROJECT_TEXT_RULE_ID, ENUM_RULE_ID} <= {item.rule_id for item in res.diagnostics}


def test_the_text_checks_read_the_text_without_the_inserted_conversions(tmp_path):
    source = tally_source(ENUM_HELPER, "w_pick(count == 4 ? W_LOW : W_HIGH)")
    res = run_cbmc(layout_project(tmp_path, source=source, harness=HARNESS_WITH_ENUM))
    assert res.outcome is Outcome.PASS, res.summary
    assert res.details["project_text"]["agreement"] == dict.fromkeys((SOURCE_FILE, HARNESS_FILE), Agreement.SAME_TOKENS.value)
    assert [text.partition(": ")[2] for text in res.details["harness_assumptions"]["assumptions"]] == [ASSUMPTION, "count <= 4"]
    assert all("/verify_converted/" in unit for unit in res.details["argv"]["verify"] if unit.endswith(".i"))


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
