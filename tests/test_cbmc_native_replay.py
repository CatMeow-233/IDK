from __future__ import annotations

import re
import struct
import subprocess
from dataclasses import replace

import pytest
from native_replay_support import (
    BIASED_HEADER,
    BIASED_SOURCE,
    GATES,
    HARNESS_START,
    OWN_END,
    SIMPLE,
    ask_for_blocks_only,
    replay_project,
    replayed,
    statement,
)

from leanc.backends.cbmc import native_replay, operand_conversions, replay_harness, run_cbmc
from leanc.backends.cbmc.assumptions import NATIVE_REPLAY_IS_EVIDENCE, NOTHING_REPLAYED
from leanc.backends.cbmc.native_replay import (
    CHANGED_COPIES,
    CONTRADICTION,
    DISAGREE,
    FINISHED,
    NO_RESULT,
    NO_SANITIZER_GATE,
    NOT_TAKEN_OVER,
    STOPPED_BECAUSE,
    UNREPORTED_UNDEFINED_BEHAVIOUR,
)
from leanc.backends.cbmc.replay_harness import declared_for_replay, read_harness
from leanc.backends.cbmc.replay_inputs import ALLOCATION_ID, InputKind, Place, ValueKind, replay_inputs
from leanc.backends.cbmc.replay_request import MAX_FURTHER_PATHS, MAX_PATHS, MAX_REQUEST_BYTES, MAX_RUNS_CUT_SHORT, MOST_NUMBERS_OF_A_RUN
from leanc.backends.cbmc.vacuity_divergence import ReachSite
from leanc.foundation.models import StageResult
from leanc.foundation.runner import WALL_SECONDS_PER_CPU_SECOND
from leanc.foundation.status import Outcome
from leanc.rules.clang_tree import RefusedCode
from leanc.rules.preprocessor import Origin
from leanc.toolchain.context import leanc_runtime_dir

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
EVERY_SOURCE = """struct inner { char letters[3]; bool flag; };
struct whole { short small; double ratio; struct inner nested; };
struct whole nondet_whole(void);
int __VERIFIER_nondet_int(void);
static int digits[3];
static void fill(int depth)
{
    int here;
    if (depth == 0) {
        return;
    }
    here = nondet_int();
    digits[depth - 1] = here;
    fill(depth - 1);
}
static int paired(int left, int right) { return left == 13 && right == 14; }
static int own_input(void) { int unknown; return unknown; }
int main(void)
{
    int direct;
    int looped[3];
    struct whole left_open;
    LEANC_ASSUME(left_open.nested.letters[1] == 'x' && left_open.ratio == 2.5);
    direct = nondet_int();
    if (nondet_bool()) direct = nondet_int();
    LEANC_ASSUME(direct == 11);
    struct whole returned = nondet_whole();
    LEANC_ASSUME(returned.small == -2 && returned.nested.flag && returned.nested.letters[2] == 'z');
    for (int i = 0; i < 3; i++) {
        int each;
        looped[i] = nondet_int();
        LEANC_ASSUME(each == 40 + i && looped[i] == 50 + i);
    }
    fill(3);
    LEANC_ASSUME(digits[0] == 60 && digits[1] == 61 && digits[2] == 62);
    LEANC_ASSUME(paired(nondet_int(), __VERIFIER_nondet_int()) && own_input() == 15);
    char chosen = nondet_bool() ? nondet_char() : 'n';
    LEANC_ASSUME(chosen == 'q');
    int *room = malloc(2 * sizeof *room);
    LEANC_ASSUME(room[1] == 77);
    int doubled = twice(direct);
    LEANC_REACH("called");
    assert(doubled == 22 && room[1] == 77);
    return 0;
}
"""


OTHER_LETTER = (b"\x00x\x00", b"\x00y\x00")


def contradiction(result: StageResult, conclusion: str = DISAGREE) -> str:
    assert result.outcome is Outcome.INCONCLUSIVE, result.summary
    (found,) = [item for item in result.diagnostics if item.rule_id == native_replay.RULE_ID]
    assert found.message in result.summary and found.message.startswith(conclusion)
    return f"{found.location.file}:{found.location.line} {found.message}" if found.location else found.message


def line_of(harness: str, code: str) -> int:
    text = HARNESS_START + harness
    return 1 + text[: text.index(code)].count("\n")


def test_a_pass_says_how_many_inputs_ran_natively(tmp_path, needs_toolchain):
    result = run_cbmc(replay_project(tmp_path, SIMPLE))
    assert result.outcome is Outcome.PASS, result.summary
    assert set(replayed(result)["not_completed"]) <= {STOPPED_BECAUSE[62]}
    assert re.search(r": [1-9] of [1-9] ran to the end of the harness", statement(result)) and NATIVE_REPLAY_IS_EVIDENCE in statement(result)


def test_every_input_gets_the_value_that_cbmc_chose(tmp_path, needs_toolchain):
    result = run_cbmc(replay_project(tmp_path, EVERY_SOURCE))
    assert result.outcome is Outcome.PASS, result.summary
    assert replayed(result)["inputs"] > sum(replayed(result)["not_completed"].values())


def test_one_changed_byte_of_an_input_is_noticed_where_no_other_input_reaches_the_probe(tmp_path, monkeypatch, needs_toolchain):
    def changed(trace, sites):
        read = replay_inputs(trace, sites)
        assert read.data.count(OTHER_LETTER[0]) <= 1
        return replace(read, data=read.data.replace(*OTHER_LETTER))

    monkeypatch.setattr(native_replay, "replay_inputs", changed)
    ask_for_blocks_only(monkeypatch)
    found = contradiction(run_cbmc(replay_project(tmp_path, EVERY_SOURCE)), "CBMC reaches the LEANC_REACH at harness/h.c:")
    assert "only with values that the compiled program does not have" in found and "stops at an assumption before it" in found


@pytest.mark.parametrize(
    ("condition", "exact", "outcome", "said"),
    [
        ("value == 7", True, Outcome.INCONCLUSIVE, "CBMC reaches the LEANC_REACH"),
        ("value == 7", False, Outcome.PASS, "; no run came to the LEANC_REACH at harness/h.c:10"),
        ("value > 0 && value < 9", True, Outcome.PASS, NATIVE_REPLAY_IS_EVIDENCE),
    ],
)
def test_a_probe_counts_as_invented_only_where_every_run_stops_before_it(condition, exact, outcome, said, tmp_path, monkeypatch, needs_toolchain):
    def with_a_value_that_the_harness_excludes(trace, sites):
        read = replay_inputs(trace, sites)
        return replace(read, data=read.data[:16] + struct.pack("<i", -5) + read.data[20:], exact=exact)

    monkeypatch.setattr(native_replay, "replay_inputs", with_a_value_that_the_harness_excludes)
    monkeypatch.setattr(native_replay, "constants_spelled_in", lambda texts: [])
    monkeypatch.setattr(native_replay, "CHANGED_COPIES", 64 if exact and "<" in condition else 0)
    result = run_cbmc(replay_project(tmp_path, SIMPLE.replace("value > 0 && value < 9", condition)))
    assert result.outcome is outcome, result.summary
    assert said in (result.summary if outcome is Outcome.INCONCLUSIVE else statement(result))


def test_a_probe_without_a_mark_in_the_text_of_clang_is_not_judged(tmp_path, monkeypatch, needs_toolchain):
    def without_an_input(trace, sites):
        return replace(replay_inputs(trace, sites), data=struct.pack("<IIQ", 1, InputKind.UNKNOWN, 0))

    monkeypatch.setattr(native_replay, "replay_inputs", without_an_input)
    monkeypatch.setattr(replay_harness, "REACH_VERIFY_EXPANSION", "((void)1)")
    result = run_cbmc(replay_project(tmp_path, SIMPLE))
    assert result.outcome is Outcome.PASS, result.summary
    assert replayed(result)["probes_not_reached"] == [] and set(replayed(result)["not_completed"]) == {STOPPED_BECAUSE[62]}


PLACED = """#include <stdint.h>
int main(void)
{
    static _Alignas(ALIGNMENT) unsigned char pool[128];
    int value = nondet_int();
    LEANC_ASSUME(value > 0 && value < 9);
    LEANC_ASSUME((uintptr_t)(pool + 16) % 4096 == 16);
    LEANC_REACH("called");
    assert(twice(value) == value + value);
    return 0;
}
"""


@pytest.mark.parametrize("alignment", ["16", "4096"])
def test_a_probe_behind_an_assumption_about_an_address_is_not_judged(alignment, tmp_path, needs_toolchain):
    result = run_cbmc(replay_project(tmp_path, PLACED.replace("ALIGNMENT", alignment)))
    assert result.outcome is Outcome.PASS, result.summary
    assert replayed(result)["probes_not_reached"] in ([], ["harness/h.c:12"]), "the loader may place the pool well"


def test_only_a_trace_that_ends_at_a_probe_has_a_probe_at_its_end():
    end = {"stepType": "failure", "reason": "leanc_reach:called", "sourceLocation": {"file": "./harness/h.c", "line": "10"}}
    assert native_replay._probe_at_the_end([{}, end]) == Origin("harness/h.c", 10)
    others = [{**end, "reason": "assertion value == 7"}, {**end, "sourceLocation": {"file": "harness/h.c"}}, {**end, "sourceLocation": {}}]
    assert [native_replay._probe_at_the_end(trace) for trace in ([], *([end, other] for other in others))] == [None] * 4


FORGED = (
    'fprintf(stderr, "LEANC-REPLAY-FAILED harness/h.c:1:forged\\nERROR: AddressSanitizer failed to allocate\\n"); '
    'printf("%0" MORE_THAN_THE_OUTPUT_LIMIT "d", 1);'
)
CHATTY = '#include <stdio.h>\n#define MORE_THAN_THE_OUTPUT_LIMIT "5000000"\n#include "p.h"\nint twice(int value)\n{{\n    {forged}\n    return value * 2{extra};\n}}\n'


LUCKY = OWN_END + SIMPLE.replace("value > 0", "value == 7")
ASSERTION = "assert(doubled == value + value);"
BUILT_IN = '__CPROVER_assert(doubled == value + value, "twice the value");'
TWO_WITH_ONE_TEXT = f'{BUILT_IN}\n    __CPROVER_assert(value == 7, "twice the value");'


@pytest.mark.parametrize("check", [ASSERTION, BUILT_IN])
def test_a_check_that_fails_only_in_the_compiled_program_is_a_disagreement(check, tmp_path, needs_toolchain):
    harness = LUCKY.replace(ASSERTION, check)
    found = contradiction(run_cbmc(replay_project(tmp_path, harness, BIASED_SOURCE, BIASED_HEADER)))
    text = "twice the value" if check == BUILT_IN else "doubled == value + value"
    assert found.startswith(f"harness/h.c:{line_of(harness, check)} ") and f"fails the check `{text}`" in found and "(nondet_int()=7)" in found


def test_a_check_whose_text_stands_twice_names_both_places(tmp_path, needs_toolchain):
    harness = LUCKY.replace(ASSERTION, TWO_WITH_ONE_TEXT)
    found = contradiction(run_cbmc(replay_project(tmp_path, harness, BIASED_SOURCE, BIASED_HEADER)))
    first = line_of(harness, BUILT_IN)
    assert found.startswith(DISAGREE) and f"at harness/h.c:{first} in main() or harness/h.c:{first + 1} in main()" in found


BAD_INDEX = '#include "p.h"\nint twice(int value)\n{\n    int room[1] = {value * 2};\n    return room[BIAS != 0 ? 1000 : 0];\n}\n'
OVERRUN = """#include "p.h"
#include <stdlib.h>
#include <string.h>
int twice(int value)
{
    char *room = malloc(4);
    memset(room, 1, BIAS != 0 ? 40 : 4);
    free(room);
    return value * 2;
}
"""


@pytest.mark.parametrize(
    ("source", "place", "finding", "conclusion"),
    [
        (BAD_INDEX, "src/p.c:5 ", "index 1000 out of bounds", UNREPORTED_UNDEFINED_BEHAVIOUR),
        (OVERRUN, "src/p.c:7 ", "heap-buffer-overflow", DISAGREE),
    ],
    ids=["only UBSan sees it", "only ASan sees it"],
)
def test_a_sanitizer_report_keeps_the_gate_from_passing(source, place, finding, conclusion, tmp_path, needs_toolchain):
    found = contradiction(run_cbmc(replay_project(tmp_path, OWN_END + SIMPLE, source, BIASED_HEADER)), conclusion)
    assert found.startswith(place) and finding in found


CALLS_ON_BOTH_SIDES = OWN_END + """int main(void)
{
    int table[16] = {0};
    table[nondet_uint() & 15] = nondet_uint() & 15;
    LEANC_ASSUME(table[7] == 2 || table[2] == 7);
    int value = table[2];
    if (value == 0) {
        LEANC_REACH("CBMC gave place 7 the value 2, clang gives place 2 the value 7");
    }
    int doubled = twice(value);
    LEANC_REACH("called");
    assert(doubled == value + value);
    return 0;
}
"""


@pytest.mark.parametrize("option, outcome", [(native_replay.NO_INLINING, Outcome.INCONCLUSIVE), ("-O1", Outcome.PASS)])
def test_the_replay_sees_a_use_after_return_that_inlining_hides(option, outcome, tmp_path, monkeypatch, needs_toolchain):
    monkeypatch.setattr(native_replay, "NO_INLINING", option)
    monkeypatch.setattr(operand_conversions, "parameter_copies", lambda root, text: ())
    result = run_cbmc(replay_project(tmp_path, SIMPLE, source=RETURNED_PARAMETER))
    assert result.outcome is outcome and ("stack-use-after-return" in result.summary) is (outcome is not Outcome.PASS), result.summary


def test_a_contradiction_lists_the_values_in_the_order_the_run_got_them(tmp_path, needs_toolchain):
    found = contradiction(run_cbmc(replay_project(tmp_path, CALLS_ON_BOTH_SIDES, BIASED_SOURCE, BIASED_HEADER)))
    assert [int(value) & 15 for value in re.findall(r"nondet_uint\(\)=([0-9]+)", found)] == [7, 2]


@pytest.mark.parametrize("wrong", [False, True])
def test_what_the_program_prints_changes_nothing(wrong, tmp_path, needs_toolchain):
    source = CHATTY.format(forged=FORGED, extra=" + BIAS" if wrong else "")
    result = run_cbmc(replay_project(tmp_path, OWN_END + SIMPLE, source, BIASED_HEADER))
    if wrong:
        assert "doubled == value + value" in contradiction(result) and "forged" not in result.summary
    else:
        assert result.outcome is Outcome.PASS and replayed(result)["inputs"]


CONVERTED_FROM_A_FLOATING_VALUE = """double nondet_double(void);
static int small(double value) { return value > -5000 && value < 5000; }
int main(void)
{
    double raw = nondet_double();
    LEANC_ASSUME(small(raw));
    int value = (int)raw + (int)(raw / 2);
    LEANC_REACH("called");
    assert(twice(value) == value * 2);
    return 0;
}
"""


def test_the_range_checks_that_only_cbmc_reads_do_not_change_the_inputs(tmp_path, needs_toolchain):
    result = run_cbmc(replay_project(tmp_path, CONVERTED_FROM_A_FLOATING_VALUE))
    assert result.outcome is Outcome.PASS, result.summary
    assert replayed(result)["inputs"] > 1 and set(replayed(result)["not_completed"]) == {STOPPED_BECAUSE[62]}


COMPARED_WITH_THE_LIBRARY = """int main(void)
{
    char left[2] = {nondet_char(), 0}, right[2] = {nondet_char(), 0};
    int order = strcmp(left, right);
    LEANC_REACH("called");
    assert((order == 0) == (left[0] == right[0]) && twice(2) == 4);
    return 0;
}
"""


def test_a_comparison_result_that_only_cbmc_chose_leaves_the_run_not_completed(tmp_path, needs_toolchain):
    result = run_cbmc(replay_project(tmp_path, "#include <string.h>\n" + COMPARED_WITH_THE_LIBRARY))
    assert result.outcome is Outcome.PASS, result.summary
    assert result.details["library_models"]["own"] == ["strcmp"]
    assert replayed(result)["not_completed"] == {NOT_TAKEN_OVER: replayed(result)["inputs"]}


COPIED_BY_THE_LIBRARY = """int main(void)
{
    char from[2] = {nondet_char(), 1}, to[2] = {0, 0};
    size_t n = nondet_size_t();
    LEANC_ASSUME(n <= 2);
    memcpy(to, from, n);
    LEANC_REACH("called");
    assert(to[1] == (n == 2) && twice(2) == 4);
    return 0;
}
"""


def test_a_copy_of_any_size_is_replayed_to_the_end(tmp_path, needs_toolchain):
    result = run_cbmc(replay_project(tmp_path, "#include <string.h>\n" + COPIED_BY_THE_LIBRARY))
    assert result.outcome is Outcome.PASS, result.summary
    assert result.details["library_models"]["own"] == ["memcpy"]
    assert replayed(result)["inputs"] > 1 and set(replayed(result)["not_completed"]) == {STOPPED_BECAUSE[62]}


def test_a_program_that_never_ends_natively_is_not_completed(tmp_path, monkeypatch, needs_toolchain):
    monkeypatch.setattr(native_replay, "RUN_LIMIT_S", 1.0)
    source = '#include "p.h"\nint twice(int value)\n{\n    while (BIAS != 0) { }\n    return value * 2;\n}\n'
    result = run_cbmc(replay_project(tmp_path, OWN_END + SIMPLE, source, BIASED_HEADER, flags=("-O1",)))
    assert result.outcome is Outcome.PASS and replayed(result)["own_build"] == {"not_run": native_replay.NO_FINISHED_RUN}, result.summary
    assert NO_RESULT in replayed(result)["not_completed"] and NOTHING_REPLAYED in statement(result)


HUGE_ALLOCATION = """int main(void)
{
    size_t size = nondet_size_t();
    LEANC_ASSUME(size >= ((size_t)1 << 46) && size < ((size_t)1 << 47));
    char *room = malloc(size);
    room[0] = 1;
    LEANC_REACH("called");
    assert(twice(room[0]) == 2);
    return 0;
}
"""
POINTER_INPUT = """int *nondet_pointer(void);
int main(void)
{
    int known = 3;
    int *chosen = nondet_pointer();
    LEANC_ASSUME(chosen == &known);
    LEANC_REACH("called");
    assert(twice(*chosen) == 6);
    return 0;
}
"""
FAILED_ALLOCATION = """int main(void)
{
    char *room = malloc(1);
    int value = room == NULL ? nondet_int() : 1;
    LEANC_ASSUME(value == 1 || value == 5);
    if (room == NULL) {
        LEANC_REACH("no room");
    }
    LEANC_REACH("called");
    assert(twice(value) == value + value);
    return 0;
}
"""


@pytest.mark.parametrize(("harness", "reason"), [(HUGE_ALLOCATION, STOPPED_BECAUSE[66]), (POINTER_INPUT, STOPPED_BECAUSE[62])])
def test_an_input_that_the_machine_cannot_take_is_not_completed(harness, reason, tmp_path, needs_toolchain):
    result = run_cbmc(replay_project(tmp_path, harness))
    assert result.outcome is Outcome.PASS, result.summary
    assert reason in replayed(result)["not_completed"] and ": none of " in statement(result)


def test_an_allocation_fails_where_cbmc_lets_it_fail(tmp_path, needs_toolchain):
    result = run_cbmc(replay_project(tmp_path, FAILED_ALLOCATION, malloc_may_fail=True))
    assert result.outcome is Outcome.PASS, result.summary
    assert replayed(result)["inputs"] >= 2 and not replayed(result)["not_completed"]


UNION_INPUT = SIMPLE.replace("int main", "union both { char byte; int word; };\nunion both nondet_both(void);\nint main").replace(
    "    int value", "    union both open = nondet_both();\n    (void)open;\n    int value"
)


def test_a_value_that_is_not_taken_over_is_counted(tmp_path, needs_toolchain):
    result = run_cbmc(replay_project(tmp_path, UNION_INPUT))
    assert result.outcome is Outcome.PASS and NOT_TAKEN_OVER in replayed(result)["not_completed"]


READS_ITS_ARGUMENTS = SIMPLE.replace("main(void)", "main(int argc, char **argv)").replace("value < 9", "value < 9 && argc > 0")
OWN_HOOK = "void __sanitizer_cov_trace_const_cmp4(unsigned one, unsigned other)\n{\n    (void)(one + other);\n}\n"
COUNTED_RELEASES = "static int released;\nvoid free(void *block)\n{\n    (void)block;\n    released++;\n}\n"


@pytest.mark.parametrize(
    ("harness", "gates", "reason"),
    [
        (SIMPLE, ("compile", "cbmc"), NO_SANITIZER_GATE),
        (SIMPLE.replace("assert(", "assert(__CPROVER_r_ok(&value, 4) && "), ("compile", "sanitizer", "cbmc"), "'__CPROVER_r_ok'"),
        (READS_ITS_ARGUMENTS, ("compile", "sanitizer", "cbmc"), "main() reads its parameters"),
        (COUNTED_RELEASES + SIMPLE.replace("assert(", "free(NULL);\n    assert(released == 1 && "), GATES, "defines free()"),
        (OWN_HOOK + SIMPLE, GATES, "`__sanitizer_cov_trace_const_cmp4'"),
    ],
    ids=["no sanitizer gate", "verifier function", "main that reads its parameters", "a function that runs before main", "a hook of the replay"],
)
def test_the_reason_for_no_replay_is_stated(harness, gates, reason, tmp_path, needs_toolchain):
    result = run_cbmc(replay_project(tmp_path, harness, gates=gates))
    assert result.outcome is Outcome.PASS, result.summary
    assert reason in replayed(result)["not_run"] and reason in statement(result) and NOTHING_REPLAYED in statement(result)


@pytest.mark.parametrize(
    "start",
    ["main(int argc, char **argv)\n{", "main(int argc, char *argv[])\n{\n    (void)argc;\n    (void)argv;", "main(int argc, char **argv, char **envp)\n{\n    ((void)(envp));"],
    ids=["unused", "given to void", "with the environment"],
)
def test_a_harness_that_does_not_read_its_arguments_is_replayed_with_one(start, tmp_path, needs_toolchain):
    harness = SIMPLE.replace("main(void)\n{", start)
    right = run_cbmc(replay_project(tmp_path / "right", harness))
    assert right.outcome is Outcome.PASS and replayed(right)["not_completed"].keys() <= {STOPPED_BECAUSE[62]}, right.summary
    assert right.details["native_paths"]["compared"] > 0 and right.details["native_paths"]["missing"] == 0
    wrong = run_cbmc(replay_project(tmp_path / "wrong", OWN_END + harness, BIASED_SOURCE, BIASED_HEADER))
    assert wrong.outcome is Outcome.INCONCLUSIVE and "nondet_int()=7" in wrong.summary, wrong.summary


def test_no_editable_code_runs_without_a_sandbox(tmp_path, monkeypatch, needs_toolchain):
    ctx = replay_project(tmp_path, SIMPLE)
    monkeypatch.setattr(type(ctx), "may_execute_untrusted", lambda self: (False, "no sandbox"))
    result = run_cbmc(ctx)
    assert result.outcome is Outcome.PASS and replayed(result) == {"not_run": "no sandbox"}
    assert not [run for run in result.invocations if run.tool == native_replay.RULE_ID]


def test_the_runtime_and_the_gate_name_the_same_codes():
    runtime = (leanc_runtime_dir() / native_replay.RUNTIME_SOURCE).read_text(encoding="utf-8")
    codes = {name: int(value) for name, value in re.findall(r"^    REPLAY_(\w+) = (\d+)", runtime, re.MULTILINE)}
    assert (codes.pop("FINISHED"), codes.pop("CONTRADICTION")) == (FINISHED, CONTRADICTION)
    assert (codes["NO_RESULT"], codes["NOT_STARTED"]) == (native_replay.NO_RESULT_CODE, native_replay.NOT_STARTED_CODE)
    assert set(codes.values()) == set(STOPPED_BECAUSE)
    assert f"MAX_RUNS_CUT_SHORT = {MAX_RUNS_CUT_SHORT} }};" in runtime
    assert f"WALL_TIME_PER_CPU_TIME = {WALL_SECONDS_PER_CPU_SECOND}, " in runtime
    assert int(re.search(r"\bMAX_PATHS = (\d+),", runtime)[1]) >= MAX_PATHS + CHANGED_COPIES + MAX_FURTHER_PATHS
    assert MAX_REQUEST_BYTES == 32 << 20 and "MAX_REQUEST_BYTES = 32 << 20" in runtime
    assert f"MAX_NUMBERS = {MOST_NUMBERS_OF_A_RUN}, " in runtime
    leaves = {name: value for name, value in re.findall(r"LEAF_(\w+) = '(.)'", runtime)}
    assert leaves == {kind.name: kind.value for kind in ValueKind if kind is not ValueKind.UNSIGNED}
    kinds = ", ".join(f"INPUT_{kind.name} = {kind.value}" for kind in InputKind)
    assert f"enum input_kind {{ {kinds} }};" in runtime and f"ALLOCATION_ID = {ALLOCATION_ID}," in runtime
    renamed = re.findall(r"^#pragma redefine_extname (\w+) leanc_harness_\1$", declared_for_replay(""), re.MULTILINE)
    assert ("-Wl,--wrap=main", *(f"-Wl,--wrap={name}" for name in renamed)) == native_replay.WRAP_FLAGS


HARNESS_SHAPES = """# 1 "harness/h.c"
int nondet_int(void);
int nondet_seed(int);
int nondet_own(void) { int own; return own; }
void nondet_nothing(void);
static int count;
int main(void)
{
    int a, b = 2, c[3];
    static int kept;
    register int fast;
    a = nondet_int();
    a = (nondet_int());
    count = nondet_int();
    c[0] = nondet_int();
    long wide;
    wide = nondet_int();
    for (int i; a; ) { int d; }
    { int e; } { int e; }
    char l0, l1, l2, l3, l4, l5, l6, l7, l8, l9;
    a += nondet_int();
    c[b] = b + nondet_int() + nondet_int();
    return a;
}
"""


def harness_sites(tmp_path, text: str, **options: bool):
    unit = tmp_path / "h.i"
    unit.write_text(text, encoding="utf-8")
    tree = subprocess.run(["clang", *native_replay.TREE_FLAGS, "-x", "cpp-output", str(unit)], capture_output=True, text=True, check=True)
    return read_harness(text, tree.stdout, **options)


def test_the_harness_gets_its_inputs_where_cbmc_chooses_them(tmp_path, needs_clang):
    text = declared_for_replay(HARNESS_SHAPES)
    harness = harness_sites(tmp_path, text)

    def place(line: int, name: str) -> Place:
        return Place("harness/h.c", line, name)

    variables = harness.sites.variables
    assert list(harness.sites.functions) == ["nondet_int"] and harness.sites.in_order
    assert harness.sites.assigned == {place(line, name): "nondet_int" for line, name in ((11, "a"), (12, "a"), (13, "count"))}
    assert {spot for spot, number in variables.items() if number is None} == {place(10, "fast"), place(17, "i"), place(18, "e")}
    mapped = {spot for spot, number in variables.items() if number is not None}
    letters = [f"l{number}" for number in range(10)]
    assert mapped == {place(3, "own"), place(8, "a"), place(8, "c"), place(15, "wide"), place(17, "d"), *(place(19, name) for name in letters)}
    assert re.findall(r"sizeof (l[0-9])\)", harness.text) == letters and harness.sites.valued_twice == frozenset()
    call = f"leanc_replay_input({variables[place(8, 'c')]}, (void *)&c, sizeof c);\n    static int kept;"
    assert call in harness.text and harness.text.count("\n") == text.count("\n") + 2


def test_a_pointer_that_cbmc_starts_arbitrary_has_two_values_in_the_trace(tmp_path, needs_clang):
    statements = "int *open, *set = 0, number; __CPROVER_assume(number == 3 && open == set);"
    text = declared_for_replay(f'# 1 "harness/h.c"\nint main(void) {{ {statements} return 0; }}\n')
    assert harness_sites(tmp_path, text).sites.valued_twice == {Place("harness/h.c", 1, "open")}


@pytest.mark.parametrize("operator", ["=", "+="])
def test_calls_on_both_sides_of_an_assignment_have_no_common_order(operator, tmp_path, needs_clang):
    statements = f"int a[2]; a[nondet_int()] {operator} (nondet_int());"
    text = declared_for_replay(f'# 1 "harness/h.c"\nint nondet_int(void);\nint main(void) {{ {statements} return 0; }}\n')
    assert not harness_sites(tmp_path, text).sites.in_order


@pytest.mark.parametrize(
    ("before", "statements", "is_open"),
    [
        ("static struct level level;", "level.used = 1;", True),
        ("extern struct level shared;", "__CPROVER_assume(shared.used == 1);", True),
        ("", "static int kept; kept = 1;", True),
        ("", "extern int seen; __CPROVER_assume(seen);", True),
        ("static struct level level; static struct level *const where = &level;", "where->used = 1;", True),
        ("static struct level level; static const int limits[2] = {1, 2}; typedef const int fixed; fixed most = 3;", "return limits[0] + most;", False),
        ("struct level nondet_level(void);", "struct level level = nondet_level(); auto int i = level.used;", False),
    ],
)
def test_a_static_object_that_the_harness_names_starts_with_a_value_that_no_input_holds(before, statements, is_open, tmp_path, needs_clang):
    text = declared_for_replay(f'# 1 "harness/h.c"\nstruct level {{ int used; }}; {before}\nint main(void) {{ {statements} return 0; }}\n')
    assert harness_sites(tmp_path, text, static_objects_are_open=True).sites.starts_as_built is not is_open
    assert harness_sites(tmp_path, text).sites.starts_as_built


@pytest.mark.parametrize(("assumed", "is_address"), [("(unsigned long)&value % 64 == 0", True), ("value == 1 && &value != 0", False)])
def test_the_harness_says_whether_it_assumes_an_address(assumed, is_address, tmp_path, needs_clang):
    text = declared_for_replay(f'# 1 "harness/h.c"\nint main(void) {{ int value; __CPROVER_assume({assumed}); return 0; }}\n')
    assert harness_sites(tmp_path, text).assumes_an_address is is_address


def test_no_more_probes_are_marked_than_a_run_can_note():
    probe = f"    {replay_harness.REACH_VERIFY_EXPANSION};"
    text = "\n".join(['# 1 "harness/h.c"', "int main(void)", "{", *[probe] * 70, "}", ""])
    sites = [ReachSite(Origin("harness/h.c", line), "") for line in range(3, 73)]
    marked = declared_for_replay(text, sites)
    assert marked.count("leanc_replay_reached(") == 1 + replay_harness.MOST_MARKED_PLACES == 65 and probe in marked
    assert list(replay_harness.probes_marked_in(marked, sites).values()) == list(range(64))


def test_an_unreadable_syntax_tree_is_a_reason():
    with pytest.raises(RefusedCode, match="cannot be read"):
        read_harness("", "{")

