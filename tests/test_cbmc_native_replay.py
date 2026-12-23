from __future__ import annotations

import re
import subprocess
from dataclasses import replace

import pytest
from native_replay_support import HARNESS_START, HEADER, replay_project

from leanc.backends.cbmc import native_replay, run_cbmc
from leanc.backends.cbmc.assumptions import NATIVE_REPLAY_IS_EVIDENCE, NATIVE_REPLAY_LABEL, NOTHING_REPLAYED
from leanc.backends.cbmc.native_replay import CONTRADICTION, FINISHED, NO_RESULT, NO_SANITIZER_GATE, NOT_TAKEN_OVER, STOPPED_BECAUSE
from leanc.backends.cbmc.replay_harness import HarnessReadError, declared_for_replay, read_harness
from leanc.backends.cbmc.replay_inputs import ALLOCATION_ID, InputKind, Place, replay_inputs
from leanc.foundation.models import StageResult
from leanc.foundation.status import Outcome
from leanc.toolchain.context import leanc_runtime_dir

DISAGREE = "CBMC and the compiled program disagree"
SIMPLE = """int main(void)
{
    int value = nondet_int();
    LEANC_ASSUME(value > 0 && value < 9);
    int doubled = twice(value);
    LEANC_REACH("called");
    assert(doubled == value + value);
    return 0;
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


def replayed(result: StageResult) -> dict:
    return result.details[native_replay.DETAIL_KEY]


def statement(result: StageResult) -> str:
    return next(text for text in result.details["assumptions"] if text.startswith(NATIVE_REPLAY_LABEL))


def disagreement(result: StageResult) -> str:
    assert result.outcome is Outcome.INCONCLUSIVE, result.summary
    found = [item for item in result.diagnostics if item.rule_id == native_replay.RULE_ID]
    assert len(found) == 1 and found[0].message in result.summary and DISAGREE in result.summary
    assert found[0].location is not None
    return f"{found[0].location.file}:{found[0].location.line} {found[0].message}"


def test_a_pass_says_how_many_inputs_ran_natively(tmp_path, needs_toolchain):
    result = run_cbmc(replay_project(tmp_path, SIMPLE))
    assert result.outcome is Outcome.PASS, result.summary
    assert set(replayed(result)["not_completed"]) <= {STOPPED_BECAUSE[62]}
    assert re.search(r": [1-9] of [1-9] ran to the end of the harness", statement(result)) and NATIVE_REPLAY_IS_EVIDENCE in statement(result)


def test_every_input_gets_the_value_that_cbmc_chose(tmp_path, needs_toolchain):
    result = run_cbmc(replay_project(tmp_path, EVERY_SOURCE))
    assert result.outcome is Outcome.PASS, result.summary
    assert replayed(result)["inputs"] > sum(replayed(result)["not_completed"].values())


def test_one_changed_byte_of_an_input_is_noticed(tmp_path, monkeypatch, needs_toolchain):
    def changed(trace, sites):
        read = replay_inputs(trace, sites)
        assert read.data.count(OTHER_LETTER[0]) <= 1
        return replace(read, data=read.data.replace(*OTHER_LETTER))

    monkeypatch.setattr(native_replay, "replay_inputs", changed)
    result = run_cbmc(replay_project(tmp_path, EVERY_SOURCE))
    assert replayed(result)["not_completed"] == {STOPPED_BECAUSE[62]: replayed(result)["inputs"]}
    assert ": none of " in statement(result) and NOTHING_REPLAYED in statement(result)


BIASED_HEADER = HEADER + "extern int _end;\n#define BIAS (_end - 5)\n"
BIASED_SOURCE = '#include "p.h"\nint twice(int value)\n{\n    return value * 2 + (value == 7 ? BIAS : 0);\n}\n'
OWN_END = "int _end = 5;\n"
FORGED = (
    'fprintf(stderr, "LEANC-REPLAY-FAILED harness/h.c:1:forged\\nERROR: AddressSanitizer failed to allocate\\n"); '
    'fflush(stderr); printf("%0" MORE_THAN_THE_OUTPUT_LIMIT "d", 1);'
)
CHATTY = '#include <stdio.h>\n#define MORE_THAN_THE_OUTPUT_LIMIT "5000000"\n#include "p.h"\nint twice(int value)\n{{\n    {forged}\n    return value * 2{extra};\n}}\n'


def test_a_check_that_fails_only_in_the_compiled_program_is_a_disagreement(tmp_path, needs_toolchain):
    harness = OWN_END + SIMPLE.replace("value > 0", "value == 7")
    found = disagreement(run_cbmc(replay_project(tmp_path, harness, BIASED_SOURCE, BIASED_HEADER)))
    line = 1 + (HARNESS_START + harness)[: (HARNESS_START + harness).index("assert(doubled")].count("\n")
    assert found.startswith(f"harness/h.c:{line} ") and "fails the check `doubled == value + value`" in found and "value=7" in found


def test_a_sanitizer_report_is_a_disagreement(tmp_path, needs_toolchain):
    source = BIASED_SOURCE.replace("return value * 2", "int room[1] = {value * 2};\n    return room[BIAS != 0 ? 1000 : 0]").replace(
        " + (value == 7 ? BIAS : 0)", ""
    )
    found = disagreement(run_cbmc(replay_project(tmp_path, OWN_END + SIMPLE, source, BIASED_HEADER)))
    assert found.startswith("src/p.c:5 ") and "out of bounds" in found


@pytest.mark.parametrize("wrong", [False, True])
def test_what_the_program_prints_changes_nothing(wrong, tmp_path, needs_toolchain):
    source = CHATTY.format(forged=FORGED, extra=" + BIAS" if wrong else "")
    result = run_cbmc(replay_project(tmp_path, OWN_END + SIMPLE, source, BIASED_HEADER))
    if wrong:
        assert "doubled == value + value" in disagreement(result) and "forged" not in result.summary
    else:
        assert result.outcome is Outcome.PASS and replayed(result)["inputs"]


def test_a_program_that_never_ends_natively_is_not_completed(tmp_path, monkeypatch, needs_toolchain):
    monkeypatch.setattr(native_replay, "RUN_LIMIT_S", 1.0)
    source = '#include "p.h"\nint twice(int value)\n{\n    while (BIAS != 0) { }\n    return value * 2;\n}\n'
    result = run_cbmc(replay_project(tmp_path, OWN_END + SIMPLE, source, BIASED_HEADER))
    assert result.outcome is Outcome.PASS, result.summary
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


@pytest.mark.parametrize(
    ("harness", "gates", "reason"),
    [
        (SIMPLE, ("compile", "cbmc"), NO_SANITIZER_GATE),
        (SIMPLE.replace("assert(", "assert(__CPROVER_r_ok(&value, 4) && "), ("compile", "sanitizer", "cbmc"), "'__CPROVER_r_ok'"),
        (SIMPLE.replace("main(void)", "main(int argc, char **argv)"), ("compile", "sanitizer", "cbmc"), "main() takes parameters"),
    ],
    ids=["no sanitizer gate", "verifier function", "main with parameters"],
)
def test_the_reason_for_no_replay_is_stated(harness, gates, reason, tmp_path, needs_toolchain):
    result = run_cbmc(replay_project(tmp_path, harness, gates=gates))
    assert result.outcome is Outcome.PASS, result.summary
    assert reason in replayed(result)["not_run"] and reason in statement(result) and NOTHING_REPLAYED in statement(result)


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
    assert codes.pop("RUNTIME_STOPPED") not in STOPPED_BECAUSE and set(codes.values()) == set(STOPPED_BECAUSE)
    kinds = ", ".join(f"INPUT_{kind.name} = {kind.value}" for kind in InputKind)
    assert f"enum input_kind {{ {kinds} }};" in runtime and f"ALLOCATION_ID = {ALLOCATION_ID}," in runtime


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
    return a;
}
"""


def test_the_harness_gets_its_inputs_where_cbmc_chooses_them(tmp_path, needs_clang):
    text = declared_for_replay(HARNESS_SHAPES)
    unit = tmp_path / "h.i"
    unit.write_text(text, encoding="utf-8")
    tree = subprocess.run(["clang", *native_replay.TREE_FLAGS, "-x", "cpp-output", str(unit)], capture_output=True, text=True, check=True)
    harness = read_harness(text, tree.stdout)

    def place(line: int, name: str) -> Place:
        return Place("harness/h.c", line, name)

    variables = harness.sites.variables
    assert list(harness.sites.functions) == ["nondet_int"]
    assert harness.sites.assigned == {place(line, name): "nondet_int" for line, name in ((11, "a"), (12, "a"), (13, "count"))}
    assert {spot for spot, number in variables.items() if number is None} == {place(10, "fast"), place(17, "i"), place(18, "e")}
    mapped = {spot for spot, number in variables.items() if number is not None}
    letters = [f"l{number}" for number in range(10)]
    assert mapped == {place(3, "own"), place(8, "a"), place(8, "c"), place(15, "wide"), place(17, "d"), *(place(19, name) for name in letters)}
    assert re.findall(r"sizeof (l[0-9])\)", harness.text) == letters
    call = f"leanc_replay_input({variables[place(8, 'c')]}, (void *)&c, sizeof c);\n    static int kept;"
    assert call in harness.text and harness.text.count("\n") == text.count("\n") + 2


def test_an_unreadable_syntax_tree_is_a_reason():
    with pytest.raises(HarnessReadError, match="cannot be read"):
        read_harness("", "{")

