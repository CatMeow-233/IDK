from __future__ import annotations

import pytest
from native_replay_support import GATES, SIMPLE, SOURCE, replay_project

from leanc.backends.cbmc import run_cbmc
from leanc.backends.cbmc.findings import COUNTEREXAMPLES_NATIVELY, DOES_NOT_FAIL_NATIVELY, FAILS_NATIVELY
from leanc.backends.cbmc.native_replay import CONTRADICTION, FINISHED, RULE_ID
from leanc.foundation.models import StageResult
from leanc.foundation.status import Outcome


def twice(computed: str) -> str:
    return SOURCE.replace("return value * 2;", computed).replace('#include "p.h"', '#include <limits.h>\n#include <stdlib.h>\n#include "p.h"')


RETURNED_PARAMETER = """#include "p.h"
struct pair { int first, second; };
static const int *second_of(struct pair pair)
{
    return &pair.second;
}
int twice(int value)
{
    struct pair pair = {value, value * 2};
    return *second_of(pair);
}
"""
UNSET = twice("int unset;\n    return value * 2 + (unset == 77);")
UNTIL_SEVEN = twice("return value * 2 + (value == 7);")
BYTES_OF_REALLOC = twice("char *room = realloc(NULL, 2);\n    int wrong = room != NULL && room[1] == 77;\n    free(room);\n    return value * 2 + wrong;")
LEAK = twice("int *room = malloc(sizeof *room);\n    if (value != 7)\n        free(room);\n    return value * 2;")
UNSIGNED = twice("unsigned many = (unsigned)value * 1000000000u;\n    return value * 2 + (many == 1);")
NARROWED = twice("signed char low = (signed char)(value * 40);\n    (void)low;\n    return value * 2;")
TOO_LARGE = twice("int most = INT_MAX - 6 + value;\n    (void)most;\n    return value * 2;")
PAST_A_MEMBER = twice("struct { int room[4], next; } all = {0};\n    int *first = all.room;\n    first[value % 5] = 1;\n    return value * 2;")
PAST_THE_LAST_ARRAY = twice("struct { int next, room[4]; } all[2] = {{0}}, *at = all;\n    at->room[value % 5] = 1;\n    return value * 2;")
IN_AN_OPEN_LAST_ARRAY = twice(
    "struct text { int length; char at[1]; } *text = malloc(sizeof *text + 4);\n    if (text != NULL)\n        text->at[value % 5] = 1;\n"
    "    free(text);\n    return value * 2;"
)
INFINITE = twice("double most = 1e308 * value;\n    (void)most;\n    return value * 2;")
IN_THE_HARNESS = SIMPLE.replace("return 0;", "int most = 2147483640 + value;\n    (void)most;\n    return 0;")


def failed(result: StageResult) -> dict:
    assert result.outcome is Outcome.FAIL, result.summary
    return result.details[COUNTEREXAMPLES_NATIVELY]


@pytest.mark.parametrize(
    ("source", "gates", "fails", "said"),
    [
        (UNSET, GATES, False, DOES_NOT_FAIL_NATIVELY),
        (UNTIL_SEVEN, GATES, True, FAILS_NATIVELY),
        (UNTIL_SEVEN, ("compile", "cbmc"), None, ""),
        (BYTES_OF_REALLOC, GATES, None, ""),
    ],
)
def test_a_counterexample_says_what_the_compiled_program_does_with_its_inputs(source, gates, fails, said, tmp_path, needs_toolchain):
    result = run_cbmc(replay_project(tmp_path, SIMPLE, source, gates=gates))
    (failure,) = result.failures
    assert failed(result) == ({} if fails is None else {failure.property_id: fails})
    assert failure.explanation.endswith(said) and (DOES_NOT_FAIL_NATIVELY in result.summary) == (fails is False)
    assert FAILS_NATIVELY not in result.summary


@pytest.mark.parametrize(
    ("check", "harness", "source", "fails"),
    [
        ("memory-leak", SIMPLE, LEAK, None),
        ("unsigned-overflow", SIMPLE, UNSIGNED, None),
        ("conversion", SIMPLE, NARROWED, None),
        ("float-overflow", SIMPLE, INFINITE, None),
        ("bounds", SIMPLE, PAST_A_MEMBER, None),
        ("signed-overflow", IN_THE_HARNESS, SOURCE, None),
        ("signed-overflow", SIMPLE, TOO_LARGE, True),
        ("bounds", SIMPLE, PAST_THE_LAST_ARRAY, True),
    ],
)
def test_a_check_that_no_native_run_makes_is_not_called_one_that_holds(check, harness, source, fails, tmp_path, needs_toolchain):
    result = run_cbmc(replay_project(tmp_path, harness, source, checks=[check]))
    replayed, (failure,) = failed(result), result.failures
    assert replayed == ({} if fails is None else {failure.property_id: fails}), failure.description
    assert DOES_NOT_FAIL_NATIVELY not in failure.explanation + result.summary


def test_the_last_array_of_a_struct_may_be_open_in_the_compiled_program_too(tmp_path, needs_toolchain):
    result = run_cbmc(replay_project(tmp_path, SIMPLE, IN_AN_OPEN_LAST_ARRAY, checks=["bounds"]))
    assert result.outcome is Outcome.PASS and FINISHED in [run.exit_code for run in result.invocations if run.tool == RULE_ID], result.summary


def test_a_failure_that_inlining_hides_fails_natively(tmp_path, needs_toolchain):
    result = run_cbmc(replay_project(tmp_path, SIMPLE, RETURNED_PARAMETER, flags=("-O1",)))
    assert failed(result) and all(failed(result).values()) and DOES_NOT_FAIL_NATIVELY not in result.summary, result.summary
    assert [run.exit_code for run in result.invocations if run.tool == RULE_ID] == [FINISHED, CONTRADICTION]


UNSET_CLAIM, SEVEN_CLAIM = "assert(doubled <= value + value + 1);", "assert(doubled != 15);"


@pytest.mark.parametrize("claims", [(UNSET_CLAIM, SEVEN_CLAIM), (SEVEN_CLAIM, UNSET_CLAIM)])
def test_every_counterexample_is_replayed_by_itself(claims, tmp_path, needs_toolchain):
    source = twice("int unset;\n    return value * 2 + (value == 7) + (unset == 77 ? 100 : 0);")
    harness = SIMPLE.replace("assert(doubled == value + value);", "\n    ".join(claims))
    result = run_cbmc(replay_project(tmp_path, harness, source))
    assert failed(result) == {f"main.assertion.{number}": claim == SEVEN_CLAIM for number, claim in enumerate(claims, 1)}
