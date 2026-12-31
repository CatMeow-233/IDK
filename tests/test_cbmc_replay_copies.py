from __future__ import annotations

import struct
from pathlib import Path

import pytest
from native_replay_support import BIASED_HEADER, BIASED_SOURCE, HEADER, OWN_END, SIMPLE, SOURCE, replay_project, replayed, statement

from leanc.backends.cbmc import argv, native_replay, run_cbmc
from leanc.backends.cbmc.native_replay import (
    CHANGED_COPIES, CONTRADICTION, FINISHED, MAX_RUNS_CUT_SHORT, NO_RESULT, NOT_STARTED, STOPPED_BECAUSE,
)
from leanc.backends.cbmc.replay_inputs import HEADER as RECORD
from leanc.backends.cbmc.replay_inputs import InputKind, InputSites, Place, ReplayInputs
from leanc.backends.cbmc.replay_request import (
    MAX_PATHS,
    MAX_REQUEST_BYTES,
    NO_VALUE_SHOWN,
    ReplayLimits,
    RunEndings,
    constants_spelled_in,
    listed_values,
    paths_that_fit,
    replay_request,
    run_endings,
)
from leanc.foundation.models import StageResult
from leanc.foundation.status import Outcome
from leanc.toolchain.context import BackendContext

WIDE = OWN_END + SIMPLE.replace("value > 0 && value < 9", "value > 0 && value < 100000")
SPECIAL = 7001
ALLOCATION_FAILED = 66
SOURCE_START = '#include "p.h"\n#include <stdlib.h>\n#include <string.h>\n'
ACTS_ON_ONE_VALUE = SOURCE_START + f"int twice(int value)\n{{\n    if (value == {SPECIAL}) {{ACT}}\n    return value * 2;\n}}\n"
WRONG_FOR_ONE_VALUE = BIASED_SOURCE.replace("value == 7", f"value == {SPECIAL}")
NEVER_ENDS = "while (BIAS != 0) { }"
ENDS_LIKE_A_FINISHED_RUN = f"if (BIAS != 0) exit({FINISHED});"
ENDS_LIKE_A_CONTRADICTION = f"if (BIAS != 0) exit({CONTRADICTION});"
ABORTS = "if (BIAS != 0) abort();"
LEAVES_THE_INPUT_OUT = "if (BIAS != 0) exit(0);"
FILLS_THE_MEMORY = "if (BIAS != 0) { for (;;) { char *room = malloc(1 << 24); if (room != NULL) memset(room, 1, 1 << 24); } }"


def with_wide_inputs(tmp_path: Path, act: str) -> BackendContext:
    return replay_project(tmp_path, WIDE, ACTS_ON_ONE_VALUE.replace("{ACT}", act), BIASED_HEADER)


def copies(result: StageResult) -> dict:
    assert result.outcome is Outcome.PASS, result.summary
    return replayed(result)["changed_copies"]


def endings_printed(ctx: BackendContext) -> str:
    (printed,) = (ctx.run_dir / "logs").glob("*cbmc-native_replay.stdout.txt")
    return printed.read_text(encoding="utf-8")


@pytest.fixture
def without_a_path_for_each_condition(monkeypatch):
    monkeypatch.setattr(argv, "EVERY_CONDITION", ())


def test_a_changed_copy_finds_a_value_that_has_no_path_of_its_own(tmp_path, needs_toolchain, without_a_path_for_each_condition):
    ctx = replay_project(tmp_path, WIDE, WRONG_FOR_ONE_VALUE, BIASED_HEADER)
    result = run_cbmc(ctx)
    assert result.outcome is Outcome.INCONCLUSIVE, result.summary
    shown = native_replay.CHANGED_COPY.format(values=f"nondet_int()={SPECIAL}")
    assert shown in result.summary and "doubled == value + value" in result.summary
    assert run_endings(endings_printed(ctx)).codes[-1] == CONTRADICTION and replayed(result) is None


SPREAD_OVER_TWO_FUNCTIONS = SOURCE_START + """static unsigned mixed(unsigned code) { return code * 2654435761u; }
static unsigned top(unsigned code) { return code >> 12; }
int twice(int value) { return value * 2 + (top(mixed((unsigned)value)) == 123456 ? BIAS : 0); }
"""
COMPUTED = SOURCE_START + f"""int twice(int value)
{{
    unsigned mixed = (unsigned)value;
    mixed ^= mixed >> 7;
    return value * 2 + (mixed == {SPECIAL ^ SPECIAL >> 7}u ? BIAS : 0);
}}
"""


def test_a_copy_finds_the_one_value_for_which_a_comparison_of_a_computed_value_holds(
    tmp_path, needs_toolchain, without_a_path_for_each_condition
):
    ctx = replay_project(tmp_path, WIDE, COMPUTED, BIASED_HEADER)
    result = run_cbmc(ctx)
    assert result.outcome is Outcome.INCONCLUSIVE and f"nondet_int()={SPECIAL}" in result.summary, result.summary
    assert endings_printed(ctx).split("\n")[0].endswith(f"{CONTRADICTION}c ")


IN_THE_HARNESS_ONLY = f"""unsigned mixed = (unsigned)value;
    mixed ^= mixed >> 7;
    assert(mixed != {SPECIAL ^ SPECIAL >> 7}u || doubled == value + value);"""


@pytest.mark.parametrize("option, outcome", [((), Outcome.INCONCLUSIVE), ((native_replay.NO_INLINING,), Outcome.PASS)])
def test_a_comparison_that_inlining_makes_from_two_functions_is_followed(
    option, outcome, tmp_path, monkeypatch, needs_toolchain, without_a_path_for_each_condition
):
    monkeypatch.setattr(native_replay, "REPORTS_COMPARISONS", (*native_replay.REPORTS_COMPARISONS, *option))
    result = run_cbmc(replay_project(tmp_path, WIDE.replace("100000", "1000000000"), SPREAD_OVER_TWO_FUNCTIONS, BIASED_HEADER))
    assert result.outcome is outcome, result.summary


def test_a_comparison_that_only_the_harness_makes_is_followed(tmp_path, needs_toolchain):
    harness = WIDE.replace("assert(doubled == value + value);", IN_THE_HARNESS_ONLY)
    result = run_cbmc(replay_project(tmp_path, harness, BIASED_SOURCE.replace("value == 7 ? BIAS : 0", "BIAS"), BIASED_HEADER))
    assert result.outcome is Outcome.INCONCLUSIVE and f"nondet_int()={SPECIAL}" in result.summary, result.summary


def test_the_scope_says_how_many_copies_follow_a_comparison(tmp_path, needs_toolchain):
    result = run_cbmc(replay_project(tmp_path, SIMPLE))
    chosen = copies(result)["from_comparisons"]
    assert 0 < chosen <= CHANGED_COPIES // 2
    assert f"({chosen} of the copies started were chosen from the comparisons that the program made)" in statement(result)


def test_two_equal_runs_give_the_same_result(tmp_path, needs_toolchain):
    contexts = [replay_project(tmp_path / name, SIMPLE) for name in ("first", "second")]
    counted = [copies(run_cbmc(ctx)) for ctx in contexts]
    assert counted[0] == counted[1] and counted[0]["inputs"] == CHANGED_COPIES
    assert counted[0]["not_completed"].keys() == {STOPPED_BECAUSE[62]}
    assert endings_printed(contexts[0]) == endings_printed(contexts[1])


@pytest.mark.parametrize(
    "act, how", [(ENDS_LIKE_A_FINISHED_RUN, f"exit status {FINISHED}"), (ENDS_LIKE_A_CONTRADICTION, f"exit status {CONTRADICTION}"), (ABORTS, "signal 6")]
)
def test_a_copy_that_ends_the_compiled_program_with_a_failure_is_a_contradiction(act, how, tmp_path, monkeypatch, needs_toolchain):
    monkeypatch.setattr(native_replay, "constants_spelled_in", lambda texts: [SPECIAL])
    result = run_cbmc(with_wide_inputs(tmp_path, act))
    assert result.outcome is Outcome.INCONCLUSIVE and f"nondet_int()={SPECIAL}" in result.summary, result.summary
    assert result.summary.endswith(f"the compiled program ends before the end of the harness with {how}")


def test_a_copy_that_ends_before_the_end_of_main_has_no_result_and_the_others_do(tmp_path, monkeypatch, needs_toolchain):
    monkeypatch.setattr(native_replay, "constants_spelled_in", lambda texts: [SPECIAL])
    result = run_cbmc(with_wide_inputs(tmp_path, LEAVES_THE_INPUT_OUT))
    stopped = copies(result)["not_completed"]
    assert stopped[NO_RESULT] > MAX_RUNS_CUT_SHORT and NOT_STARTED not in stopped
    assert sum(stopped.values()) < copies(result)["inputs"] and f"{stopped[NO_RESULT]}: {NO_RESULT}" in statement(result)


@pytest.mark.parametrize("act", [NEVER_ENDS, FILLS_THE_MEMORY])
def test_no_copy_is_started_after_three_that_were_cut_short(act, tmp_path, monkeypatch, needs_toolchain):
    monkeypatch.setattr(native_replay, "constants_spelled_in", lambda texts: [SPECIAL])
    monkeypatch.setattr(native_replay, "RUN_LIMIT_S", 1.0)
    result = run_cbmc(with_wide_inputs(tmp_path, act))
    of_copies, of_cbmc = copies(result)["not_completed"], replayed(result)["not_completed"]
    assert of_copies[NO_RESULT] + of_cbmc.get(NO_RESULT, 0) == MAX_RUNS_CUT_SHORT and of_copies[NOT_STARTED] > 0


def test_an_input_that_never_ends_does_not_hide_the_contradiction_of_a_copy(tmp_path, monkeypatch, needs_toolchain):
    monkeypatch.setattr(native_replay, "RUN_LIMIT_S", 0.5)
    source = WRONG_FOR_ONE_VALUE.replace("    return", f"    if (value == 70 * 701) {NEVER_ENDS}\n    return")
    two_paths = 'if (value == 70 * 701) {\n        LEANC_REACH("never ends");\n    } else {\n        LEANC_REACH("ends");\n    }\n    '
    harness = WIDE.replace('LEANC_REACH("called")', two_paths + 'LEANC_REACH("called")')
    ctx = replay_project(tmp_path, harness, source, BIASED_HEADER)
    result = run_cbmc(ctx)
    codes = run_endings(endings_printed(ctx)).codes
    assert result.outcome is Outcome.INCONCLUSIVE and f"nondet_int()={SPECIAL}" in result.summary
    assert codes[-1] == CONTRADICTION and native_replay.NO_RESULT_CODE in codes


WARNED_ABOUT_AN_ALLOCATION = """
    size_t size = nondet_size_t();
    LEANC_ASSUME(size == 1 || size == (size_t)1 << 46);
    char *room = malloc(size);
    if (size > 1) {
        LEANC_REACH("too large for the machine");
    }
"""


def test_a_report_is_read_without_the_warnings_of_earlier_runs(tmp_path, needs_toolchain):
    harness = WIDE.replace("int main(void)\n{\n", "int main(void)\n{" + WARNED_ABOUT_AN_ALLOCATION).replace("return 0", "free(room);\n    return 0")
    ctx = replay_project(tmp_path, harness, WRONG_FOR_ONE_VALUE, BIASED_HEADER)
    result = run_cbmc(ctx)
    assert "fails the check `doubled == value + value` at harness/h.c:" in result.summary
    assert ALLOCATION_FAILED in run_endings(endings_printed(ctx)).codes


OPEN_LOOP = """struct item { _Bool used; char letter; const char *name; double weight; };
struct item nondet_item(void);
int main(void)
{
    struct item *kept = malloc(sizeof *kept);
    unsigned count = nondet_uint();
    LEANC_ASSUME(count <= 4 && kept->used <= 1);
    int sum = 0;
    for (unsigned i = 0; i < count; i++) {
        struct item next = nondet_item();
        _Bool wanted;
        LEANC_ASSUME(next.name == NULL);
        sum += (next.used ? 1 : 0) + (wanted ? 1 : 0) + (next.weight != next.weight);
    }
    int doubled = twice(sum);
    LEANC_REACH("called");
    assert(doubled >= 0 && doubled <= 24);
    free(kept);
    return 0;
}
"""


def test_copies_keep_the_types_of_their_values_and_may_read_more_of_them(tmp_path, needs_toolchain):
    result = run_cbmc(replay_project(tmp_path, OPEN_LOOP))
    assert copies(result)["not_completed"].keys() == {STOPPED_BECAUSE[62]}
    assert sum(copies(result)["not_completed"].values()) < CHANGED_COPIES


STRUCT_AND_ARRAY = """#include <stdbool.h>
#include <stddef.h>
struct item { bool used; int value; };
int count(const struct item *items, size_t n);
int sum(const int *values, size_t n);
"""
COUNT_AND_SUM = """int count(const struct item *items, size_t n) { int c = 0; for (size_t i = 0; i < n; i++) c += items[i].used ? 1 : 0; return c; }
int sum(const int *values, size_t n) { unsigned s = 0; for (size_t i = 0; i < n; i++) s += (unsigned)values[i]; return (int)(s & 7); }
"""
ONE_KIND_OF_MEMORY_BEFORE_ANOTHER = """
    int *history = NULL;
    if (nondet_bool()) {
        history = malloc(4 * sizeof *history);
        assert(sum(history, 4) >= 0);
    }
    struct item *item = malloc(sizeof *item);
    assert(count(item, 1) <= 1);
    free(item);
    free(history);"""
ONE_KIND_OF_MEMORY_OR_ANOTHER = """
    if (nondet_bool()) {
        int *history = malloc(4 * sizeof *history);
        assert(sum(history, 4) >= 0);
        free(history);
    } else {
        struct item *items = malloc(2 * sizeof *items);
        assert(count(items, 2) <= 2);
        free(items);
    }"""
A_STRUCT_BEFORE_A_STRUCT_WITH_A_BOOL = """
    if (nondet_int() == 0) {
        struct { int number; double weight; } *other = malloc(sizeof *other);
        other->number = 1;
        free(other);
    }
    struct item *item = malloc(sizeof *item);
    assert(count(item, 1) <= 1);
    free(item);"""


@pytest.mark.parametrize(
    "body", [ONE_KIND_OF_MEMORY_BEFORE_ANOTHER, ONE_KIND_OF_MEMORY_OR_ANOTHER, A_STRUCT_BEFORE_A_STRUCT_WITH_A_BOOL]
)
def test_memory_of_malloc_with_the_bytes_of_another_type_is_no_finding(body, tmp_path, needs_toolchain):
    harness = f'int main(void)\n{{{body}\n    LEANC_REACH("end");\n    assert(twice(1) == 2);\n    return 0;\n}}\n'
    result = run_cbmc(replay_project(tmp_path, harness, SOURCE + COUNT_AND_SUM, HEADER + STRUCT_AND_ARRAY))
    assert copies(result)["not_completed"].keys() == {native_replay.IMPOSSIBLE_BOOL}
    assert f"and {CHANGED_COPIES - copies(result)['not_completed'][native_replay.IMPOSSIBLE_BOOL]} of {CHANGED_COPIES} copies" in statement(result)


UNSET_BOOL = """
    struct item *item = malloc(sizeof *item + 2);
    LEANC_ASSUME(((unsigned char *)item)[0] > 1);
    assert(count(item, 1) <= 1);
    free(item);"""


def test_a_bool_the_harness_leaves_unset_is_refused_with_its_remedy(tmp_path, needs_toolchain):
    harness = f'int main(void)\n{{{UNSET_BOOL}\n    LEANC_REACH("end");\n    assert(twice(1) == 2);\n    return 0;\n}}\n'
    result = run_cbmc(replay_project(tmp_path, harness, SOURCE + COUNT_AND_SUM, HEADER + STRUCT_AND_ARRAY))
    assert result.outcome is Outcome.INCONCLUSIVE and result.summary.endswith(native_replay.BOOL_REMEDY), result.summary


MOCKED_SYSTEM = """#include <time.h>
#include <unistd.h>
int clock_gettime(clockid_t which, struct timespec *now) { (void)which; now->tv_sec = nondet_long(); now->tv_nsec = 0; return 0; }
int close(int file) { (void)file; return nondet_int(); }
off_t lseek(int file, off_t offset, int from) { (void)file; (void)offset; (void)from; return nondet_long(); }
ssize_t read(int file, void *target, size_t size) { (void)file; (void)target; (void)size; return nondet_long(); }
ssize_t write(int file, const void *source, size_t size) { (void)file; (void)source; (void)size; return nondet_long(); }
"""


@pytest.mark.parametrize(("source", "outcome"), [(SOURCE, Outcome.PASS), (WRONG_FOR_ONE_VALUE, Outcome.INCONCLUSIVE)])
def test_system_functions_that_the_harness_defines_do_not_reach_the_replay(source, outcome, tmp_path, needs_toolchain):
    ctx = replay_project(tmp_path, MOCKED_SYSTEM + WIDE, source, BIASED_HEADER, flags=("-D_POSIX_C_SOURCE=200809L",))
    result = run_cbmc(ctx)
    assert result.outcome is outcome, result.summary
    assert outcome is Outcome.PASS or f"nondet_int()={SPECIAL}" in result.summary
    assert FINISHED in run_endings(endings_printed(ctx)).codes


def test_a_constant_that_only_a_header_spells_is_tried(tmp_path, needs_toolchain):
    header = BIASED_HEADER + f"#define SPECIAL {SPECIAL}\n"
    result = run_cbmc(replay_project(tmp_path, WIDE, BIASED_SOURCE.replace("value == 7", "value == SPECIAL"), header))
    assert result.outcome is Outcome.INCONCLUSIVE and f"nondet_int()={SPECIAL}" in result.summary


PAIR = "struct pair { int first; int second; };\n"
CONTAINER_BY_HAND = """struct pair whole = {1, 2};
    int *member = &whole.second;
    struct pair *container = (struct pair *)((char *)member - (unsigned long)&((struct pair *)0)->second);
"""


def test_a_container_of_written_by_hand_is_refused_in_editable_code_only(tmp_path, needs_toolchain):
    harness = PAIR + SIMPLE.replace("int main(void)\n{\n", f"int main(void)\n{{\n    {CONTAINER_BY_HAND}    assert(container == &whole);\n")
    in_harness = run_cbmc(replay_project(tmp_path / "harness", harness))
    assert in_harness.outcome is Outcome.PASS and replayed(in_harness)["inputs"]
    source = SOURCE.replace("    return value * 2;", f"    {CONTAINER_BY_HAND}    return value * 2 * (container == &whole);")
    in_source = run_cbmc(replay_project(tmp_path / "source", SIMPLE, source, HEADER + PAIR))
    assert in_source.outcome is Outcome.INCONCLUSIVE and native_replay.UNREPORTED_UNDEFINED_BEHAVIOUR in in_source.summary


def test_a_harness_without_inputs_has_no_changed_copy(tmp_path, needs_toolchain):
    harness = 'int main(void)\n{\n    int doubled = twice(3);\n    LEANC_REACH("called");\n    assert(doubled == 6);\n    return 0;\n}\n'
    result = run_cbmc(replay_project(tmp_path, harness))
    assert copies(result) == {"inputs": 0, "not_completed": {}, "from_comparisons": 0} and "Lean C changed" not in statement(result)


def recorded(identifier: int, content: bytes, shape: bytes = b"") -> bytes:
    return struct.pack(RECORD, identifier, InputKind.BYTES, len(content)) + content + shape


LIMITS = ReplayLimits(memory_mb=64, run_s=0.5, total_s=2)
ONE_PATH = ReplayInputs(recorded(1, b"\5\0\0\0", b"s..."), exact=True)


def request_with(harness_text: str = "a", constants: tuple[int, ...] = ()) -> bytes:
    return replay_request([ONE_PATH], copies=9, constants=constants, harness_text=harness_text, limits=LIMITS)


def test_the_choice_of_values_depends_on_the_harness_text_only():
    seed = slice(0, 8)
    assert request_with("a", (1, 2))[seed] == request_with("a", (3,))[seed] != request_with("b")[seed]
    head = struct.pack("<IIIIIIIIQQ", 1, 9, 1, 64, 500, 2000, 0, 0, len(ONE_PATH.data), 3)
    assert request_with("a", (3,))[8:] == head + ONE_PATH.data


def test_constants_are_read_as_c_spells_them():
    text = "a = 0x1Fu + 017 + 9 - 'A' + 0b11 + 08; b2 = 1.5 + x3 + 4e5 + 5.0f; /* 77 */ \"66\" '\\n'" + "9" * 5000
    assert constants_spelled_in([text, "0 9 18446744073709551616"]) == [0, 3, 8, 9, 15, 31, 65, 66, 77]


def test_the_values_of_a_copy_are_named_and_shown_by_type():
    sites = InputSites({"nondet_int": 1, "nondet_flag": 3}, {Place("h.c", 4, "point"): 2, Place("h.c", 5, "i"): None}, {})
    point = recorded(2, struct.pack("<dHb5x", 2.5, 65535, -1), b"f.......u.sp....")
    paths = [ReplayInputs(recorded(1, bytes(4), b"s...") + point + recorded(3, b"\1", b"b") + recorded(0, b"zz", b"uu"), exact=True)]
    taken = recorded(1, b"\xfe\xff\xff\xff", b"S...") + recorded(0, b"xy", b"\xff\xff") + recorded(0, b"") + point + recorded(3, b"\0", b"b")
    assert listed_values(taken, sites, paths) == "nondet_int()=-2, malloc()={120, 121}, point={2.5, 65535, -1, 0}, nondet_flag()=0"
    assert listed_values(taken[:-1], sites, paths).endswith("0}") and listed_values(b"", sites, paths) == NO_VALUE_SHOWN
    assert listed_values(recorded(3, b"\1", b"b") * 8, sites, paths) == ", ".join(["nondet_flag()=1"] * 6) + ", and 2 more"
    many = [ReplayInputs(recorded(1, bytes(9), b"u" * 9), exact=True)]
    assert listed_values(recorded(1, bytes(9), bytes(9)), sites, many) == "nondet_int()={0, 0, 0, 0, 0, 0, 0, 0, ...}"


@pytest.mark.parametrize("printed", ["60 x", "60 61", "60 \n0", "60 \nzz", "-1 ", "c ", "60 c"])
def test_an_unreadable_list_of_endings_gives_none(printed):
    assert run_endings(printed) == RunEndings()


def test_the_list_of_endings():
    assert run_endings("60 62 ") == RunEndings((60, 62)) and run_endings("61 \n0aff") == RunEndings((61,), b"\n\xff")
    assert run_endings("60 60c 62c 61c \n00") == RunEndings((60, 60, 62, 61), b"\0", from_comparisons=3)


def test_paths_beyond_the_limits_are_left_out():
    many = [ReplayInputs(bytes([number]), exact=True) for number in range(MAX_PATHS + 1)]
    assert paths_that_fit(many) == many[:MAX_PATHS]
    large = ReplayInputs(bytes(MAX_REQUEST_BYTES // 2), exact=True)
    assert paths_that_fit([ONE_PATH, large, ONE_PATH]) == [ONE_PATH]
