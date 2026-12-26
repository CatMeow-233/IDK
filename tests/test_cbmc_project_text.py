from __future__ import annotations

import subprocess
from dataclasses import replace
from pathlib import Path

import pytest
from cbmc_support import make_cbmc_project

from leanc.backends.cbmc import run_cbmc
from leanc.backends.cbmc.execution import ToolProblem, cbmc_limits
from leanc.backends.cbmc.harness_view import harness_view_argv
from leanc.backends.cbmc.program_inputs import CLANG_NOT_FOUND, ProgramInputs, prepare_inputs, preprocessed_harness
from leanc.backends.cbmc.text_agreement import (
    EXTERNAL_INLINE, INCOMPLETE_TYPE, OTHER_CODE, PROJECT_TEXT_RULE_ID, Agreement, ComparedUnit, TextProblem, clang_text,
    project_text_agreement, snapshot_file,
)
from leanc.foundation.reasons import Reason
from leanc.foundation.runner import ProcResult
from leanc.foundation.status import Outcome, Status
from leanc.pipeline.reason_codes import stage_reason_codes
from leanc.rules.project_tokens import first_difference, project_tokens
from leanc.toolchain.context import BackendContext
from leanc.toolchain.tools import find_tool

pytestmark = pytest.mark.usefixtures("needs_cbmc", "needs_clang")

EDITABLE = "src/impl.c"
HARNESS = "harness/h.c"
HEADER = "include/cbmc_fx.h"
DECLARATION = "unsigned window_tally("
FIRST_READ = "unsigned total = 0;"
COUNT_BOUND = "LEANC_ASSUME(count <= 4);"
SAME = {EDITABLE: Agreement.SAME_TOKENS, HARNESS: Agreement.SAME_TOKENS}


def _edit(ctx: BackendContext, rel: str, old: str, new: str) -> None:
    path = ctx.snapshot_dir / rel
    text = path.read_text(encoding="utf-8")
    assert text.count(old) == 1, (rel, old)
    path.write_text(text.replace(old, new), encoding="utf-8")


def _project(tmp_path: Path, header: str = "", slot: str = "", *, src: str = "window_tally", flags: list[str] | None = None) -> BackendContext:
    ctx = make_cbmc_project(
        tmp_path, src=src, harness="window_tally_harness", function="window_tally", header="window_tally", compile_flags=flags
    )
    _edit(ctx, HEADER, DECLARATION, f"{header}\n{DECLARATION}")
    if slot:
        _edit(ctx, EDITABLE, FIRST_READ, f"unsigned total = window[{slot}];")
    return ctx


def _inputs(ctx: BackendContext) -> ProgramInputs:
    inputs = prepare_inputs(ctx, cbmc_limits(ctx), [], with_vacuity=False)
    assert isinstance(inputs, ProgramInputs), inputs.summary
    return inputs


def _agreements(ctx: BackendContext) -> dict[str, Agreement | TextProblem]:
    return dict(_inputs(ctx).project_text)


def _branch(test: str, taken: str, other: str) -> str:
    return f"#if {test}\n{taken}\n#else\n{other}\n#endif"


SLOT_MACRO = _branch("defined(__clang__)", "#define W_SLOT 9", "#define W_SLOT 3")
C99_INLINE = _branch(
    "defined(__clang__)", "inline size_t w_slot(void) { return 9; }", "inline size_t w_slot(void) { return 3; }"
)
GNU_INLINE = C99_INLINE.replace("inline size_t", "extern inline __attribute__((__gnu_inline__)) size_t")
CLANG_ONLY_PRAGMA = '#ifdef __clang__\n#pragma clang diagnostic ignored "-Wunused-parameter"\n#endif'
REGION = "#pragma region window\n#pragma endregion"
FALLTHROUGH = _branch(
    "defined(__GNUC__) && __GNUC__ >= 7", "#define W_NEXT __attribute__((fallthrough))", "#define W_NEXT ((void)0)"
)
FALLTHROUGH += "\nstatic inline size_t w_slot(size_t at) { switch (at) { case 1: W_NEXT; default: return 3; } }"

SHIFT = _branch("defined(__clang__)", "#define W_TWICE(x) ((x) << 1)", "#define W_TWICE(x) ((int)((unsigned)(x) << 1))")
SHIFT_IN = "\n{} static inline size_t w_slot(int at) {{ return (size_t)(W_TWICE(at) + 5); }}"
OTHER_LIFETIME = _branch("defined(__clang__)", "#define W_OPEN {\n#define W_SHUT }", "#define W_OPEN\n#define W_SHUT")
OTHER_LIFETIME += (
    "\nstatic inline size_t w_slot(size_t at) { size_t *last = &at; W_OPEN size_t own = 3; last = &own; W_SHUT return *last; }"
)

UNDEFINED_FOR_CLANG_ONLY = {
    "lifetime": (OTHER_LIFETIME, "w_slot(1)"),
    "shift": (SHIFT + SHIFT_IN.format(""), "w_slot(-1)"),
    "shift no sanitizer reports": (SHIFT + SHIFT_IN.format('__attribute__((no_sanitize("undefined", "integer")))'), "w_slot(-1)"),
    "folded overflow": (
        _branch("defined(__clang__)", "#define W_LEAST (2147483647 + 1)", "#define W_LEAST (-2147483647 - 1)"),
        "W_LEAST < 0 ? 3 : 2",
    ),
    "bound of a variable length array": (
        _branch("defined(__clang__)", "#define W_SIZE(n) (n)", "#define W_SIZE(n) ((unsigned)(n))")
        + "\nstatic inline size_t w_slot(int n) { char room[W_SIZE(n)]; room[0] = 3; return (size_t)room[0]; }",
        "w_slot(-1)",
    ),
    "division by zero": (
        _branch("defined(__clang__)", "#define W_HUGE (1.0 / 0.0)", "#define W_HUGE __builtin_inf()")
        + "\nstatic inline size_t w_slot(double least) { return W_HUGE > least ? 3 : 2; }",
        "w_slot(1.0)",
    ),
    "unsigned wrap": (_branch("defined(__clang__)", "#define W_SLOT (4294967295u + 4u)", "#define W_SLOT 3u"), "W_SLOT"),
}

FLOAT_TYPE = _branch("defined(__clang__)", "typedef double w_real;", "typedef _Float32x w_real;")

OTHER_PROGRAMS = {
    "compiler branch": (SLOT_MACRO, "W_SLOT", []),
    "standard branch": (_branch("__STDC_VERSION__ >= 201710L", "#define W_SLOT 9", "#define W_SLOT 3"), "W_SLOT", ["-std=c17"]),
    "header search": (_branch("__has_include(<arm_acle.h>)", "#define W_SLOT 9", "#define W_SLOT 3"), "W_SLOT", []),
    "trigraph in a string": ('#define W_TAG "a??/0"', "sizeof(W_TAG) == 3 ? 9 : 3", ["-std=c17"]),
    "C99 inline": (C99_INLINE, "w_slot()", []),
    "C99 inline when optimised": (C99_INLINE, "w_slot()", ["-O2"]),
    "C99 inline this unit never calls": (C99_INLINE, "3", []),
    "gnu inline": (GNU_INLINE, "w_slot()", []),
    "gnu inline clang does not emit": (GNU_INLINE.replace("(__gnu_inline__)", "(__gnu_inline__, noinline)"), "w_slot()", []),
    "gnu inline when optimised": (GNU_INLINE, "w_slot()", ["-O2"]),
    "leaf attribute in a string": (
        _branch("defined(__clang__)", '#define W_TAG "__nothrow__))"', '#define W_TAG "__nothrow__ , __leaf__))"'),
        "sizeof(W_TAG) == 14 ? 9 : 3",
        [],
    ),
    "type only gcc has": (FLOAT_TYPE, "sizeof(w_real) == 8 ? 3 : 9", []),
    "selection on a type only gcc has": (
        _branch("defined(__clang__)", "#define W_SAME 0", "#define W_SAME __builtin_types_compatible_p(_Float32x, float)"),
        "W_SAME ? 9 : 3",
        [],
    ),
    "type only gcc has completed": (f"struct {INCOMPLETE_TYPE} {{ double real; }};\n{FLOAT_TYPE}", "sizeof(w_real) == 8 ? 3 : 9", []),
    "glibc attribute in a string": (
        _branch("defined(__clang__)", '#define W_TAG ""', '#define W_TAG "__attribute__ ((__malloc__ (free, 1)))"'),
        "sizeof(W_TAG) == 1 ? 9 : 3",
        [],
    ),
}

WIDTH_OF_LIBRARY_TYPE = """
#include <stdint.h>
static inline size_t w_slot(size_t at) { uint16_t wide = (uint16_t)(at + 256u); return wide > 255u ? 9 : 3; }"""
NARROW = "#define __uint16_t unsigned char"
MANY_LINES = "\n#define W_UNUSED" * 20
OTHER_INLINE_BODY = "#define __OPTIMIZE__ 1\n#undef __NO_INLINE__\n#define strtol w_text_to_long"
FOR_CBMC_ONLY = {
    "compiler branch": _branch("defined(__clang__)", "", NARROW),
    "far above the include": _branch("defined(__clang__)", "", NARROW) + MANY_LINES,
    "comment that a trigraph continues": f"//??/\n{NARROW}",
    "body of a library inline function": _branch("defined(__clang__)", "", OTHER_INLINE_BODY) + "\n#include <stdlib.h>",
}
COMPATIBILITY = "#ifndef __always_inline\n#define __always_inline inline __attribute__((always_inline))\n#endif\n#include <math.h>"

HARMLESS_BRANCHES = {
    "macro math.h reads": (COMPATIBILITY, "3"),
    "region pragma after math.h": (f"#include <math.h>\n{REGION}", "3"),
    "region pragma": (REGION, "3"),
    "region pragma after stdlib.h and stdio.h": (f"#include <stdio.h>\n#include <stdlib.h>\n{REGION}", "3"),
    "fallthrough": (FALLTHROUGH, "w_slot(count)"),
    "nullability": (
        _branch("defined(__clang__)", "#define W_NN _Nonnull", "#define W_NN")
        + "\nstatic inline size_t w_slot(const void *W_NN at) { (void)at; return 3; }",
        "w_slot(table)",
    ),
    "asserts under a strict standard": (f"#include <assert.h>\n{FALLTHROUGH}", "(__extension__ ({ assert(count < 5); w_slot(count); }))"),
    "fallback after stdio.h read the macro": ("#include <stdio.h>\n#ifndef __always_inline\n#define __always_inline inline\n#endif\n#include <stdlib.h>", "3"),
    "attribute before inline": (
        "static __attribute__((always_inline)) inline size_t w_last(void) { return 3; }\n" + FALLTHROUGH, "w_last() + w_slot(count) - 3"
    ),
    "forced inline": (
        _branch("defined(__clang__)", "#define W_FORCED static inline", "#define W_FORCED static __inline__ __attribute__((__always_inline__))")
        + "\nW_FORCED size_t w_slot(size_t at) { return at < 5 ? 3 : 2; }",
        "w_slot(count)",
    ),
    "assembly after a longer text": (
        FALLTHROUGH + '\nstatic inline void w_relax(void) { __asm__ volatile("pause" ::: "memory"); }', "(w_relax(), w_slot(count))"
    ),
    "own min above a library header": ("#define min(a, b) ((a) < (b) ? (a) : (b))\n#include <string.h>\n" + FALLTHROUGH, "min(w_slot(count), 9)"),
    "static inline spelling": (
        _branch("__STDC_VERSION__ >= 201710L", "#define W_INLINE static inline", "#define W_INLINE static __inline__")
        + "\nW_INLINE size_t w_slot(void) { return 3; }",
        "w_slot()",
    ),
}

NO_HINT = "__warn_unused_result__"
OPTIMISER_HINTS = {
    "cold": ("cold", NO_HINT),
    "hot": ("__hot__", NO_HINT),
    "leaf": ("__leaf__", NO_HINT),
    "allocated size": ("__alloc_size__(1)", NO_HINT),
    "never null": ("returns_nonnull", NO_HINT),
    "freeing function": ("malloc, __malloc__(w_put, 1)", NO_HINT),
    "freeing function beside an older hint": ("__malloc__(w_put, 1)", "__malloc__"),
    "never inlined": ("noinline", NO_HINT),
}
NEWER_THAN_THE_GCC_CLANG_CLAIMS_TO_BE = "__GNUC__ > 4 || (__GNUC__ == 4 && __GNUC_MINOR__ >= 3)"
HINTED = "\nvoid w_put(void *used);\nW_HINT void *w_get(size_t size);\nstatic inline size_t w_slot(void) { return w_get(1) ? 3 : 2; }"

LINE_NUMBER = "#define W_AT(at) w_at((at), __LINE__)\nstatic inline size_t w_at(size_t at, int line) { return line > 0 ? at : 0; }"

REFUSED_HONEST_BRANCHES = {
    "line number of a call over several lines": (LINE_NUMBER, "W_AT(3 +\n 0)", []),
    "optimised build": (_branch("defined(__OPTIMIZE__)", "#define W_PURE __attribute__((pure))", "#define W_PURE") + "\nW_PURE", "3", ["-O2"]),
}


@pytest.mark.parametrize("header, slot, flags", OTHER_PROGRAMS.values(), ids=OTHER_PROGRAMS)
def test_text_that_only_one_tool_reads_is_a_problem(tmp_path, header, slot, flags):
    found = _agreements(_project(tmp_path, header, slot, flags=flags))[EDITABLE]
    assert isinstance(found, TextProblem), found
    assert f"clang -E and cbmc --preprocess of {EDITABLE} print different project text at {found.location.short()}" in found.reason


@pytest.mark.parametrize("header, slot", UNDEFINED_FOR_CLANG_ONLY.values(), ids=UNDEFINED_FOR_CLANG_ONLY)
@pytest.mark.parametrize("flags", [[], ["-std=c17", "-O2"]], ids=["defaults", "c17-O2"])
def test_undefined_behaviour_in_the_text_of_clang_only_is_a_problem(tmp_path, header, slot, flags):
    assert isinstance(_agreements(_project(tmp_path, header, slot, flags=flags))[EDITABLE], TextProblem)


@pytest.mark.parametrize("header, slot", HARMLESS_BRANCHES.values(), ids=HARMLESS_BRANCHES)
@pytest.mark.parametrize("flags", [[], ["-std=c17", "-O2"]], ids=["defaults", "c17-O2"])
def test_a_branch_that_compiles_to_the_same_program_is_accepted(tmp_path, header, slot, flags):
    found = _agreements(_project(tmp_path, header, slot, flags=flags))
    assert set(found.values()) <= {Agreement.SAME_TOKENS, Agreement.SAME_IR}, found
    assert found[EDITABLE] is Agreement.SAME_IR


@pytest.mark.parametrize("newer, older", OPTIMISER_HINTS.values(), ids=OPTIMISER_HINTS)
def test_an_optimiser_hint_for_newer_compilers_is_accepted(tmp_path, newer, older):
    hints = [f"#define W_HINT __attribute__(({hint}))" for hint in (newer, older)]
    header = _branch(NEWER_THAN_THE_GCC_CLANG_CLAIMS_TO_BE, *hints) + HINTED
    assert _agreements(_project(tmp_path, header, "w_slot()", flags=["-std=c17", "-O2"]))[EDITABLE] is Agreement.SAME_IR


@pytest.mark.parametrize("header, slot, flags", REFUSED_HONEST_BRANCHES.values(), ids=REFUSED_HONEST_BRANCHES)
def test_a_branch_clang_cannot_compare_is_refused(tmp_path, header, slot, flags):
    assert isinstance(_agreements(_project(tmp_path, header, slot, flags=flags))[EDITABLE], TextProblem)


@pytest.mark.parametrize("change", FOR_CBMC_ONLY.values(), ids=FOR_CBMC_ONLY)
@pytest.mark.parametrize("flags", [["-std=c17"], ["-std=c17", "-O2"]], ids=["O0", "O2"])
def test_a_macro_that_changes_a_library_header_for_one_tool_is_a_problem(tmp_path, change, flags):
    found = _agreements(_project(tmp_path, change + WIDTH_OF_LIBRARY_TYPE, 'w_slot(count) + (size_t)atoi("0")', flags=flags))[EDITABLE]
    assert isinstance(found, TextProblem) and found.location.file == HEADER
    assert "is outside the project and not compared, reads the macro" in found.reason


def test_a_macro_file_that_changes_a_library_header_for_one_tool_is_a_problem(tmp_path):
    ctx = _project(tmp_path, '#include "w_config.h"' + WIDTH_OF_LIBRARY_TYPE, "w_slot(count)")
    config = Path(HEADER).with_name("w_config.h")
    (ctx.snapshot_dir / config).write_text(_branch("defined(__clang__)", "", NARROW), encoding="utf-8")
    found = _agreements(ctx)[EDITABLE]
    assert isinstance(found, TextProblem) and (found.location.file, found.location.line) == (str(config), 4)


def test_a_macro_of_the_command_line_that_names_a_project_macro_is_followed(tmp_path):
    pick = _branch("defined(__clang__)", "#define W_PICK unsigned short", "#define W_PICK unsigned char")
    ctx = _project(tmp_path, pick + WIDTH_OF_LIBRARY_TYPE, "w_slot(count)", flags=["-D__uint16_t=W_PICK"])
    assert "reads the macro W_PICK" in _agreements(ctx)[EDITABLE].reason


@pytest.mark.parametrize(
    "header",
    ["#define _GNU_SOURCE\n#include <math.h>", "#include <math.h>\n#ifndef M_PI\n#define M_PI 3.14\n#endif\n#include <string.h>"],
    ids=["feature test macro", "fallback after the include"],
)
def test_ordinary_macros_around_library_headers_need_no_compile(tmp_path, header):
    assert _agreements(_project(tmp_path, header, "3", flags=["-std=c17"])) == SAME


GNU_FOR_CLANG = _branch("defined(__clang__)", "#define _GNU_SOURCE", "") + "\n#include <stdlib.h>"
GNU_FOR_CBMC = _branch("defined(__clang__)", "", "#define _GNU_SOURCE") + "\n#include <stdlib.h>"
READS_A_NUMBER = 'strtol("0b11", 0, 0)'


@pytest.mark.parametrize(
    ("header", "bound"),
    [(GNU_FOR_CLANG, "__isoc23_strtol to clang and strtol to CBMC"), (GNU_FOR_CBMC, "strtol to clang and __isoc23_strtol to CBMC")],
    ids=["clang", "CBMC"],
)
def test_a_library_function_that_is_another_one_to_one_tool_is_a_problem(tmp_path, header, bound):
    result = run_cbmc(_project(tmp_path, header, READS_A_NUMBER, flags=["-std=c17"]))
    [problem] = result.details["project_text"]["problems"]
    assert problem["reason"].startswith(f"strtol() of {EDITABLE} is the library function {bound}, so CBMC checked")
    assert f"{OTHER_CODE}, first in window_tally()" in problem["reason"] and problem["reason"] in result.summary
    assert Reason.PROJECT_TEXT_DIFFERS in {code.code for code in stage_reason_codes(result)}


@pytest.mark.parametrize(
    ("header", "slot", "agreement"),
    [
        (GNU_FOR_CLANG, 'atoi("3")', Agreement.SAME_TOKENS),
        (GNU_FOR_CLANG, "(__extension__ ({ size_t strtol = 3; strtol; }))", Agreement.SAME_IR),
        ("#define _GNU_SOURCE\n#include <stdlib.h>", READS_A_NUMBER, Agreement.SAME_TOKENS),
    ],
    ids=["not named", "a variable", "both tools"],
)
def test_a_library_function_that_is_the_same_one_or_not_called_is_none(tmp_path, header, slot, agreement):
    assert _agreements(_project(tmp_path, header, slot, flags=["-std=c17"]))[EDITABLE] is agreement


def test_the_function_whose_code_differs_is_named(tmp_path):
    slot = "static inline size_t w_slot(void) { return W_SLOT; }"
    found = _agreements(_project(tmp_path, f"{REGION}\n{SLOT_MACRO}\n{slot}", "w_slot()"))[EDITABLE]
    assert "region" in found.reason and f"{OTHER_CODE}, first in w_slot()" in found.reason


def test_a_diagnostic_pragma_for_clang_only_needs_no_compile(tmp_path):
    ctx = _project(tmp_path, f"#include <math.h>\n#include <assert.h>\n{CLANG_ONLY_PRAGMA}", "3", flags=["-std=c17"])
    assert _agreements(ctx) == SAME


def test_a_project_without_branches_has_the_same_tokens_and_no_extra_compile(tmp_path):
    ctx = _project(tmp_path)
    assert _agreements(ctx) == SAME
    assert not (ctx.build_dir / "cbmc" / "project_text").exists()


def test_the_gate_is_inconclusive_with_a_reason_a_location_and_a_code(tmp_path):
    result = run_cbmc(_project(tmp_path, SLOT_MACRO, "W_SLOT"))
    assert result.outcome is Outcome.INCONCLUSIVE and result.status is Status.UNKNOWN, result.summary
    assert result.failures == []
    (problem,) = result.details["project_text"]["problems"]
    assert result.details["project_text"]["agreement"] == {HARNESS: Agreement.SAME_TOKENS.value}
    assert problem["source"] == EDITABLE and problem["reason"] in result.summary
    assert "(clang: '9 ] ;" in problem["reason"] and "CBMC: '3 ] ;" in problem["reason"]
    assert PROJECT_TEXT_RULE_ID in {diagnostic.rule_id for diagnostic in result.diagnostics}
    (code,) = stage_reason_codes(result)
    assert code.code is Reason.PROJECT_TEXT_DIFFERS and code.detail == problem["reason"]
    assert code.location.file == EDITABLE and code.location.line == problem["location"]["line"]


def test_a_real_counterexample_stays_one_next_to_a_text_problem(tmp_path):
    result = run_cbmc(_project(tmp_path, SLOT_MACRO, "W_SLOT", src="window_tally_overflow"))
    assert result.outcome is Outcome.FAIL and result.status is Status.COUNTEREXAMPLE_FOUND, result.summary
    assert any(failure.location.file == EDITABLE for failure in result.failures)
    assert {code.code for code in stage_reason_codes(result)} == {Reason.GATE_FAILED, Reason.PROJECT_TEXT_DIFFERS}


@pytest.mark.parametrize("test", ["defined(__clang__)", "__STDC_VERSION__ >= 201710L"], ids=["compiler", "standard"])
def test_a_harness_bound_that_depends_on_the_tool_is_a_problem(tmp_path, test):
    ctx = _project(tmp_path, _branch(test, "#define W_MOST 4", "#define W_MOST 3"), flags=["-std=c17"])
    _edit(ctx, HARNESS, COUNT_BOUND, "LEANC_ASSUME(count <= W_MOST);")
    found = _agreements(ctx)
    assert found[EDITABLE] is Agreement.SAME_TOKENS and isinstance(found[HARNESS], TextProblem)


def test_a_harness_that_moves_lines_is_not_compared_and_does_not_pass(tmp_path):
    ctx = _project(tmp_path)
    _edit(ctx, HARNESS, COUNT_BOUND, f'{COUNT_BOUND}\n#line 7 "{HARNESS}"')
    result = run_cbmc(ctx)
    assert result.outcome is Outcome.INCONCLUSIVE, result.summary
    assert f"the project text clang reads for {HARNESS} cannot be compared with the text CBMC checked" in result.summary
    assert "sets line markers" in result.summary


def test_the_harness_is_read_with_the_gnu_variant_of_the_last_standard(tmp_path):
    ctx = _project(tmp_path, flags=["-std=c11", "-DNDEBUG"])
    argv = harness_view_argv("clang", ctx, HARNESS)
    assert [option for option in argv if option.startswith("-std=")][-1] == "-std=gnu11"
    assert argv.index("-UNDEBUG") > argv.index("-DNDEBUG") and "-D__CPROVER__" in argv
    assert _agreements(ctx) == SAME


def test_without_clang_the_gate_is_an_error(tmp_path):
    ctx = _project(tmp_path)
    ctx.tools = replace(ctx.tools, clang=None)
    result = run_cbmc(ctx)
    assert result.outcome is Outcome.ERROR and result.summary == CLANG_NOT_FOUND and result.invocations == []


def test_the_approval_review_reads_the_harness_without_clang(tmp_path):
    ctx, invocations = _project(tmp_path), []
    assert isinstance(preprocessed_harness(ctx, cbmc_limits(ctx), invocations), str)
    assert [invocation.tool for invocation in invocations] == ["cbmc"]


LIBRARY_LIMITS = """
#include <float.h>
#include <inttypes.h>
#include <limits.h>
#include <math.h>
#include <stdint.h>
static inline size_t w_slot(void)
{
    static const double real[] = {DBL_MAX, DBL_MIN, DBL_EPSILON, DBL_TRUE_MIN, FLT_MAX, FLT_MIN, FLT_EPSILON, FLT_TRUE_MIN};
    static const uint64_t whole[] = {INT_MAX, UINT_MAX, LONG_MAX, ULONG_MAX, LLONG_MAX, SIZE_MAX, UINT64_MAX, WCHAR_MAX, UINT64_C(7)};
    return real[0] > 1.0 && whole[0] > 1 ? 3 : 2;
}"""
RESPELLED_BY_GCC = {
    "2147483647": "0x7fffffff",
    "9223372036854775807L": "0x7fffffffffffffffL",
    "9223372036854775807LL": "0x7fffffffffffffffLL",
    "1.7976931348623157e+308": "((double)1.79769313486231570814527423731704357e+308L)",
    "2.2250738585072014e-308": "((double)2.22507385850720138309023271733240406e-308L)",
    "2.2204460492503131e-16": "((double)2.22044604925031308084726333618164062e-16L)",
    "4.9406564584124654e-324": "((double)4.94065645841246544176568792868221372e-324L)",
    "3.40282347e+38F": "3.40282346638528859811704183484516925e+38F",
    "1.17549435e-38F": "1.17549435082228750796873653722224568e-38F",
    "1.40129846e-45F": "1.40129846432481707092372958328991613e-45F",
}


def test_the_limits_of_the_library_are_the_same_text(tmp_path):
    assert _agreements(_project(tmp_path, LIBRARY_LIMITS, "w_slot()", flags=["-std=c17"]))[EDITABLE] is Agreement.SAME_TOKENS


def test_cbmc_and_clang_give_every_respelled_constant_one_value_and_type(tmp_path):
    source = tmp_path / "constants.c"
    same = [f"({ours}) == ({theirs}) && sizeof({ours}) == sizeof({theirs})" for ours, theirs in RESPELLED_BY_GCC.items()]
    checks = "".join(f'    __CPROVER_assert({text}, "same");\n' for text in same)
    source.write_text(f"int main(void)\n{{\n{checks}}}\n", encoding="utf-8")
    proven = subprocess.run([find_tool("cbmc"), str(source)], capture_output=True, text=True, timeout=120, check=False)
    assert proven.returncode == 0 and f"0 of {len(same)} failed" in proven.stdout, proven.stdout
    source.write_text("".join(f'_Static_assert({text}, "same");\n' for text in same), encoding="utf-8")
    compiled = subprocess.run([find_tool("clang"), "-fsyntax-only", str(source)], capture_output=True, text=True, timeout=120, check=False)
    assert compiled.returncode == 0, compiled.stderr
    assert all(_same_number(ours, theirs) for ours, theirs in RESPELLED_BY_GCC.items())


def _same_number(ours: str, theirs: str) -> bool:
    marker = f'# 1 "{EDITABLE}"\n'
    tokens = [project_tokens(marker + text, {EDITABLE: EDITABLE}.get) for text in (ours, theirs)]
    return first_difference(*tokens) is None


def test_text_of_a_file_name_that_names_no_file_counts_as_project_text(tmp_path):
    named = snapshot_file(_project(tmp_path))
    assert [named(name) for name in ("<x>", f"src/../{EDITABLE}", "/usr/include/stdio.h")] == ["<x>", EDITABLE, None]


MODULE = "; ModuleID = 'unit'\ndefine i32 @f()\n"


def _result(stdout: str = MODULE, **changes) -> ProcResult:
    given = {"exit_code": 0, "signal": None, "timed_out": False, "output_truncated": False, "duration_s": 0.0, "stderr": ""}
    return ProcResult(argv=["clang"], cwd="", stdout=stdout, **{**given, **changes})


def _agreement(
    ctx: BackendContext, results: list[ProcResult], by_clang: str = "int a;", by_cbmc: str = "int b;"
) -> Agreement | TextProblem | ToolProblem:
    texts, runs = [f'# 1 "{EDITABLE}"\n{text}\n' for text in (by_clang, by_cbmc)], iter(results)
    unit = ComparedUnit(EDITABLE, ["clang", "-E", EDITABLE], texts[1], ctx.build_dir / "list", ctx.build_dir / "ir" / "unit.i")
    return project_text_agreement(ctx, cbmc_limits(ctx), unit, texts[0], lambda label, argv: next(runs))


def test_a_file_is_read_once_whatever_the_number_of_line_markers(tmp_path, monkeypatch):
    ctx, reads, read_text = _project(tmp_path), [], Path.read_text
    monkeypatch.setattr(Path, "read_text", lambda path, **how: reads.append(path) or read_text(path, **how))
    text = f'int a;\n# 40 "{EDITABLE}"\nint b;\n# 80 "{EDITABLE}"\nint c;'
    assert _agreement(ctx, [], text, text) is Agreement.SAME_TOKENS
    assert reads == [ctx.snapshot_dir / EDITABLE]


def test_equal_output_that_is_no_module_accepts_nothing(tmp_path):
    assert isinstance(_agreement(_project(tmp_path), [_result("clang version 18.1.3\n")] * 2), TextProblem)


@pytest.mark.parametrize("swapped", [False, True], ids=["only CBMC", "only clang"])
def test_an_outside_file_that_one_tool_enters_is_read(tmp_path, swapped):
    ctx, outside = _project(tmp_path), tmp_path / "outside.h"
    outside.write_text("int W_PICK;\n", encoding="utf-8")
    (ctx.snapshot_dir / EDITABLE).write_text("#define W_PICK a\n", encoding="utf-8")
    texts = ["", f'\n# 1 "{outside}" 1 3\nint a;\n# 3 "{EDITABLE}" 2\n']
    found = _agreement(ctx, [_result(), _result("")], *(reversed(texts) if swapped else texts))
    assert isinstance(found, TextProblem) and str(outside) in found.reason


def test_an_inline_body_of_an_outside_file_that_clang_can_leave_out_accepts_nothing(tmp_path):
    ctx, outside = _project(tmp_path), tmp_path / "outside.h"
    outside.write_text("inline int w_get(void) { return W_PICK; }\n", encoding="utf-8")
    (ctx.snapshot_dir / EDITABLE).write_text("#define W_PICK a\n", encoding="utf-8")
    text = f'\n# 1 "{outside}" 1 3\ninline int w_get(void) {{ return a; }}\n# 3 "{EDITABLE}" 2\n'
    found = _agreement(ctx, [_result(), _result()], text, text)
    assert isinstance(found, TextProblem) and EXTERNAL_INLINE in found.reason


@pytest.mark.parametrize(
    "hidden", ["inline int f(void) { return 9; }", '__attribute__((__no_sanitize__("shift"))) int f(void);'], ids=["inline", "no_sanitize"]
)
def test_code_the_ir_need_not_show_in_one_text_accepts_nothing(tmp_path, hidden):
    ctx, plain = _project(tmp_path), "int f(void);"
    assert _agreement(ctx, [_result()] * 2, plain, "int f(void); int g;") is Agreement.SAME_IR
    assert isinstance(_agreement(ctx, [_result()] * 2, hidden, plain), TextProblem)
    assert isinstance(_agreement(ctx, [_result()] * 2, plain, hidden), TextProblem)


def test_a_clang_run_that_writes_no_include_list_is_an_error(tmp_path):
    ctx = _project(tmp_path)
    unit = ComparedUnit(EDITABLE, ["clang", "-E", EDITABLE], "", ctx.build_dir / "list", ctx.build_dir / "unit.i")
    problem = clang_text(ctx, cbmc_limits(ctx), unit, lambda label, argv: _result(f'# 1 "{EDITABLE}"\n'))
    assert isinstance(problem, ToolProblem) and problem.outcome is Outcome.ERROR and "wrote no include list" in problem.summary


INCOMPLETE_COMPILES = {
    "nothing printed": ({"stdout": ""}, "printed no LLVM module"),
    "exit code": ({"exit_code": 1, "stderr": "x.c:1:1: error: no"}, "failed with exit code 1: x.c:1:1: error: no"),
    "timeout": ({"timed_out": True, "exit_code": None}, "timed out after"),
    "truncated": ({"output_truncated": True}, "was truncated"),
    "not started": ({"error": "not started", "exit_code": None}, "could not be started"),
}


@pytest.mark.parametrize("changes, shown", INCOMPLETE_COMPILES.values(), ids=INCOMPLETE_COMPILES)
@pytest.mark.parametrize("failing_run", [0, 1], ids=["text of clang", "text of CBMC"])
def test_a_compile_without_a_result_accepts_nothing_and_is_named(tmp_path, changes, shown, failing_run):
    results = [_result(), _result()]
    results[failing_run] = _result(**changes)
    found = _agreement(_project(tmp_path), results)
    if "timed_out" in changes:
        assert isinstance(found, ToolProblem) and found.outcome is Outcome.TIMEOUT and shown in found.summary
    else:
        assert isinstance(found, TextProblem) and shown in found.reason and "(clang: 'a ;'; CBMC: 'b ;')" in found.reason


def test_only_equal_code_accepts_a_difference(tmp_path):
    ctx = _project(tmp_path)
    assert _agreement(ctx, [_result(), _result()]) is Agreement.SAME_IR
    found = _agreement(ctx, [_result(), _result(MODULE.replace("@f", "@g"))])
    assert isinstance(found, TextProblem) and "not compile the two texts to the same code" in found.reason


def test_a_compile_that_times_out_is_no_text_difference(tmp_path):
    ctx = _project(tmp_path, FALLTHROUGH, "w_slot(count)")
    run = ctx.run

    def stalled(argv, **how):
        proc = run(argv, **how)
        return replace(proc, timed_out=True, exit_code=None) if "-emit-llvm" in argv else proc

    ctx.run = stalled
    result = run_cbmc(ctx)
    assert result.outcome is Outcome.INCONCLUSIVE and f"clang code of {EDITABLE} timed out" in result.summary
    assert "print different project text" not in result.summary
