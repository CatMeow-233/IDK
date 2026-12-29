from __future__ import annotations

from pathlib import Path

import pytest
from native_replay_support import HEADER, SIMPLE, SOURCE, replay_project

from leanc.backends.cbmc import native_paths, run_cbmc
from leanc.backends.cbmc.assumptions import NATIVE_PATHS_ARE_EVIDENCE, NATIVE_PATHS_LABEL
from leanc.backends.cbmc.native_paths import (
    CALLS_IN_ANOTHER_ORDER, COMPARED, DETAIL_KEY, MISSING, MOST_RUNS, NO_ANSWER, NOT_COMPARED, NOT_REPLAYED, NOTHING_LOOKED_AT, OTHER_NUMBERS,
    RULE_ID,
)
from leanc.backends.cbmc.replay_request import NativeRun
from leanc.foundation.models import StageResult
from leanc.foundation.status import Outcome

UNWIND = 80
WHAT_THE_TOOLS_MAY_DO_DIFFERENTLY = """#include <limits.h>
#include <stdio.h>
#include <string.h>
enum shade { DARK, LIGHT = 3000000000u };
struct mark { unsigned flag : 1; signed char letter; bool set; };
enum __attribute__((packed)) opcode { NOP = 0x90, RET = 0xc3 };
struct step { enum opcode opcode; unsigned char operand; };
double nondet_double(void);
float nondet_float(void);
static int calls;
static int unset(void) { int never; return never; }
static int counted(void) { return ++calls; }
int main(void)
{
    int value = nondet_int();
    LEANC_ASSUME(value > 0 && value < 9);
    assert(twice(value) == value + value);
    struct step step = { nondet_uchar(), nondet_uchar() };
    LEANC_REACH("called");
    assert((step.opcode == RET) == (step.opcode == 195));
    double level = nondet_double();
    float narrow = nondet_float();
    assert(level == level || level != level);
    assert(level - level == 0.0 || level - level != 0.0);
    assert(narrow * 2.0f <= narrow + narrow || narrow != narrow);
    assert(-0.0 * value == 0.0);
    char *block = malloc(8);
    if (block == NULL)
        return 0;
    assert(block[1] == block[1]);
    block = realloc(block, 16);
    if (block == NULL)
        return 0;
    assert(block[12] == block[12]);
    char text[12];
    assert(snprintf(text, sizeof text, "%d", value) == 1 && strlen(text) == 1);
    assert(strcmp("a", "c") < 0 && memcmp("b", "a", 1) > 0);
    unsigned long wide = nondet_ulong();
    assert(wide == wide && ULONG_MAX - wide <= ULONG_MAX && LLONG_MIN < 0);
    struct mark mark = { nondet_bool(), nondet_char(), nondet_bool() };
    assert(mark.flag <= 1 && (mark.letter < 0 || mark.letter >= 0) && (mark.set == 0 || mark.set));
    enum shade shade = value > 4 ? LIGHT : DARK;
    assert(shade == LIGHT || shade == DARK);
    int here;
    assert(here == here && (unset() < 1000000 || counted() > 0));
    int so_far = counted();
    assert(so_far == calls);
    for (int i = 0; i < 70; i++)
        assert(i * value <= 69 * value);
    free(block);
    return 0;
}
"""
ONLY_IN_THE_BUILD = """#include "p.h"
static const double limits[3] = { 10.0, 250.0, 1e300 * 1e300 };
int twice(int value)
{
    union { double number; unsigned long bits; } change;
    change.number = limits[value % 3] - limits[2];
    return value * 2 + (int)(change.bits >> 63) * (value % 3 == 2);
}
"""


def compared(result: StageResult) -> dict:
    return result.details[DETAIL_KEY]


def statement(result: StageResult) -> str:
    return next(text for text in result.details["assumptions"] if text.startswith(NATIVE_PATHS_LABEL))


def test_cbmc_has_every_run_of_the_compiled_program(tmp_path, needs_toolchain):
    result = run_cbmc(replay_project(tmp_path, WHAT_THE_TOOLS_MAY_DO_DIFFERENTLY, unwind=UNWIND))
    assert result.outcome is Outcome.PASS, result.summary
    assert compared(result) == {COMPARED: MOST_RUNS, MISSING: 0}
    assert f"{MOST_RUNS} runs of the compiled program" in statement(result) and NATIVE_PATHS_ARE_EVIDENCE in statement(result)


CHANGES_TWO_MEMBERS_AT_ONCE = """#include "p.h"
struct totals { unsigned long sum; int count; };
struct summary { int high, count; };
int twice(int value)
{
    union { struct totals *p; unsigned long bits; } from, to;
    struct totals totals = {1, 0};
    struct summary summary = {value, value};
    from.p = &totals;
    to.bits = from.bits;
    *(struct summary *)((char *)to.p + 4) = summary;
    return totals.count + (int)(totals.sum >> 32);
}
"""


def test_the_runs_are_looked_for_in_the_text_that_was_judged(tmp_path, needs_toolchain):
    result = run_cbmc(replay_project(tmp_path, SIMPLE, CHANGES_TWO_MEMBERS_AT_ONCE))
    assert result.outcome is Outcome.PASS and {"stores", "pointers"} <= result.details["raw"].keys(), result.summary
    assert compared(result)[COMPARED] > 4 and compared(result)[MISSING] == 0
    (looked_for,) = [run for run in result.invocations if native_paths.RUNS_THE_HARNESS in run.argv]
    assert any(argument.endswith("vacuity_pointers/src/p.i") for argument in looked_for.argv)


SHARED_CHECKS = HEADER + """#include <assert.h>
static inline int own(int value) { assert(value != 3); return value; }
inline int shared(int value) { assert(value != 5); return value; }
"""
CHECKED_IN_THE_HEADER = """#include <string.h>
int main(void)
{
    char letter = nondet_char();
    LEANC_ASSUME(letter > 0 && letter != 5 && letter != 3);
    LEANC_REACH("called");
    assert(own(letter) == shared(letter));
    assert(strchr("ab", letter) != NULL || (letter != 'a' && twice(letter) == letter + letter));
    return 0;
}
"""


@pytest.mark.parametrize("flag", ["-funsigned-char", "-fsigned-char"])
def test_looks_in_shared_functions_and_unsigned_letters(flag, tmp_path, needs_toolchain):
    source = SOURCE + "extern inline int shared(int value);\nint unused(int value) { return own(value) + shared(value); }\n"
    header = SHARED_CHECKS + "int unused(int value);\n"
    result = run_cbmc(replay_project(tmp_path, CHECKED_IN_THE_HEADER, source, header, flags=(flag,)))
    assert result.outcome is Outcome.PASS, result.summary
    assert compared(result) == {COMPARED: MOST_RUNS, MISSING: 0}


OF_THE_LIBRARY = """#include <stdint.h>
#include <time.h>
int main(void)
{
    uint8_t letters[2] = { nondet_uchar(), 3 };
    div_t parts = div(letters[0], 7);
    struct timespec when = { letters[0], 5 };
    LEANC_REACH("called");
    assert(twice(parts.rem) == parts.rem + parts.rem && when.tv_nsec == 5);
    return 0;
}
"""


def test_types_that_only_the_library_declares_are_compared_too(tmp_path, needs_toolchain):
    result = run_cbmc(replay_project(tmp_path, OF_THE_LIBRARY))
    assert result.outcome is Outcome.PASS and compared(result) == {COMPARED: MOST_RUNS, MISSING: 0}, compared(result)
    looked_at = next((tmp_path / "run").rglob("native_paths/harness/h.i")).read_text()
    assert all(f"({code})" in looked_at for code in ("letters[1]", "parts.quot", "when.tv_nsec"))


def lost(result: StageResult) -> str:
    assert result.outcome is Outcome.INCONCLUSIVE and compared(result)[MISSING] > 0, result.summary
    (found,) = [item for item in result.diagnostics if item.rule_id == RULE_ID]
    assert found.message in result.summary and NATIVE_PATHS_ARE_EVIDENCE not in statement(result)
    return f"{found.location.file}:{found.location.line} {found.message}"


def test_a_value_that_only_the_compiled_program_computes_is_found(tmp_path, needs_toolchain):
    loose = SIMPLE.replace("assert(doubled == value + value);", "assert(doubled >= value + value);")
    found = lost(run_cbmc(replay_project(tmp_path, loose, ONLY_IN_THE_BUILD)))
    ends = [f"with nondet_int()={number} the compiled program runs to the end of the harness, and `doubled` is {2 * number + 1} " for number in (2, 5, 8)]
    assert any(text in found for text in ends) and found.startswith("harness/h.c:10 "), found


ERROR_CODES = {"OK": "0", "BROKEN": "2"}
WHAT_THE_HARNESS_SEES = {
    "a number that nothing sets": ("assert(state != BROKEN);\n    LEANC_REACH(\"called\");", "`state` is 1 at harness/h.c:"),
    "0 and -1": ("LEANC_REACH(\"called\");\n    assert(state == OTHER || state == OK);", "`state` is -1 at harness/h.c:"),
    "a buffer that nothing sets": ("char text[8];\n    LEANC_REACH(\"called\");\n    assert(state != BROKEN);", "`state` is 1 at harness/h.c:"),
    "a branch that CBMC does not take": ("if (state == OTHER)\n        assert(state != BROKEN);", "`state` is 1 at harness/h.c:"),
    "a branch that only CBMC takes": (
        "if (state != OTHER) {\n        LEANC_REACH(\"as it should be\");\n        assert(state == OK);\n    }",
        "the last number that Lean C compares there; CBMC has no run with this input that comes to the end with the same numbers",
    ),
}


@pytest.mark.parametrize("seen", WHAT_THE_HARNESS_SEES)
def test_a_wrong_number_is_found_whatever_else_the_harness_sees(seen, tmp_path, needs_toolchain):
    checked, said = WHAT_THE_HARNESS_SEES[seen]
    other = "-1" if "`state` is -1" in said else "1"
    start = "int main(void)\n{\n    int never;\n    int value = nondet_int();\n    LEANC_ASSUME(value >= 0 && value < 3);\n    LEANC_REACH(\"start\");\n"
    harness = f"enum {{ OK = 0, OTHER = {other}, BROKEN = 2 }};\n{start}    int state = twice(value);\n    {checked}\n    return 0;\n}}\n"
    source = ONLY_IN_THE_BUILD.replace("value * 2 + (int)(change.bits >> 63) * (value % 3 == 2)", f"value % 3 == 2 && change.bits >> 63 ? {other} : 0")
    assert said in lost(run_cbmc(replay_project(tmp_path, harness, source)))


def test_an_element_whose_type_a_typedef_names_is_compared(tmp_path, needs_toolchain):
    calls = "uint8_t kept[2] = { (uint8_t)twice((int)(nondet_uint() % 3)), 0 };\n    LEANC_REACH(\"called\");\n    assert(kept[1] == 0);"
    harness = f"#include <stdint.h>\nint main(void)\n{{\n    {calls}\n    return 0;\n}}\n"
    assert "`kept[0]` is 5 at harness/h.c:9; " in lost(run_cbmc(replay_project(tmp_path, harness, ONLY_IN_THE_BUILD)))


def test_the_same_numbers_with_another_input_are_another_run(tmp_path, needs_toolchain):
    harness = "int main(void)\n{\n    assert(twice((int)(nondet_uint() % 3)) < 2);\n    LEANC_REACH(\"called\");\n    return 0;\n}\n"
    source = ONLY_IN_THE_BUILD.replace("value * 2 + (int)(change.bits >> 63) * (value % 3 == 2)", "value == 2 ? (int)(change.bits >> 63) : value")
    found = lost(run_cbmc(replay_project(tmp_path, harness, source)))
    assert "`twice((int)(nondet_uint() % 3))` is 1 at harness/h.c:7; CBMC has no run with this input and this value" in found


READS_ONE_MORE = SIMPLE.replace("    return 0;", "    (void)nondet_int();\n    return 0;")


@pytest.mark.parametrize(
    ("change", "seen"),
    [
        (("value * 2;", "value * 2 + (value == 7);"), "with nondet_int()=7, "),
        (("value * 2;", "(__CPROVER_assume(value != 7), value * 2);"), "with nondet_int()=7, "),
        (("(void)nondet_int();", ""), "CBMC has no run with this input that comes to the end with the same numbers"),
    ],
)
def test_a_formula_that_lacks_one_run_is_noticed(change, seen, tmp_path, monkeypatch, needs_toolchain):
    written = native_paths.with_looks_in_the_harness

    def with_another_text(*arguments) -> tuple[str, ...]:
        units = written(*arguments)
        (at,) = [at for at, unit in enumerate(units[:2]) if change[0] in Path(unit).read_text(encoding="utf-8")]
        other = Path(units[at]).with_name("other.i")
        other.write_text(Path(units[at]).read_text(encoding="utf-8").replace(*change), encoding="utf-8")
        return (*units[:at], str(other), *units[at + 1 :])

    monkeypatch.setattr(native_paths, "with_looks_in_the_harness", with_another_text)
    assert seen in lost(run_cbmc(replay_project(tmp_path, READS_ONE_MORE)))


NO_NUMBER = "static void called(void) { LEANC_REACH(\"called\"); }\nint main(void) { twice(nondet_int() % 5); called(); return 0; }\n"
TWO_CALLS = SIMPLE.replace("    LEANC_REACH", "    int pair[1]; pair[nondet_int() * 0] = nondet_int();\n    LEANC_REACH")


@pytest.mark.parametrize(
    ("harness", "options", "why"),
    [
        (NO_NUMBER, {}, NOTHING_LOOKED_AT),
        (TWO_CALLS, {}, CALLS_IN_ANOTHER_ORDER),
        (SIMPLE, {"gates": ("compile", "cbmc")}, NOT_REPLAYED),
    ],
)
def test_a_pass_says_why_no_run_was_compared(harness, options, why, tmp_path, needs_toolchain):
    result = run_cbmc(replay_project(tmp_path, harness, **options))
    assert result.outcome is Outcome.PASS, result.summary
    assert compared(result) == {NOT_COMPARED: why} and why in statement(result)


@pytest.mark.parametrize(
    ("name", "value", "why"),
    [
        ("_share_s", lambda gate: 0.0, "more than a quarter of the CPU time"),
        ("LEAST_TIMEOUT_S", 0.0, "timed out"),
        ("looks_in_the_harness", lambda *_: [], OTHER_NUMBERS),
        ("ENTRY_POINT_OPTION", "--no-such-option", "failed with exit code"),
        ("ANSWER", native_paths.ANSWER.replace("[0-9]+", "[1-5]"), NO_ANSWER),
    ],
)
def test_a_comparison_that_cannot_be_made_changes_no_verdict(name, value, why, tmp_path, monkeypatch, needs_toolchain):
    monkeypatch.setattr(native_paths, name, value)
    if name == "LEAST_TIMEOUT_S":
        monkeypatch.setattr(native_paths, "COST_BESIDE_THE_VACUITY_RUN", 0.0)
        monkeypatch.setattr(native_paths, "_share_s", lambda gate: 0.0)
    result = run_cbmc(replay_project(tmp_path, SIMPLE))
    assert result.outcome is Outcome.PASS, result.summary
    assert why in compared(result)[NOT_COMPARED]


def run(value: int, is_copy: bool = True) -> NativeRun:
    return NativeRun(((1, value),), ((0, value),), is_copy)


def test_half_of_the_runs_come_from_cbmc_and_the_others_differ_most_from_them():
    own, copies = [run(number, is_copy=False) for number in range(2, 40)], [run(number) for number in (40, 41, 0, 42, 1 << 40, 43, 1, -1 % (1 << 64))]
    chosen = native_paths._runs_to_look_for([*own, *copies, *copies], 12)
    assert [found.looks[0][1] for found in chosen] == [2, 4, 8, 16, 32, 3, 0, 1 << 40, 1, -1 % (1 << 64), 5, 6]
    assert native_paths._runs_to_look_for([run(1), run(1)], 8) == [run(1)]


def test_two_inputs_that_are_equal_together_are_looked_for():
    every_pair = [NativeRun(((1, one), (1, other), (2, 1 << 20 | one)), ((0, 1),), True) for one in range(4) for other in range(4)]
    chosen = native_paths._runs_to_look_for([*every_pair[1:], every_pair[0]], 10)
    assert len({(run.inputs[0], run.inputs[1]) for run in chosen}) == 10 and every_pair[0] in chosen


def test_a_new_input_and_a_new_way_come_before_numbers_that_nothing_sets():
    unset = [NativeRun(((1, value),), ((0, value), (1, 1 << size), (2, 3 << size)), True) for size in range(4, 60) for value in (0, 1)]
    other_input, other_way = NativeRun(((1, 2),), ((0, 2),), True), NativeRun(((1, 0),), ((0, 0), (1, 16)), True)
    chosen = native_paths._runs_to_look_for([*unset, other_way, other_input], 4)
    assert {run.inputs for run in chosen[:3]} == {((1, value),) for value in range(3)} and chosen[3] == other_way
