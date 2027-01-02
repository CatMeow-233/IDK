from __future__ import annotations

import pytest
from native_replay_support import SIMPLE, replay_project
from record_layout_support import HARNESS, HARNESS_FILE, SOURCE_FILE, layout_project

from leanc.backends.approved_view import APPROVED_FILE_PROBLEMS
from leanc.backends.cbmc import run_cbmc
from leanc.backends.cbmc.assumptions import OWN_MODELS_TEXT
from leanc.backends.cbmc.execution import MAX_LISTED_ITEMS
from leanc.backends.cbmc.library_models import (
    DECLARED_WITH_ANOTHER_KIND_OF_TYPE, LIBRARY_MODEL_RULE_ID, LOCALE_CHANGED, MODEL_NOT_MEASURED, NOT_A_READ_OF_THE_TABLE, model_sections,
)
from leanc.backends.cbmc.program_inputs import BUILD_SUBDIR, LIBRARY_UNIT
from leanc.backends.cbmc.unknown_pointers import UNKNOWN_POINTERS_DETAIL
from leanc.foundation.models import StageResult
from leanc.foundation.reasons import Reason
from leanc.foundation.status import Outcome
from leanc.pipeline.reason_codes import stage_reason_codes

HEADER = (
    "#ifndef W_H\n#define W_H\n#include <stddef.h>\n{extra}"
    "unsigned w_tally(const unsigned char *table, size_t count);\n#endif\n"
)
SOURCE = (
    '#include "w.h"\n#include <stdio.h>\n#include <stdlib.h>\n#include <string.h>\n'
    "unsigned w_tally(const unsigned char *table, size_t count)\n{{\n"
    "    char text[5] = {{0}};\n    for (size_t i = 0; i < count && i < 4; i++) {{\n        text[i] = (char)table[i];\n    }}\n"
    "    {body}\n}}\n"
)
CONSTANT_INPUTS = "int __VERIFIER_nondet_int(void) { return 1; }\n_Bool __VERIFIER_nondet___CPROVER_bool(void) { return 0; }\n"
OWN_COMPARISON = "int strcmp(const char *left, const char *right) { return left != right; }\n"
SIGN_ONLY = 'int order = strcmp(text, "b");\n    return order == 0 ? 0 : order < 0 ? 1 : 2;'
MAGNITUDE = 'static const unsigned rank[3] = {1, 0, 2};\n    return rank[strcmp(text, "b") + 1];'
COMPARES_PADDING = "struct { char kind; int value; } left = {1, 2}, right = left;\n    return memcmp(&left, &right, sizeof left) != 0;"
LONG_LITERAL = 'return puts("a literal longer than the unwinding bound") < 0;'
UNTERMINATED = "text[4] = 'x';\n    return fputs(text, stdout) < 0;"
HEADER_CALL = "#include <locale.h>\n#define W_LOCALE(value) (setlocale((value), \"C\") != NULL)\n"
CHANGES_THE_LOCALE = "return W_LOCALE(text[0]) != 0;"
LOCALE_BODY = "char *setlocale(int category, const char *name) { static char given[2]; return category != 0 && name != NULL ? given : NULL; }\n"
LOCALE_LINE = 11
THREE_PROBLEMS = "size_t low = (size_t)table & 1;\n    low = low++ + 1;\n    return W_LOCALE(text[0]) != low;"
SMALL_STREAM = 'return fputs("x", (FILE *)(void *)text) < 0;'
UNCHECKED_BLOCK = (
    '#include "p.h"\n#include <errno.h>\n#include <stdlib.h>\nint twice(int value)\n{\n    errno = 0;\n    int *kept = malloc(sizeof *kept);\n'
    "    *kept = value;\n    value = *kept;\n    free(kept);\n    return value * 2;\n}\n"
)
KEEP = "#include <stddef.h>\nint twice(int value);\nvoid keep(unsigned *copy, const unsigned *words, size_t count);\n"
KEEPS_WORDS = (
    '#include "p.h"\n#include <string.h>\nint twice(int value)\n{\n    return value * 2;\n}\n'
    "void keep(unsigned *copy, const unsigned *words, size_t count)\n{\n    memcpy(copy, words, count * sizeof copy[0]);\n}\n"
)
ARRAYS_OF_THE_HARNESS = """int main(void)
{
    unsigned words[4] = {nondet_uint(), nondet_uint(), nondet_uint(), nondet_uint()}, copy[4] = {0};
    size_t count = nondet_size_t();
    LEANC_ASSUME(count >= 1 && count <= 4);
    keep(copy, words, count);
    LEANC_REACH("kept");
    assert(copy[count - 1] == 0 && twice(1) == 2);
    return 0;
}
"""
COPY_WHERE_A_PREDICATE_HOLDS = """unsigned *nondet_place(void);
int main(void)
{
    unsigned words[1] = {7}, copy[1] = {0}, other[1] = {0}, *place = nondet_place();
    if (nondet_bool()) {
        place = other;
    }
    if (__CPROVER_same_object(place, copy) && __CPROVER_POINTER_OFFSET(place) == 0) {
        keep(place, words, 1);
        LEANC_REACH("kept");
        assert(copy[0] == CLAIMED && twice(1) == 2);
    }
    return 0;
}
"""
CHARACTERS_AND_NUMBERS = {
    "an unsigned char": ("return isdigit((unsigned char)text[0]) ? 1 : 0;", Outcome.PASS),
    "a plain char": ("return isdigit(text[0]) ? 1 : 0;", Outcome.FAIL),
    "a class as an index": ("static const char kept[2] = {0};\n    return (unsigned)kept[isdigit((unsigned char)text[0])];", Outcome.FAIL),
    "a function as a value": ("int (*belongs)(int) = isspace;\n    return belongs((unsigned char)text[0]) != 0;", Outcome.PASS),
    "a number that is checked": (
        "static const char kept[4] = {0};\n    char *end;\n    errno = 0;\n    long value = strtol(text, &end, 10);\n"
        "    return errno == 0 && end != text && *end == 0 && value >= 0 && value < 4 ? (unsigned)kept[value] : 0;",
        Outcome.PASS,
    ),
    "a text without a number": ("static const char kept[1] = {0};\n    char *end;\n    (void)strtol(text, &end, 10);\n    return (unsigned)kept[end == text];", Outcome.FAIL),
    "a number that fits": ("static const char kept[2] = {0};\n    return (unsigned)kept[atoi(text) > 9999];", Outcome.PASS),
    "a base that does not exist": ("return strtoul(text, 0, 1) != 0;", Outcome.FAIL),
}
CHANGED_TABLE = (
    "((unsigned short *)*__ctype_b_loc())['1'] = 0;\n    const unsigned short *classes = *__ctype_b_loc();\n"
    "    return isdigit((unsigned char)text[0]) != 0 && &(*__ctype_b_loc())['1'] != classes;"
)
NO_LIBRARY_MODELS = {"own": [], "refused": []}


def _verified(tmp_path, body: str, *, extra: str = "", harness: str = HARNESS) -> StageResult:
    return run_cbmc(layout_project(tmp_path, source=SOURCE.format(body=body), header=HEADER.format(extra=extra), harness=harness))


def _library_unit(tmp_path):
    return tmp_path / "run" / "build" / BUILD_SUBDIR / LIBRARY_UNIT


def _model_runs(result: StageResult) -> dict[str, bool]:
    return {mode: any(argument.endswith(LIBRARY_UNIT) for argument in argv) for mode, argv in result.details["argv"].items()}


def test_a_program_without_such_a_call_gives_cbmc_the_same_input_as_before(tmp_path, needs_cbmc, needs_dwarfdump):
    result = _verified(tmp_path, "const char *last = strrchr(text, text[0]);\n    return strlen(last) > 2;")
    assert result.outcome is Outcome.PASS, result.summary
    assert result.details["library_models"] == NO_LIBRARY_MODELS and not _library_unit(tmp_path).exists()
    assert _model_runs(result) == {"verify": False, "vacuity": False, "coverage": False}
    assert not any(OWN_MODELS_TEXT in line for line in result.details["assumptions"])


def test_a_text_copied_over_itself_is_shown_at_the_call(tmp_path, needs_cbmc, needs_dwarfdump):
    result = _verified(tmp_path, "char copy[9] = \"abc\";\n    strcpy(copy + 1, copy);\n    return copy[0] != 0;")
    [failure] = result.failures
    line = (tmp_path / "proj" / SOURCE_FILE).read_text().split("\n").index("    strcpy(copy + 1, copy);") + 1
    assert (failure.description, failure.location.file, failure.location.line) == ("strcpy src/dst overlap", SOURCE_FILE, line)
    assert [found.rule_id for found in result.diagnostics if found.location == failure.location] == ["precondition_instance"]
    assert "A precondition of a C library function" in failure.explanation and "unwind" not in result.summary


def test_code_that_reads_the_sign_only_passes_with_the_own_model(tmp_path, needs_cbmc, needs_dwarfdump):
    result = _verified(tmp_path, SIGN_ONLY)
    assert result.outcome is Outcome.PASS, result.summary
    assert result.details["library_models"] == {"own": ["strcmp"], "refused": []}
    assert _library_unit(tmp_path).read_text() == model_sections()["strcmp"]
    assert _model_runs(result) == {"verify": True, "vacuity": True, "coverage": True}
    assert f"{OWN_MODELS_TEXT}: strcmp" in result.details["assumptions"]


@pytest.mark.parametrize(("body", "outcome"), CHARACTERS_AND_NUMBERS.values(), ids=CHARACTERS_AND_NUMBERS)
def test_characters_and_numbers_are_read_as_glibc_reads_them(tmp_path, needs_cbmc, needs_dwarfdump, body, outcome):
    result = _verified(tmp_path, body, extra="#include <ctype.h>\n#include <errno.h>\n")
    assert result.outcome is outcome, result.summary


def test_the_character_table_is_only_read_as_the_macros_read_it(tmp_path, needs_cbmc, needs_dwarfdump):
    result = _verified(tmp_path, CHANGED_TABLE, extra="#include <ctype.h>\n")
    assert result.outcome is Outcome.INCONCLUSIVE and NOT_A_READ_OF_THE_TABLE in result.summary, result.summary
    assert [call["location"]["line"] for call in result.details["library_models"]["refused"]] == [11, 12, 13]


def test_the_negated_result_of_a_comparison_does_not_overflow(tmp_path, needs_cbmc, needs_dwarfdump):
    result = _verified(tmp_path, "return -strcmp(text, \"b\") > 0;")
    assert result.outcome is Outcome.PASS, result.summary


@pytest.mark.parametrize("body, function", [(MAGNITUDE, "w_tally"), (UNTERMINATED, "fputs"), (SMALL_STREAM, "fputs")])
def test_code_the_c_library_breaks_is_a_counterexample(tmp_path, needs_cbmc, needs_dwarfdump, body, function):
    result = _verified(tmp_path, body)
    assert result.outcome is Outcome.FAIL, result.summary
    assert function in {failure.location.function for failure in result.failures if failure.kind == "counterexample"}


def test_an_input_function_the_harness_defines_does_not_choose_the_results_of_the_own_models(tmp_path, needs_cbmc, needs_dwarfdump):
    result = _verified(tmp_path, MAGNITUDE, harness=HARNESS + CONSTANT_INPUTS)
    assert result.outcome is Outcome.FAIL, result.summary
    assert result.details["library_models"]["own"] == ["strcmp"]


def test_a_literal_longer_than_the_unwinding_bound_can_be_printed(tmp_path, needs_cbmc, needs_dwarfdump):
    result = _verified(tmp_path, LONG_LITERAL)
    assert result.outcome is Outcome.PASS, result.summary
    assert result.details["library_models"]["own"] == ["puts"]


def test_a_body_the_harness_gives_a_library_function_stays(tmp_path, needs_cbmc, needs_dwarfdump):
    result = _verified(tmp_path, SIGN_ONLY, harness=HARNESS + OWN_COMPARISON)
    assert result.details["library_models"] == NO_LIBRARY_MODELS and not _library_unit(tmp_path).exists()
    assert result.outcome is Outcome.PASS, result.summary


@pytest.mark.parametrize(
    "body, function, parameters, call, outcome",
    [
        (MAGNITUDE, "strcmp", "const char *left, const char *right", 'strcmp("", "")', Outcome.FAIL),
        (COMPARES_PADDING, "memcmp", "const void *left, const void *right, size_t size", 'memcmp("", "", 1)', Outcome.INCONCLUSIVE),
    ],
    ids=["own model", "refused call"],
)
def test_a_static_function_of_the_harness_answers_no_call_of_the_editable_code(
    tmp_path, needs_cbmc, needs_dwarfdump, body, function, parameters, call, outcome
):
    static = f"#include <stddef.h>\nstatic int {function}({parameters}) {{ return left == right; }}\n"
    result = _verified(tmp_path, body, harness=static + HARNESS.replace("return 0;", f"return {call};"))
    assert result.outcome is outcome, result.summary
    assert result.details["library_models"]["own"] == [function]
    assert {call["location"]["file"] for call in result.details["library_models"]["refused"]} <= {SOURCE_FILE}


def test_a_copy_into_an_array_that_only_the_harness_has_reaches_its_last_word(tmp_path, needs_cbmc, needs_dwarfdump):
    result = run_cbmc(replay_project(tmp_path, ARRAYS_OF_THE_HARNESS, KEEPS_WORDS, KEEP, gates=("compile", "cbmc")))
    assert result.outcome is Outcome.FAIL and result.details["library_models"]["own"] == ["memcpy"], result.summary


@pytest.mark.parametrize("claimed", [0, 7])
def test_a_copy_that_cbmc_loses_is_refused_with_the_line_of_the_call(tmp_path, needs_cbmc, needs_dwarfdump, claimed):
    harness = COPY_WHERE_A_PREDICATE_HOLDS.replace("CLAIMED", str(claimed))
    result = run_cbmc(replay_project(tmp_path, harness, KEEPS_WORDS, KEEP, gates=("compile", "cbmc")))
    [pointer] = result.details[UNKNOWN_POINTERS_DETAIL]
    assert pointer == "the pointer that memcpy() gets in src/p.c:9 in keep()" and pointer in result.summary
    assert result.outcome is (Outcome.FAIL if claimed else Outcome.INCONCLUSIVE) and len(result.failures) == bool(claimed)
    assert result.details[APPROVED_FILE_PROBLEMS] == []


@pytest.mark.parametrize(("may_fail", "outcome"), [(True, Outcome.FAIL), (False, Outcome.PASS)])
def test_the_own_allocation_fails_where_the_spec_lets_it_fail(tmp_path, needs_cbmc, needs_dwarfdump, may_fail, outcome):
    result = run_cbmc(replay_project(tmp_path, SIMPLE, UNCHECKED_BLOCK, malloc_may_fail=may_fail))
    assert result.outcome is outcome and result.details["library_models"]["own"] == ["malloc"], result.summary


def test_a_function_whose_model_is_not_measured_is_refused_with_its_place(tmp_path, needs_cbmc, needs_dwarfdump):
    result = _verified(tmp_path, CHANGES_THE_LOCALE, extra=HEADER_CALL)
    assert result.outcome is Outcome.INCONCLUSIVE and f"{SOURCE_FILE}:{LOCALE_LINE}" in result.summary
    (refused,) = result.details["library_models"]["refused"]
    assert (refused["function"], refused["location"]["file"], refused["location"]["line"]) == ("setlocale", SOURCE_FILE, LOCALE_LINE)
    assert [item.location.line for item in result.diagnostics if item.rule_id == LIBRARY_MODEL_RULE_ID] == [LOCALE_LINE]
    (code,) = [code for code in stage_reason_codes(result) if code.code is Reason.UNMODELLED_CALLEE]
    assert code.location.line == LOCALE_LINE and code.detail.startswith("setlocale()")


@pytest.mark.parametrize(
    ("read", "undefined", "defined"),
    [
        ("isalpha((unsigned char)text[0]) != 0", f"setlocale() {LOCALE_CHANGED}", Outcome.INCONCLUSIVE),
        ("(unsigned)text[0] > 9", f"setlocale() is called; {MODEL_NOT_MEASURED}", Outcome.PASS),
    ],
    ids=["beside a class", "alone"],
)
def test_a_body_of_the_harness_does_not_change_the_locale_of_the_own_models(tmp_path, needs_cbmc, needs_dwarfdump, read, undefined, defined):
    body, extra = f"if (!W_LOCALE(text[0])) return 0;\n    return {read};", "#include <ctype.h>\n" + HEADER_CALL
    without_a_body = _verified(tmp_path / "undefined", body, extra=extra)
    assert without_a_body.outcome is Outcome.INCONCLUSIVE and undefined in without_a_body.summary, without_a_body.summary
    with_a_body = _verified(tmp_path / "defined", body, extra=extra, harness=HARNESS + LOCALE_BODY)
    assert with_a_body.outcome is defined and (undefined in with_a_body.summary) is (defined is not Outcome.PASS), with_a_body.summary


def test_a_library_function_with_a_wrong_floating_type_is_refused_at_its_declaration(tmp_path, needs_cbmc, needs_dwarfdump):
    source = 'extern float atoi(const char *);\n#include "w.h"\nunsigned w_tally(const unsigned char *table, size_t count)\n{\n    return count > 9 && atoi((const char *)table) > 0;\n}\n'
    result = run_cbmc(layout_project(tmp_path, source=source, header=HEADER.format(extra="")))
    assert result.outcome is Outcome.INCONCLUSIVE and f"{SOURCE_FILE}:1: atoi() {DECLARED_WITH_ANOTHER_KIND_OF_TYPE}" in result.summary


def test_a_refused_call_hides_no_other_problem(tmp_path, needs_cbmc, needs_dwarfdump):
    result = _verified(tmp_path, THREE_PROBLEMS, extra=HEADER_CALL)
    assert result.outcome is Outcome.INCONCLUSIVE, result.summary
    located = {(code.code, code.location.line) for code in stage_reason_codes(result)}
    assert located == {(Reason.UNMODELLED_CALLEE, LOCALE_LINE + 2), (Reason.GATE_INCONCLUSIVE, LOCALE_LINE + 1)}
    held = result.summary.partition(". Also: ")[2]
    assert f"{SOURCE_FILE}:{LOCALE_LINE}: `(size_t)table` uses an address as a number" in held


def test_the_summary_lists_the_first_refused_calls_and_the_details_all(tmp_path, needs_cbmc, needs_dwarfdump):
    body = "\n    ".join(f"if (W_LOCALE(text[{value % 5}]) == {value}) return 1;" for value in range(MAX_LISTED_ITEMS + 2)) + "\n    return 0;"
    result = _verified(tmp_path, body, extra=HEADER_CALL)
    assert result.outcome is Outcome.INCONCLUSIVE and result.summary.count("setlocale() is called") == MAX_LISTED_ITEMS
    assert "2 more library call(s) refused" in result.summary
    assert len(result.details["library_models"]["refused"]) == MAX_LISTED_ITEMS + 2


def test_the_harness_is_held_to_the_same_rule_and_a_counterexample_still_wins(tmp_path, needs_cbmc, needs_dwarfdump):
    harness = HARNESS.replace("return 0;", 'setlocale(LC_ALL, "C");\n    return 0;').replace("#include", "#include <locale.h>\n#include", 1)
    refused = _verified(tmp_path / "pass", SIGN_ONLY, harness=harness)
    assert refused.outcome is Outcome.INCONCLUSIVE
    (problem,) = refused.details[APPROVED_FILE_PROBLEMS]
    assert problem in refused.summary and problem.startswith(HARNESS_FILE)
    result = _verified(tmp_path / "fail", MAGNITUDE, harness=harness)
    assert result.outcome is Outcome.FAIL and "setlocale()" in result.summary and HARNESS_FILE in result.summary
