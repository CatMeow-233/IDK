from __future__ import annotations

import dataclasses
import subprocess
from pathlib import Path

import pytest
from record_layout_support import (
    DISAGREEMENT,
    HARNESS,
    HARNESS_FILE,
    PLAIN_HEADER,
    SOURCE_FILE,
    Shape,
    clang_index_is_outside_the_window,
    clang_runs_the_index_outside_the_window,
    layout_project,
    tally_source,
    without_the_constant_check,
    without_the_word_rule,
)

from leanc.backends.cbmc import run_cbmc
from leanc.backends.cbmc.argv import compile_translation
from leanc.backends.cbmc.constant_agreement import CBMC_FRONT_END_ONLY, CLANG_FLAGS, CONSTANT_RULE_ID, check_constants
from leanc.backends.cbmc.execution import ToolProblem, cbmc_limits
from leanc.backends.cbmc.program_inputs import ProgramInputs, prepare_inputs
from leanc.backends.cbmc.text_agreement import Agreement, uncompared_text
from leanc.foundation.models import Location
from leanc.foundation.runner import ProcResult
from leanc.foundation.status import Outcome
from leanc.rules.constant_sites import checked_constant, constant_sites, discovered_constant, rewritten
from leanc.toolchain.context import BackendContext
from leanc.toolchain.environment import toolchain

pytestmark = pytest.mark.usefixtures("needs_layout_tools")

HEADER_END = "#endif\n"
THREE_BYTES = "struct w_three { unsigned char a[3]; };\n"
CALLED = "    unsigned total = w_tally(table, count);\n"
COUNT_BOUND = "LEANC_ASSUME(count <= 4);"
VA_LIST_HARNESS = HARNESS.replace("#include <stddef.h>\n", "#include <stdarg.h>\n#include <stddef.h>\n")
SIZE_OF_VA_LIST = "sizeof ( va_list ) at {place} is 8 for CBMC and 24 for clang"
OFFSET_OF_THE_BODY = f" at {HARNESS_FILE}:16 is 8 for CBMC and 24 for clang"
FUNCTION_TYPE = "typedef void (*w_cb)(int n);\nstatic va_list w_ap;\n"
CONSTANTS_ONLY_CLANG_COMPUTES = {
    "size of va_list": (Shape("#include <stdarg.h>", "sizeof(va_list) / 6"), SIZE_OF_VA_LIST.format(place=f"{SOURCE_FILE}:14")),
    "alignment of a complex type": (
        Shape("", "_Alignof(_Complex double) / 2"),
        f"_Alignof ( _Complex double ) at {SOURCE_FILE}:14 is 1 for CBMC and 8 for clang",
    ),
    "alignment of a vector type": (
        Shape("", "_Alignof(int __attribute__((vector_size(16)))) / 4"),
        f"at {SOURCE_FILE}:14 is 1 for CBMC and 16 for clang",
    ),
    "alignment requested on a variable": (
        Shape("static unsigned char w_spare[16] __attribute__((__aligned__));", "__alignof__(w_spare) / 4"),
        f"__alignof__ ( w_spare ) at {SOURCE_FILE}:14 is 1 for CBMC and 16 for clang",
    ),
    "atomic record object the program only measures": (
        Shape(f"{THREE_BYTES}static _Atomic struct w_three w_cell;", "sizeof(w_cell)"),
        "is 3 for CBMC and 4 for clang",
    ),
    "atomic record type inside an expression": (Shape(THREE_BYTES, "sizeof(_Atomic struct w_three)"), "is 3 for CBMC and 4 for clang"),
    "atomic record returned by a function the unit only declares": (
        Shape(f"{THREE_BYTES}static _Atomic struct w_three w_make(void);", "sizeof(w_make())"),
        "is 3 for CBMC and 4 for clang",
    ),
}
MORE_CONSTANTS_ONLY_CLANG_COMPUTES = {
    "operand that goes on after a parenthesised name": (
        Shape(
            f"#include <stdarg.h>\n{FUNCTION_TYPE}static size_t w_f(int n) {{ va_list *p = &w_ap; return sizeof (n)[p] / 6; }}", "w_f(0)"
        ),
        f"sizeof ( n ) [ p ] at {SOURCE_FILE}:5 is 8 for CBMC and 24 for clang",
    ),
    "macro of a protected header": (
        Shape("", "W_SLOTS", header=PLAIN_HEADER.replace(HEADER_END, f"#include <stdarg.h>\n#define W_SLOTS (sizeof(va_list) / 6)\n{HEADER_END}")),
        SIZE_OF_VA_LIST.format(place=f"{SOURCE_FILE}:14"),
    ),
    "inline function of a protected header": (
        Shape(
            "",
            "w_slots()",
            header=PLAIN_HEADER.replace(
                HEADER_END, f"#include <stdarg.h>\nstatic inline size_t w_slots(void) {{ return sizeof(va_list) / 6; }}\n{HEADER_END}"
            ),
        ),
        SIZE_OF_VA_LIST.format(place="include/w.h:6"),
    ),
    "header text of one meaning and two spellings": (
        Shape(
            "",
            "w_slots()",
            header=PLAIN_HEADER.replace(
                HEADER_END,
                "#include <stdarg.h>\n#ifdef __clang__\n#define W_INLINE static inline\n#else\n#define W_INLINE static __inline__\n#endif\n"
                f"W_INLINE size_t w_slots(void) {{ return sizeof(va_list) / 6; }}\n{HEADER_END}",
            ),
        ),
        SIZE_OF_VA_LIST.format(place="include/w.h:11"),
    ),
    "size that only the text of CBMC spells": (
        Shape(
            "",
            "W_SLOT",
            header=PLAIN_HEADER.replace(
                HEADER_END,
                "#include <stdarg.h>\n#include <stdlib.h>\n#ifdef __clang__\nenum { W_SLOT = 4 };\n#else\n"
                f"enum {{ W_SLOT = sizeof(va_list) / 6 }};\n#endif\n{HEADER_END}",
            ),
        ),
        SIZE_OF_VA_LIST.format(place="include/w.h:10"),
    ),
    "second of two sizes on a line": (
        Shape("#include <stdarg.h>", "sizeof(int) * 0 + sizeof(va_list) / 6"),
        SIZE_OF_VA_LIST.format(place=f"{SOURCE_FILE}:14"),
    ),
    "enumerator inside a size nothing uses": (
        Shape(
            "#include <stdarg.h>\nstatic size_t w_f(void) { (void)sizeof(enum { W_SLOT = sizeof(va_list) / 6 }); return W_SLOT; }", "w_f()"
        ),
        SIZE_OF_VA_LIST.format(place=f"{SOURCE_FILE}:3"),
    ),
    "assertion that defines an enumerator": (
        Shape(
            "#include <assert.h>\n#include <stdarg.h>\n"
            "static size_t w_f(void) { assert(sizeof(enum { W_SLOT = sizeof(va_list) / 6 }) == 4); return W_SLOT; }",
            "w_f()",
        ),
        f"an assert condition that defines an enumerator (glibc writes the condition twice) at {SOURCE_FILE}:4",
    ),
    "conditional expression of narrow operands": (
        Shape("static size_t w_f(int c) { char a = 1, b = 2; return sizeof(c ? a : b); }", "w_f(1)"),
        "is 1 for CBMC and 4 for clang",
    ),
    "test for a constant expression of the Linux kernel": (
        Shape(
            "#define W_CONSTANT(x) sizeof(*(8 ? ((void *)((long)(x) * 0l)) : (int *)8))\n"
            "static size_t w_f(int n) { return 5 - W_CONSTANT(n); }",
            "w_f(1)",
        ),
        "is 4 for CBMC and 1 for clang",
    ),
}
AGREEING_CONSTANTS = {
    "nothing to compare": (Shape("static int w_f(void) { return 0; }", "w_f()"), 0),
    "size of a typedef parameter name's array": (
        Shape(
            "typedef int (*w_cmp)(const void *a, const void *b);\n#define W_N(x) (sizeof (x) / sizeof (x)[0])\n"
            "static size_t w_f(void) { int a[4] = {0}; return W_N(a) + (a[0] & 0); }",
            "w_f() - 4",
        ),
        2,
    ),
    "limits the two tools' own headers spell apart": (
        Shape(
            "#include <limits.h>\nstatic size_t w_f(void) { return sizeof(char[UCHAR_MAX + 1]) + sizeof(INT_MAX) + "
            "sizeof(int[INT_MAX / 1000000]); }",
            "(w_f() & 0)",
        ),
        3,
    ),
    "size cast to void": (
        Shape("#define W_BUG_ON(c) ((void)sizeof(char[1 - 2 * !!(c)]))\nstatic int w_f(void) { W_BUG_ON(sizeof(long) != 8); return 0; }", "w_f()"),
        2,
    ),
    "assertion the two tools' texts spell apart": (
        Shape("#include <assert.h>\nstatic int w_f(size_t n) { unsigned char b[4]; assert(n <= sizeof(b)); b[0] = 0; return b[0]; }", "w_f(4)"),
        1,
    ),
    "container of a member": (
        Shape(
            "struct w_n { struct w_n *next; };\nstruct w_i { int v; struct w_n n; };\n"
            "#define W_OF(p, T, m) ({ const __typeof__(((T *)0)->m) *w_m = (p); (T *)((char *)w_m - offsetof(T, m)); })\n"
            "static int w_f(void) { struct w_i i = {0, {0}}; struct w_n *p = &i.n; return W_OF(p, struct w_i, n)->v; }",
            "w_f()",
        ),
        1,
    ),
    "member at an index an enumerator names": (
        Shape(
            "struct w_m { int n; unsigned char d[8]; };\nenum { W_K = 3 };\nstatic size_t w_f(void) { return offsetof(struct w_m, d[W_K]); }",
            "w_f() - 7",
        ),
        1,
    ),
    "header text of one meaning and two spellings": (
        Shape(
            "static size_t w_f(void) { return sizeof(long); }",
            "w_f() - 8 + w_zero()",
            header=PLAIN_HEADER.replace(
                HEADER_END,
                "#include <stdlib.h>\n#ifdef __clang__\nstatic inline\n#else\nstatic __inline__\n#endif\nint w_zero(void) { return 0; }\n"
                f"{HEADER_END}",
            ),
        ),
        1,
    ),
    "more sizes than clang reports errors by default": (
        Shape(f"static size_t w_f(void) {{ return {' + '.join(['sizeof(int)'] * 25)}; }}", "(w_f() & 0)"),
        25,
    ),
    "options that change what clang reports": (
        Shape(
            "static size_t w_f(void) { return sizeof(struct { char c; int i; }) + sizeof(int); }",
            "(w_f() & 0)",
            flags=("-pedantic-errors", "-Werror", "-Wall", "-Wfatal-errors", "-fmessage-length=40", "-fcolor-diagnostics"),
        ),
        2,
    ),
}
HARNESSES_WITH_AGREEING_CONSTANTS = {
    "assertion on a size": CALLED + "    assert(sizeof(table) == 4);\n",
    "pointer converted to an integer without a cast": "    long w_at = table; (void)w_at; LEANC_ASSUME(count <= sizeof(table));\n" + CALLED,
    "function pointer of another type": "    void (*w_p)(int) = w_tally; (void)w_p; LEANC_ASSUME(count <= sizeof table);\n" + CALLED,
    "verifier built-in": "    LEANC_ASSUME(__CPROVER_r_ok(table, sizeof(table)));\n" + CALLED,
}
VARIABLE_LENGTH_HARNESS = "    unsigned char w_copy[count + 1]; w_copy[0] = 0; LEANC_ASSUME(sizeof(w_copy) <= 5 && w_copy[0] == 0);\n" + CALLED
FRAME = "struct w_frame { va_list args; unsigned char body[4]; };\n"
OFFSETS_ONLY_CLANG_COMPUTES = {
    "index named by an enumerator": ("enum { W_FIRST = 0 };", "offsetof(struct w_frame, body[W_FIRST])", OFFSET_OF_THE_BODY),
    "name in an array bound of the type": (
        "enum { W_ONE = 1 };",
        "offsetof(struct { va_list args; unsigned char body; char pad[W_ONE]; }, body)",
        OFFSET_OF_THE_BODY,
    ),
    "variable index": (
        "static size_t w_first;",
        "offsetof(struct w_frame, body[w_first])",
        f"clang computes no constant for __builtin_offsetof ( struct w_frame , body [ w_first ] ) at {HARNESS_FILE}:16",
    ),
}
VARIABLE_OFFSET = "static size_t w_f(size_t n) {{ return offsetof(struct w_m, d[{index}]); }}"
OFFSETS_WITH_A_VARIABLE_INDEX = {
    "alone": (VARIABLE_OFFSET.format(index="n"), 0, "n"),
    "next to and around a size": (
        VARIABLE_OFFSET.format(index="n * sizeof(char)").replace(";", " + (sizeof(struct w_m) & 0);", 1),
        2,
        "n * sizeof ( char )",
    ),
}
VARIABLE_OFFSETS_INTO_ANOTHER_LAYOUT = {
    "member after an argument list": Shape(
        "#include <stdarg.h>\nstruct w_m { va_list v; unsigned char d[8]; };\n" + VARIABLE_OFFSET.format(index="n"), "w_f(0) / 6"
    ),
    "flexible member of argument lists": Shape(
        "#include <stdarg.h>\nstruct w_m { size_t n; va_list d[]; };\n" + VARIABLE_OFFSET.format(index="n"), "(w_f(1) - 8) / 6"
    ),
}
SIZES_NO_WORD_SPELLS = {
    "distance of argument lists": Shape("#include <stdarg.h>\nstatic va_list w_args[2];", "(size_t)((char *)(w_args + 1) - (char *)w_args) / 6"),
}
TYPES_NAMED_BY_A_TYPEOF = {
    "conditional expression of narrow operands": Shape(
        "static size_t w_f(int c) { signed char a = 1, b = 2; __typeof__(c ? a : b) v = 260; return (size_t)(v / 65); }", "w_f(1)"
    ),
    "comparison": Shape("static size_t w_f(int c) { __typeof__(c > 0) v = 9; return (size_t)v; }", "w_f(1)"),
    "conditional without its middle operand": Shape(
        "static size_t w_f(void) { signed char a = 1; __typeof__(a ?: a) v = 260; return (size_t)(v / 65); }", "w_f()"
    ),
    "array after a comma": Shape(
        "static unsigned char w_a[16];\n"
        "static size_t w_f(void) { __typeof__((0, w_a)) v[1]; return (size_t)((char *)(v + 1) - (char *)v) / 2; }",
        "w_f() & 7",
    ),
}


def _inputs(ctx: BackendContext) -> ProgramInputs:
    inputs = prepare_inputs(ctx, cbmc_limits(ctx), [], with_vacuity=False)
    assert isinstance(inputs, ProgramInputs), inputs.summary
    assert {found for _, found in inputs.project_text} <= {Agreement.SAME_TOKENS, Agreement.SAME_IR}, inputs.project_text
    return inputs


def _constants(ctx: BackendContext) -> dict | ToolProblem:
    return check_constants(ctx, cbmc_limits(ctx), _inputs(ctx), [])


def _with_harness(tmp_path: Path, called: str, harness: str = HARNESS) -> BackendContext:
    assert harness.count(CALLED) == 1
    return layout_project(tmp_path, source=tally_source(""), harness=harness.replace(CALLED, called))


def _refusal(found: dict | ToolProblem, fragment: str) -> None:
    assert isinstance(found, ToolProblem), found
    assert found.outcome is Outcome.ERROR and fragment in found.summary and "no verdict is possible" in found.summary, found.summary
    assert [(diagnostic.rule_id, diagnostic.message) for diagnostic in found.diagnostics] == [(CONSTANT_RULE_ID, found.summary)]


@pytest.mark.parametrize("name", CONSTANTS_ONLY_CLANG_COMPUTES)
def test_a_constant_cbmc_computes_another_way_is_refused(tmp_path, name):
    shape, fragment = CONSTANTS_ONLY_CLANG_COMPUTES[name]
    assert clang_index_is_outside_the_window(tmp_path, shape)
    _refusal(_constants(shape.project(tmp_path)), fragment)


@pytest.mark.parametrize("name", CONSTANTS_ONLY_CLANG_COMPUTES)
def test_without_the_constant_check_cbmc_passes_the_out_of_bounds_write(tmp_path, monkeypatch, name):
    without_the_constant_check(monkeypatch)
    without_the_word_rule(monkeypatch)
    res = run_cbmc(CONSTANTS_ONLY_CLANG_COMPUTES[name][0].project(tmp_path))
    assert res.outcome is Outcome.PASS, res.summary


@pytest.mark.parametrize("name", MORE_CONSTANTS_ONLY_CLANG_COMPUTES)
def test_the_constant_is_found_wherever_the_project_text_holds_it(tmp_path, name):
    shape, fragment = MORE_CONSTANTS_ONLY_CLANG_COMPUTES[name]
    assert clang_runs_the_index_outside_the_window(tmp_path, shape)
    _refusal(_constants(shape.project(tmp_path)), fragment)


def test_the_gate_ends_in_an_error_at_the_place_of_the_constant(tmp_path):
    shape, fragment = CONSTANTS_ONLY_CLANG_COMPUTES["size of va_list"]
    res = run_cbmc(shape.project(tmp_path))
    assert res.outcome is Outcome.ERROR and fragment in res.summary, res.summary
    assert [diagnostic.location for diagnostic in res.diagnostics] == [Location(file=SOURCE_FILE, line=14)]
    assert "constants" not in res.details


def test_a_constant_of_the_harness_is_compared_too(tmp_path):
    ctx = _with_harness(tmp_path, f"    LEANC_ASSUME(count < sizeof(va_list) / 6);\n{CALLED}", VA_LIST_HARNESS)
    _refusal(_constants(ctx), SIZE_OF_VA_LIST.format(place=f"{HARNESS_FILE}:14"))


@pytest.mark.parametrize("name", OFFSETS_ONLY_CLANG_COMPUTES)
def test_an_offset_of_the_harness_is_compared_whatever_names_it_holds(tmp_path, name):
    declared, offset, fragment = OFFSETS_ONLY_CLANG_COMPUTES[name]
    harness = VA_LIST_HARNESS.replace("int main(void)", f"{FRAME}{declared}\nint main(void)")
    ctx = _with_harness(tmp_path, f"    LEANC_ASSUME(count < {offset} / 6);\n{CALLED}", harness)
    _refusal(_constants(ctx), fragment)


@pytest.mark.parametrize("name", AGREEING_CONSTANTS)
def test_constants_both_tools_compute_alike_are_certified(tmp_path, name):
    shape, certified = AGREEING_CONSTANTS[name]
    assert _constants(shape.project(tmp_path)) == {
        SOURCE_FILE: {"certified": certified, "not_compared": []},
        HARNESS_FILE: {"certified": 0, "not_compared": []},
    }


@pytest.mark.parametrize("name", HARNESSES_WITH_AGREEING_CONSTANTS)
def test_a_harness_only_cbmc_reads_may_use_what_clang_warns_about(tmp_path, name):
    found = _constants(_with_harness(tmp_path, HARNESSES_WITH_AGREEING_CONSTANTS[name]))
    assert isinstance(found, dict), found.summary
    assert found[HARNESS_FILE] == {"certified": 1, "not_compared": []}


def test_a_program_that_spells_no_size_needs_no_run_and_a_pass_records_the_constants(tmp_path):
    ctx = Shape("static size_t w_f(void) { return sizeof(long) + _Alignof(int); }", "w_f() - 12").project(tmp_path)
    res = run_cbmc(ctx)
    assert res.outcome is Outcome.PASS, res.summary
    assert res.details["constants"] == {
        SOURCE_FILE: {"certified": 2, "not_compared": []},
        HARNESS_FILE: {"certified": 0, "not_compared": []},
    }
    runs = [invocation.argv for invocation in res.invocations if any("/constants/" in argument for argument in invocation.argv)]
    assert [(CLANG_FLAGS[0] in argv, set(CBMC_FRONT_END_ONLY) <= set(argv)) for argv in runs] == [(True, False), (True, False), (False, True)]
    semantic = compile_translation(ctx.spec).semantic_args
    assert semantic and set(semantic) <= set(runs[-1])


def test_a_counterexample_is_reported_without_a_look_at_the_constants(tmp_path):
    res = run_cbmc(Shape("#include <stdarg.h>", "sizeof(va_list)").project(tmp_path))
    assert res.outcome is Outcome.FAIL and res.failures, res.summary
    assert "constants" not in res.details
    assert not any("/constants/" in argument for invocation in res.invocations for argument in invocation.argv)


@pytest.mark.parametrize("name", OFFSETS_WITH_A_VARIABLE_INDEX)
def test_an_offset_of_the_source_with_a_variable_index_is_listed(tmp_path, name):
    function, certified, index = OFFSETS_WITH_A_VARIABLE_INDEX[name]
    found = _constants(Shape(f"struct w_m {{ int n; unsigned char d[8]; }};\n{function}", "w_f(0) - 4").project(tmp_path))
    assert isinstance(found, dict), found.summary
    listed = f"__builtin_offsetof ( struct w_m , d [ {index} ] ) at {SOURCE_FILE}:3"
    assert found[SOURCE_FILE] == {"certified": certified, "not_compared": [listed]}


@pytest.mark.parametrize("name", VARIABLE_OFFSETS_INTO_ANOTHER_LAYOUT)
def test_the_record_layout_step_refuses_the_type_of_an_offset_that_is_only_listed(tmp_path, name):
    shape = VARIABLE_OFFSETS_INTO_ANOTHER_LAYOUT[name]
    assert clang_runs_the_index_outside_the_window(tmp_path, shape)
    res = run_cbmc(shape.project(tmp_path))
    assert res.outcome is Outcome.ERROR and DISAGREEMENT in res.summary, res.summary


def test_the_size_of_a_variable_length_array_is_no_constant_and_is_refused(tmp_path):
    found = _constants(_with_harness(tmp_path, VARIABLE_LENGTH_HARNESS))
    _refusal(found, f"clang computes no constant for sizeof ( w_copy ) at {HARNESS_FILE}:13 (the size of a variable-length array")


def test_texts_with_other_size_words_are_refused(tmp_path):
    ctx = Shape("static size_t w_f(void) { return _Alignof(int); }", "w_f() - 4").project(tmp_path)
    inputs = _inputs(ctx)
    views = tuple(dataclasses.replace(view, text=view.text.replace("_Alignof", "sizeof")) for view in inputs.clang_views)
    found = check_constants(ctx, cbmc_limits(ctx), dataclasses.replace(inputs, clang_views=views), [])
    _refusal(found, f"the texts of {SOURCE_FILE} that clang and CBMC read do not hold the same")


def test_a_unit_whose_texts_differ_must_not_reach_the_check(tmp_path):
    ctx = Shape("static size_t w_f(void) { return sizeof(int); }", "w_f() - 4").project(tmp_path)
    inputs = _inputs(ctx)
    texts = tuple((source, uncompared_text(source, "no text")) for source, _ in inputs.project_text)
    with pytest.raises(ValueError, match="do not read the same program text"):
        check_constants(ctx, cbmc_limits(ctx), dataclasses.replace(inputs, project_text=texts), [])


def test_a_name_the_check_inserts_is_refused_next_to_a_size(tmp_path):
    shape = Shape("static size_t leanc_constant_0(void) { return sizeof(int); }", "leanc_constant_0() - 4")
    _refusal(_constants(shape.project(tmp_path)), "the name leanc_constant_0, which the constant check inserts itself")


@pytest.mark.parametrize("name", TYPES_NAMED_BY_A_TYPEOF)
def test_the_type_a_typeof_names_is_left_to_the_word_rule(tmp_path, monkeypatch, name):
    ctx = TYPES_NAMED_BY_A_TYPEOF[name].project(tmp_path)
    assert run_cbmc(ctx).outcome is Outcome.INCONCLUSIVE
    without_the_word_rule(monkeypatch)
    assert run_cbmc(ctx).outcome is Outcome.PASS


@pytest.mark.parametrize("name", SIZES_NO_WORD_SPELLS)
def test_open_gap_a_size_no_word_spells_is_not_compared(tmp_path, name):
    shape = SIZES_NO_WORD_SPELLS[name]
    assert clang_runs_the_index_outside_the_window(tmp_path, shape)
    res = run_cbmc(shape.project(tmp_path))
    assert res.outcome is Outcome.PASS, res.summary


def _answering(ctx: BackendContext, answers: dict[str, ProcResult], monkeypatch) -> None:
    run = ctx.run

    def answer(argv, **options):
        found = next((proc for part, proc in answers.items() if any(part in argument for argument in argv)), None)
        return run(argv, **options) if found is None else found

    monkeypatch.setattr(ctx, "run", answer)


def _proc(exit_code: int | None = 0, *, stdout: str = "", stderr: str = "", timed_out: bool = False) -> ProcResult:
    return ProcResult(["tool"], "/", exit_code, None, timed_out, False, 0.0, stdout, stderr)


FAILING_RUNS = {
    "clang values time out": ({"/clang_values/": _proc(None, timed_out=True)}, Outcome.TIMEOUT, "computes the constants of src/w.c timed out"),
    "clang prints no value": (
        {"/clang_values/": _proc(1)},
        Outcome.ERROR,
        f"clang computes no constant for sizeof ( long ) at {SOURCE_FILE}:2",
    ),
    "clang prints a wrong value": (
        {"/clang_values/": _proc(1, stderr="x: error: leanc-constant:0\nx: note: expression evaluates to '9 == -1'\n")},
        Outcome.ERROR,
        "the clang run that confirms the constants of src/w.c failed with exit code 1",
    ),
    "CBMC check times out": ({"/cbmc_check/": _proc(None, timed_out=True)}, Outcome.TIMEOUT, "confirms the constants of src/w.c timed out"),
    "CBMC refuses and shows nothing": (
        {"/cbmc_check/": _proc(6, stdout='[{"messageType": "ERROR", "messageText": "no such type"}]')},
        Outcome.ERROR,
        "CBMC does not accept the constants clang computes for src/w.c (no such type)",
    ),
}


@pytest.mark.parametrize("name", FAILING_RUNS)
def test_a_run_that_gives_no_answer_is_never_an_agreement(tmp_path, monkeypatch, name):
    answers, outcome, fragment = FAILING_RUNS[name]
    ctx = Shape("static size_t w_f(void) { return sizeof(long); }", "w_f() - 8").project(tmp_path)
    inputs = _inputs(ctx)
    _answering(ctx, answers, monkeypatch)
    found = check_constants(ctx, cbmc_limits(ctx), inputs, [])
    assert isinstance(found, ToolProblem) and found.outcome is outcome, found
    assert fragment in found.summary, found.summary


PRELUDE = "typedef unsigned long size_t; struct s { char c; int i; }; int g(int); int h(int, ...);\n"
SIZE = "sizeof(struct s)"
SIZE_AS_SHOWN = "sizeof ( struct s )"
PLACES = {
    "return value": "size_t f(size_t k) { return k + @; }",
    "function nothing calls": "static size_t f(size_t k) { return k + @; }",
    "array bound": "char a[@];",
    "typedef bound": "typedef char a[@];",
    "member bound": "struct t { union { char a[@]; int z; }; };",
    "bit-field width": "struct t { int a : @; };",
    "enumerator": "enum e { A = @ };",
    "static assertion": '_Static_assert(@ == 8, "s");',
    "static assertion in a function": 'int f(void) { _Static_assert(@ == 8, "s"); return 0; }',
    "initialiser": "static size_t v[2] = { 1, @ };",
    "designator": "static int v[9] = { [@] = 3 };",
    "parameter bound": "int p(int a[static @]) { return a[0]; }",
    "parameter bound of a declaration": "int p(int a[@]);",
    "case label": "int f(int k) { switch (k) { case @: return 1; default: return 0; } }",
    "dead branch": "int f(int k) { if (0) { return @; } return k; }",
    "after a return": "int f(int k) { return k; g(@); }",
    "loop": "int f(int k) { for (size_t i = @; i < @; i += @) k++; return k; }",
    "size of an array type": "size_t f(void) { return sizeof(char[@]); }",
    "size of a call": "size_t f(void) { return sizeof(g(@)); }",
    "typeof": "int f(void) { __typeof__(char[@]) a; a[0] = 1; return a[0]; }",
    "alignment of a record": "struct t { char a; } __attribute__((aligned(@)));",
    "alignment specifier": "_Alignas(@) char a;",
    "vector size": "typedef int t __attribute__((vector_size(@)));",
    "subscript": "int f(int *k) { return k[@]; }",
    "operand never evaluated": "int f(int k) { return (0 && @) + (0 ? @ : k) + __builtin_choose_expr(1, k, @); }",
    "compound literal": "int f(void) { return ((int[@]){1})[0]; }",
    "statement expression": "int f(void) { return ({ int z = @; z; }); }",
    "variadic argument": "int f(void) { return h(1, @); }",
    "old-style parameter": "int f(a) int a[@]; { return a[0]; }",
    "offset subscript": "struct t { int a[10]; }; size_t f(void) { return __builtin_offsetof(struct t, a[@]); }",
    "generic selection": "int f(int k) { return _Generic(@, unsigned long: k, default: 0); }",
    "constant query": "int f(void) { return __builtin_constant_p(@); }",
}
PLACES_CBMC_IGNORES = {
    "alignment of a member": "struct t { char a __attribute__((aligned(@))); };",
    "alignment of a typedef": "typedef char t __attribute__((aligned(@)));",
    "alignment of a variable": "char t __attribute__((aligned(@)));",
    "arm a generic selection does not take": "int f(int k) { return _Generic(k, int: k, long: @); }",
    "end of a range designator": "static int v[20] = { [1 ... @] = 2 };",
    "alignment a function promises": "void *p(int) __attribute__((assume_aligned(@)));",
    "argument of an unknown attribute": "int p(int) __attribute__((w_unknown(@)));",
}


def _checked_place(place: str, value: int) -> str:
    text = f'# 1 "{SOURCE_FILE}"\n{PRELUDE}{place.replace("@", SIZE)}\n'
    sites = {number: site for number, site in enumerate(constant_sites(text, lambda name: name)) if site.text == SIZE_AS_SHOWN}
    assert sites
    return rewritten(text, sites, checked_constant(dict.fromkeys(sites, value)))


def _clang_accepts(tmp_path: Path, text: str) -> bool:
    argv = [str(toolchain().clang), "-std=c17", *CLANG_FLAGS, "-x", "cpp-output", "-"]
    return subprocess.run(argv, input=text, cwd=tmp_path, capture_output=True, text=True, check=False).returncode == 0


def _cbmc_accepts(tmp_path: Path, text: str) -> bool:
    (tmp_path / "unit.i").write_text(text)
    argv = [str(toolchain().cbmc), "unit.i", "--c11", *CBMC_FRONT_END_ONLY]
    return subprocess.run(argv, cwd=tmp_path, capture_output=True, text=True, check=False).returncode == 0


@pytest.mark.parametrize("name", [*PLACES, *PLACES_CBMC_IGNORES])
def test_both_tools_accept_the_right_constant_in_every_place(tmp_path, name):
    text = _checked_place({**PLACES, **PLACES_CBMC_IGNORES}[name], 8)
    assert _clang_accepts(tmp_path, text) and _cbmc_accepts(tmp_path, text)


@pytest.mark.parametrize("name", PLACES)
def test_both_tools_refuse_a_wrong_constant_in_every_place(tmp_path, name):
    text = _checked_place(PLACES[name], 16)
    assert not _clang_accepts(tmp_path, text) and not _cbmc_accepts(tmp_path, text)


@pytest.mark.parametrize("name", PLACES_CBMC_IGNORES)
def test_cbmc_does_not_read_the_constant_where_it_ignores_the_construct(tmp_path, name):
    text = _checked_place(PLACES_CBMC_IGNORES[name], 16)
    assert not _clang_accepts(tmp_path, text) and _cbmc_accepts(tmp_path, text)


@pytest.mark.parametrize("value", [1 << 33, 3_000_000_000])
def test_a_wrong_large_constant_is_refused(tmp_path, value):
    text = f'# 1 "{SOURCE_FILE}"\nunsigned long f(void) {{ return sizeof(char[{value}L]); }}\n'
    sites = dict(enumerate(constant_sites(text, lambda name: name)))
    assert _cbmc_accepts(tmp_path, rewritten(text, sites, checked_constant({0: value})))
    assert not _cbmc_accepts(tmp_path, rewritten(text, sites, checked_constant({0: 1})))
    assert _clang_accepts(tmp_path, text) and not _clang_accepts(tmp_path, rewritten(text, sites, discovered_constant))
