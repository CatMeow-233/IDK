from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path

import pytest
from wp_support import (
    ADD_C,
    ADD_H,
    GOOD_CONTRACT,
    PASS_CONSOLE,
    PASSING,
    PROOF_GOALS,
    SMOKE_GOAL,
    compare_without_proving,
    fake_framac,
    fake_goal,
    fake_run,
    make_project,
)

from leanc.backends.c_interface import AST_DUMP_FLAGS, unit_ast_argv
from leanc.backends.cbmc.constant_agreement import CONSTANT_RULE_ID
from leanc.backends.cbmc.text_agreement import PROJECT_TEXT_RULE_ID
from leanc.backends.clang import preprocess_argv
from leanc.backends.wp import clang_agreement, run_wp
from leanc.backends.wp.annotation_agreement import EXPANSION_FLAGS
from leanc.backends.wp.clang_agreement import (
    CONSTANT_CONSEQUENCE,
    CONTRACT_CONSEQUENCE,
    FRAMA_C_HEADERS_FLAGS,
    LIBRARY_BRANCH,
    MACRO_CONSEQUENCE,
    TEXT_CONSEQUENCE,
)
from leanc.backends.wp.library_reads import HIDDEN_CHANGE, NUMBER_IN_THE_BUILD, RESERVED_NAME_FLAGS
from leanc.foundation.reasons import Reason
from leanc.foundation.runner import ProcResult
from leanc.foundation.status import Outcome
from leanc.pipeline.reason_codes import stage_reason_codes
from leanc.toolchain.context import BackendContext

PLAIN_HEADER = ADD_H.format(contract="")
VA_LIST_HEADER = PLAIN_HEADER.replace("int add(", "#include <stdarg.h>\n#define WIDTH sizeof(va_list)\nint add(")
NO_SYSTEM_HEADERS = FRAMA_C_HEADERS_FLAGS[0]
FIRST_PROOF_LOG = "wp_log"
REPEATED_SMOKE_LOG = "wp-smoke-0_log"
CLANG_TEXT = '# 1 "src/impl.c"\nint limit = 1;\n'
DUMPED_MACRO = "#define LIMIT 1"
PROVED_TEXT = f'# 0 "{{unit}}"\n{DUMPED_MACRO}\n/* kept */ int limit = 1;\n'
OTHER_TEXT = PROVED_TEXT.replace("= 1", "= 2")
LATIN_1_TEXT = PROVED_TEXT.replace("1;", '"\ufffd";')
UNION_WARNING = "[wp:union] src/impl.c:1: Warning: Accessing union fields\n"
SKEWED_C = '#include "add.h"\n\nint add(int a, int b)\n{\n    return a + b + SKEW;\n}\n'
SECOND_SOURCE = "src/second.c"
SKEWED_SECOND_C = '#include "add.h"\n\nint second(void)\n{\n    return SKEW;\n}\n'
SKEW_TESTS = ("defined(__clang__)", "defined(__GNUC__)", "__STDC_VERSION__ > 201112L", "!defined(__FRAMAC__)")
LIBRARY_TESTS = ("defined(__GLIBC__)", "!__has_include(<__fc_builtin.h>)")
MACROS_THE_LIBRARY_READS = {
    "a type for one tool": ("__UINT16_T", "#ifndef __clang__\n#define __UINT16_T unsigned char\n#endif\n#include <stdint.h>"),
    "a type of Frama-C's library": ("__UINT16_T", "#include <stddef.h>\n#define __UINT16_T unsigned char\n#include <stdint.h>"),
    "a type of the build's library": ("__uint16_t", "#include <sys/types.h>\n#define __uint16_t unsigned char\n#include <stdint.h>"),
    "a contract": ("valid_read_string", "#define valid_read_string(s) \\true\n#include <string.h>"),
    "a logic function": ("__ANNOT_BACKSLASH__min", "#define __ANNOT_BACKSLASH__min(a, b) 0\n#include <string.h>"),
    "a macro of Frama-C's library": ("SCHAR_MAX", "#include <limits.h>\n#undef SCHAR_MAX\n#define SCHAR_MAX 3"),
    "a macro of the build's library": ("__INT_MAX__", "#include <limits.h>\n#define __INT_MAX__ 3"),
    "a pasted macro": ("W_UL", "#include <stdint.h>\n#define W_UL 4\n#define W_ULL 3\n#define WIDE UINTMAX_C(W_)"),
    "a macro pasted twice": (
        "W_UL",
        "#include <stdint.h>\n#define W_UL 4\n#define W_ULL 3\n#define JOIN(a, b) a ## b\n#define WRAP(c) UINTMAX_C(c)\n#define WIDE WRAP(JOIN(W, _))",
    ),
}
READS_ONLY_ONE_LIBRARY_HAS = {
    "a type": ("#include <stddef.h>", "__WCHAR_TYPE__=__INT8_TYPE__"),
    "a macro": ("#include <limits.h>", "__SCHAR_MAX__=3"),
}
HARMLESS_RESERVED_NAME = "src/impl.c:5:9: error: identifier '__own' is reserved because it starts with '__'\n"
CAPTURED_LIBRARY_NAMES = {
    "Frama-C's errno": ("__fc_errno", "int __fc_errno = 0;"),
    "glibc's errno": ("__errno_location", "int *(*__errno_location)(void) = 0;"),
    "a pasted name": ("__fc_errno", "int JOIN(__fc_, errno) = 0;"),
}
LIMIT_BY_COMPILER = "#ifdef __clang__\n#define LIMIT 8\n#else\n#define LIMIT 4\n#endif"
CONTRACT = "/*@ requires 0 <= a <= {limit} && 0 <= b <= {limit}; */"
CONTRACTS_BY_COMPILER = {
    "a branch": f"{LIMIT_BY_COMPILER}\n{CONTRACT.format(limit='LIMIT')}",
    "a change for one tool": "#define LIMIT 4\n#ifdef __clang__\n#undef LIMIT\n#define LIMIT 8\n#endif\n" + CONTRACT.format(limit="LIMIT"),
    "another macro": f"{LIMIT_BY_COMPILER}\n#define BOUND (LIMIT - 0)\n{CONTRACT.format(limit='BOUND')}",
    "a pasted name": f"{LIMIT_BY_COMPILER}\n#define NAMED(part) LIM ## part\n{CONTRACT.format(limit='NAMED(IT)')}",
    "a comment before it": f"{LIMIT_BY_COMPILER}\n/* contracts start with //@ or */ {CONTRACT.format(limit='LIMIT')}",
    "a string before it": f'{LIMIT_BY_COMPILER}\nextern const char tag[sizeof "//@"]; {CONTRACT.format(limit="LIMIT")}',
    "a macro line in a comment": f"{LIMIT_BY_COMPILER}\n/*\n#define LIMIT 4\n*/\n{CONTRACT.format(limit='LIMIT')}",
    "a line marker in a comment": f'{LIMIT_BY_COMPILER}\n/*\n# 7 "/usr/include/none.h" 3\n*/\n{CONTRACT.format(limit="LIMIT")}',
    "a directive inside it": CONTRACT.format(limit="\n#ifdef __clang__\n8\n#else\n4\n#endif\n"),
    "a contract for one tool": f"#ifndef __clang__\n{CONTRACT.format(limit=4)}\n#endif",
}
CONTRACTS_OF_OTHER_PROTOTYPES = (
    "#ifdef __clang__\n/*@ requires a == 0; */\nint add(int a, int b);\nint sub(int a, int b);\n#else\n"
    "int add(int a, int b);\n/*@ requires a == 0; */\nint sub(int a, int b);\n#endif\n"
)
ONE_CONTRACT_IN_BOTH_BRANCHES = "#ifdef __clang__\n{annotated}#else\n{annotated}#endif\n".format(
    annotated="/*@ requires a == 0; */\nint add(int a, int b);\n"
)
ANNOTATION_STYLES_H = """\
#include <assert.h>
#include <errno.h>
#include <stdint.h>
#ifdef __GNUC__
#define PURE __attribute__((pure))
#else
#define PURE
#endif
#define LIMIT \\
  4
#define AT_MOST(x, y) ((x) <= (y))
#define JOIN(a, b) a ## b
#define valid 7
/*@{*/
/** the caller's part */
/*@ // it isn't "free"
  @ requires 0 <= a && AT_MOST(a,
  @    LIMIT) && b < UINT64_C(5) + JOIN(1, 0);
  @ requires 'a' != '\\'' && \\valid(&errno);
  @ assigns __fc_errno;
  @ ensures ∀ integer i; 0 ≤ i < 2 ⇒ i < 3;
  @*/
int add(int a, int b); // see PURE
"""
ANNOTATION_STYLES_C = """\
static const char tag[] = "//@ see PURE";

int add(int a, int b)
{
    //@ ghost int seen = a; // it's a ghost
    /*@ ghost
        seen++; */
    //@ assert (seen == a + 1);
    assert(a <= LIMIT);
    errno = 0;
    return tag[0] ? a : b;
}
"""
USUAL_HEADER = """\
#pragma once
#define _GNU_SOURCE
#include <limits.h>
#include <stddef.h>
#include <stdint.h>
#include <string.h>
#ifdef __cplusplus
extern "C" {
#endif
#ifdef _MSC_VER
#define restrict __restrict
#define NULL 0
#endif
#if CHAR_BIT != 8 || SIZE_MAX != UINT64_MAX || __BYTE_ORDER__ != __ORDER_LITTLE_ENDIAN__
#error "another machine"
#endif
#if defined(__STDC_VERSION__) && __STDC_VERSION__ >= 199901L
#define ZERO ((int)0x0u)
#endif
#ifndef MIN
#define MIN(a, b) ((a) < (b) ? (a) : (b)) /* the smaller one */
#endif
#pragma GCC diagnostic push
#pragma GCC diagnostic ignored "-Wunused-function"
static inline int zero(void) { return MIN(ZERO, INT_MAX); }
#pragma GCC diagnostic pop
int add(int a, int b);
#ifdef __cplusplus
}
#endif
"""
ANNOTATED_MACRO_CALLS_C = """\
#define MIN(a, b) ((a) < (b) ? (a) : (b))

int add(int a, int b)
{
    int s = 0;
    /*@ loop invariant 0 <= i <= 4;
        loop assigns i, s;
        loop variant 4 - i; */
    for (int i = 0; i < MIN(4,
                            5); i++) {
        s = MIN(s,
                i);
        //@ assert i < 4;
        s = MIN(
            s, 3);
    }
    return a + b + s * 0;
}
"""
VA_LIST_INDEX_C = """\
#include "add.h"
#include <stdarg.h>

int add(int a, int b)
{
    unsigned char window[4] = {0, 0, 0, 0};
    window[sizeof(va_list) / 6] = 0;
    return a + b;
}
"""
ADD_BODY = "\nint add(int a, int b)\n{{\n    return a + b + (int)({}) * 0;\n}}\n"
AGREED_CONSTANTS = {
    "file bound and enumerator": "struct s { char c; int i; };\nenum { K = sizeof(struct s) };\nstatic char t[sizeof(int) * 2];" + ADD_BODY.format("t[K - 1]"),
    "local bound": "int add(int a, int b)\n{\n    unsigned char t[sizeof(int) * 2] = {0};\n    return a + b + t[0];\n}\n",
    "operand forms": "#include <stddef.h>\nstruct s { char c; int i[3]; };\nstatic struct s v;"
    + ADD_BODY.format("sizeof v.i / sizeof *v.i + offsetof(struct s, i[1]) + _Alignof(struct s) + sizeof(char[sizeof(int)])"),
    "library spellings": "#include <limits.h>\n#include <stdint.h>\nstatic char t[sizeof(char[UCHAR_MAX + 1])];" + ADD_BODY.format("t[0] + SIZE_MAX / sizeof(int)"),
    "assert over two lines": "#include <assert.h>\n\nint add(int a, int b)\n{\n    assert(sizeof(long) >\n           sizeof(int));\n    return a + b;\n}\n",
}
VA_LIST_SIZE = "sizeof ( va_list ) = 24"
REFUSED_CONSTANTS = {
    "enumerator": ("enum { K = sizeof(va_list) };" + ADD_BODY.format("K"), VA_LIST_SIZE),
    "file bound": ("static char t[sizeof(va_list)];" + ADD_BODY.format("t[0]"), VA_LIST_SIZE),
    "header macro": (ADD_BODY.format("WIDTH"), VA_LIST_SIZE),
    "member offset": (
        "#include <stddef.h>\nstruct s { va_list ap; int x; };" + ADD_BODY.format("offsetof(struct s, x)"),
        "__builtin_offsetof ( struct s , x ) = 24",
    ),
    "unused static function": ("static int unused(void) { return sizeof(va_list); }" + ADD_BODY.format("0"), VA_LIST_SIZE),
    "library record": ("#include <stdio.h>" + ADD_BODY.format("sizeof(FILE)"), "sizeof ( FILE ) = 216"),
    "ignored mode": ("typedef int wide __attribute__((mode(DI)));" + ADD_BODY.format("sizeof(wide)"), "sizeof ( wide ) = 8"),
}
LIBRARY_MACROS_C = """\
#include "add.h"
#include <assert.h>
#include <limits.h>
#include <stdint.h>

int add(int a, int b)
{
    const uint64_t limit = SIZE_MAX - UINT64_C(5);
    assert(limit > UCHAR_MAX);
    return a + b;
}
"""


def _project_with_kept_text(
    install, proved: str, proof_goals: list[dict] = PROOF_GOALS, console_start: str = ""
) -> BackendContext:
    kept = {"unit_text": proved, "pass_text": proved.replace(DUMPED_MACRO, "")}
    cpu_limited_run = fake_run({SMOKE_GOAL: "unknown"}, **kept)
    proof = fake_run({SMOKE_GOAL: "timeout"}, proof_goals=proof_goals)
    return install(proof.goals, console_start + proof.console, cpu_limited_runs=[cpu_limited_run], clang_text=CLANG_TEXT, **kept)


def _with_a_second_source(ctx: BackendContext, text: str) -> BackendContext:
    Path(ctx.snapshot_dir, SECOND_SOURCE).write_text(text)
    ctx.spec.sources.editable.append(SECOND_SOURCE)
    return ctx


def _header_with_a_branch(test: str) -> str:
    branch = f"#include <limits.h>\n#if {test}\n#define SKEW 1\n#else\n#define SKEW 0\n#endif\n"
    return ADD_H.format(contract=GOOD_CONTRACT).replace("/*@", branch + "/*@")


def test_the_same_code_apart_from_comments_and_dumped_macros_passes(fake_framac):
    result = run_wp(_project_with_kept_text(fake_framac, PROVED_TEXT))
    assert result.outcome is Outcome.PASS, result.summary
    assert result.details["project_text"] == {"problems": []}
    (scope,) = [text for text in result.details["assumptions"] if "own C library headers" in text]
    assert "values of library macros (SOMAXCONN" in scope and "signedness of library types (clock_t" in scope


@pytest.mark.parametrize(("proved", "finding"), [(OTHER_TEXT, "Frama-C: '2 ;'"), (LATIN_1_TEXT, "not valid UTF-8")])
def test_other_project_text_is_an_error_before_the_smoke_tests_are_repeated(fake_framac, proved, finding):
    result = run_wp(_project_with_kept_text(fake_framac, proved))
    assert result.outcome is Outcome.ERROR
    assert finding in result.summary and TEXT_CONSEQUENCE in result.summary
    (diagnostic,) = result.diagnostics
    assert (diagnostic.rule_id, diagnostic.location.file, diagnostic.location.line) == (PROJECT_TEXT_RULE_ID, "src/impl.c", 1)
    assert Reason.PROJECT_TEXT_DIFFERS in [code.code for code in stage_reason_codes(result)]
    assert FIRST_PROOF_LOG in result.details["raw"] and REPEATED_SMOKE_LOG not in result.details["raw"]


def test_a_model_gap_is_reported_before_the_text_is_compared(fake_framac):
    ctx = _project_with_kept_text(fake_framac, OTHER_TEXT, console_start=UNION_WARNING)
    result = run_wp(ctx)
    assert result.outcome is Outcome.INCONCLUSIVE and "WP's model does not cover this code" in result.summary
    assert result.details["project_text"] == {"problems": []}


def test_the_syntax_tree_and_the_compared_text_come_from_one_build(tmp_path):
    ctx = make_project(tmp_path, header=PLAIN_HEADER, src=ADD_C)
    ctx.spec.compile.flags, ctx.spec.compile.defines = ["-Wall", "-funsigned-char"], ["LIMIT=4"]
    tree, text = unit_ast_argv("clang", ctx, "src/impl.c", tmp_path), preprocess_argv("clang", ctx, "src/impl.c")
    assert tree[: tree.index(AST_DUMP_FLAGS[0])] == text[: text.index("-E")] and tree[-1] == text[-1]


def test_other_project_text_does_not_hide_a_refuted_goal(fake_framac):
    refuted = [*PROOF_GOALS[1:], fake_goal("ensures", passed=False, verdict="invalid")]
    result = run_wp(_project_with_kept_text(fake_framac, OTHER_TEXT, refuted))
    assert result.outcome is Outcome.FAIL, result.summary


def test_flags_frama_c_does_not_apply_are_reported_before_the_text_they_change(fake_framac):
    ctx = _project_with_kept_text(fake_framac, OTHER_TEXT)
    ctx.spec.compile.flags = ["-DLIMIT=1"]
    result = run_wp(ctx)
    assert result.outcome is Outcome.INCONCLUSIVE and "-DLIMIT=1" in result.summary


@pytest.mark.parametrize(
    ("outcome", "expected"),
    [({"exit_code": 1}, Outcome.ERROR), ({"timed_out": True}, Outcome.TIMEOUT), ({"output_truncated": True}, Outcome.ERROR)],
)
@pytest.mark.parametrize(
    ("flag", "what"),
    [
        (NO_SYSTEM_HEADERS, "with Frama-C's headers"),
        (RESERVED_NAME_FLAGS[2], "that lists the reserved names"),
        (EXPANSION_FLAGS[1], "of the annotations"),
    ],
)
def test_a_clang_run_that_fails_is_no_agreement(fake_framac, monkeypatch, outcome, expected, flag, what):
    ctx = fake_framac(PASSING, PASS_CONSOLE)
    fake = BackendContext.run

    def run(self, argv, **kwargs):
        if flag not in argv:
            return fake(self, argv, **kwargs)
        finished = {"exit_code": 0, "timed_out": False, "output_truncated": False, **outcome}
        cut_short = "" if outcome.get("exit_code") else HARMLESS_RESERVED_NAME
        return ProcResult(argv=argv, cwd="", signal=None, duration_s=0.1, stdout="", stderr=cut_short, **finished)

    monkeypatch.setattr(BackendContext, "run", run)
    result = run_wp(ctx)
    assert result.outcome is expected, result.summary
    assert what in result.summary


def test_a_run_without_a_kept_machine_model_is_an_error(fake_framac, monkeypatch):
    ctx = fake_framac(PASSING, PASS_CONSOLE)
    monkeypatch.setattr(clang_agreement, "kept_machdep_directory", lambda directory: None)
    result = run_wp(ctx)
    assert result.outcome is Outcome.ERROR and "kept no machine model" in result.summary


@pytest.mark.usefixtures("needs_framac", "needs_clang")
@pytest.mark.parametrize("test", SKEW_TESTS)
def test_a_header_branch_only_one_tool_takes_is_an_error(tmp_path, test):
    result = run_wp(make_project(tmp_path, header=_header_with_a_branch(test), src=SKEWED_C))
    assert result.outcome is Outcome.ERROR, result.summary
    assert "at src/impl.c:5" in result.summary and "(clang: '1 ; }'; Frama-C: '0 ; }')" in result.summary


@pytest.mark.usefixtures("needs_framac", "needs_clang")
def test_a_time_stamp_the_build_does_not_have_is_an_error(tmp_path):
    header = ADD_H.format(contract=GOOD_CONTRACT).replace("/*@", "#define SKEW (__TIME__[0] * 0)\n/*@")
    ctx = make_project(tmp_path, header=header, src=SKEWED_C)
    ctx.build_epoch_s = 0
    result = run_wp(ctx)
    assert result.outcome is Outcome.ERROR and '"00:00:00"' in result.summary, result.summary


@pytest.mark.usefixtures("needs_framac", "needs_clang")
@pytest.mark.parametrize("test", LIBRARY_TESTS)
def test_a_header_branch_on_the_c_library_is_an_error(tmp_path, test):
    result = run_wp(make_project(tmp_path, header=_header_with_a_branch(test), src=SKEWED_C))
    assert result.outcome is Outcome.ERROR, result.summary
    assert LIBRARY_BRANCH in result.summary and result.diagnostics[0].location.file == "include/add.h"


@pytest.mark.usefixtures("needs_framac", "needs_clang")
def test_every_editable_source_is_compared(tmp_path):
    ctx = make_project(tmp_path, header=_header_with_a_branch(SKEW_TESTS[0]), src=ADD_C)
    result = run_wp(_with_a_second_source(ctx, SKEWED_SECOND_C))
    assert result.outcome is Outcome.ERROR and "for src/second.c at src/second.c:5" in result.summary


@pytest.mark.usefixtures("needs_framac", "needs_clang")
def test_library_macros_the_two_c_libraries_spell_differently_are_proved(tmp_path):
    ctx = make_project(tmp_path, header=ADD_H.format(contract=GOOD_CONTRACT), src=LIBRARY_MACROS_C)
    result = run_wp(_with_a_second_source(ctx, LIBRARY_MACROS_C.replace("int add(", "static int unused(")))
    assert result.outcome is Outcome.PASS, result.summary


@pytest.mark.usefixtures("needs_framac", "needs_clang")
@pytest.mark.parametrize(("macro", "lines"), MACROS_THE_LIBRARY_READS.values(), ids=MACROS_THE_LIBRARY_READS)
def test_a_project_macro_the_library_reads_is_an_error(tmp_path, macro, lines):
    summary = _comparison(tmp_path, ADD_BODY.format("0"), header=PLAIN_HEADER.replace("int add(", f"{lines}\nint add("))
    assert f"changes the macro {macro}, which " in summary and MACRO_CONSEQUENCE in summary


@pytest.mark.usefixtures("needs_framac", "needs_clang")
@pytest.mark.parametrize(("header", "define"), READS_ONLY_ONE_LIBRARY_HAS.values(), ids=READS_ONLY_ONE_LIBRARY_HAS)
def test_a_define_of_the_spec_a_library_header_reads_is_an_error(tmp_path, header, define):
    lines = PLAIN_HEADER.replace("int add(", f"{header}\nint add(")
    summary = _comparison(tmp_path, ADD_BODY.format("0"), header=lines, defines=[define])
    assert f"at compile.defines changes the macro {define.partition('=')[0]}, which /" in summary and MACRO_CONSEQUENCE in summary


@pytest.mark.usefixtures("needs_framac", "needs_clang")
def test_usual_defines_of_the_spec_read_alike(tmp_path):
    header = PLAIN_HEADER.replace("int add(", "#include <stdlib.h>\n#include <string.h>\n/*@ requires a <= CAPACITY; */\nint add(")
    defines = ["CAPACITY=WIDTH", "WIDTH=8", "DEBUG", "NDEBUG", "_GNU_SOURCE"]
    assert _comparison(tmp_path, ADD_BODY.format("CAPACITY"), header=header, defines=defines) is None


@pytest.mark.usefixtures("needs_framac", "needs_clang")
def test_a_macro_changed_without_a_trace_is_an_error(tmp_path):
    lines = '#pragma push_macro("SCHAR_MAX")\n#include <limits.h>\n#pragma pop_macro("SCHAR_MAX")\nenum { SCHAR_MAX = 3 };\nint add('
    summary = _comparison(tmp_path, ADD_BODY.format("CHAR_MAX"), header=PLAIN_HEADER.replace("int add(", lines))
    assert f"at include/add.h:6 {HIDDEN_CHANGE}" in summary


@pytest.mark.usefixtures("needs_framac", "needs_clang")
@pytest.mark.parametrize("flags", [[], ["-w"]])
@pytest.mark.parametrize(("name", "declaration"), CAPTURED_LIBRARY_NAMES.values(), ids=CAPTURED_LIBRARY_NAMES)
def test_a_declaration_that_takes_a_name_of_a_library_macro_is_an_error(tmp_path, name, declaration, flags):
    src = f"#include <errno.h>\n#define JOIN(a, b) a ## b\nint add(int a, int b)\n{{\n    {declaration}\n    return a + b + errno * 0;\n}}\n"
    summary = _comparison(tmp_path, src, flags=flags)
    assert f"at src/impl.c:6 declares {name}, which a macro of the C library reads" in summary


@pytest.mark.usefixtures("needs_framac", "needs_clang")
def test_the_standard_of_the_build_decides_which_names_are_declared(tmp_path):
    declaration = "#if __STDC_VERSION__ >= 201112L\nenum { __fc_errno = 0 };\n#endif"
    src = f"#include <errno.h>\nint add(int a, int b)\n{{\n{declaration}\n    return a + b + errno * 0;\n}}\n"
    summary = _comparison(tmp_path, src, standard="c99", flags=["-std=c17"])
    assert "declares __fc_errno, which a macro of the C library reads" in summary


@pytest.mark.usefixtures("needs_framac", "needs_clang")
def test_a_reserved_name_no_library_macro_reads_does_not_matter(tmp_path):
    assert _comparison(tmp_path, "#include <errno.h>\nenum { __own = 1 };" + ADD_BODY.format("__own")) is None


@pytest.mark.usefixtures("needs_framac", "needs_clang")
def test_a_constant_that_is_an_enum_constant_only_for_frama_c_is_an_error(tmp_path):
    header = PLAIN_HEADER.replace("int add(", "#include <fenv.h>\n#include <unistd.h>\nint add(")
    summary = _comparison(tmp_path, ADD_BODY.format("(a < FE_DIVBYZERO)"), header=header)
    assert f"names FE_DIVBYZERO, {NUMBER_IN_THE_BUILD}" in summary
    of_a_member = "struct own { int FE_DIVBYZERO; };\n" + header
    summary = _comparison(tmp_path / "member", ADD_BODY.format("(a < FE_DIVBYZERO)"), header=of_a_member)
    assert f" at src/impl.c:5 names FE_DIVBYZERO, {NUMBER_IN_THE_BUILD}" in summary
    for name, alike in (("both", "(a == _SC_PAGESIZE)"), ("cast", "(a < (int)FE_DIVBYZERO)")):
        assert _comparison(tmp_path / name, ADD_BODY.format(alike), header=header) is None


@pytest.mark.usefixtures("needs_framac", "needs_clang")
def test_a_project_macro_below_the_header_that_names_it_reads_alike(tmp_path):
    lines = "#include <stdint.h>\n#include <string.h>\n#define L 5\n#define TOTAL 6\n#define min(a, b) ((a) < (b) ? (a) : (b))\nint add("
    src = ADD_BODY.format("min(0, UINT64_C(1)) + L + TOTAL")
    assert _comparison(tmp_path, src, header=PLAIN_HEADER.replace("int add(", lines)) is None


@pytest.mark.usefixtures("needs_framac", "needs_clang")
def test_a_project_macro_above_a_header_that_only_holds_its_name_with_a_backslash_reads_alike(tmp_path):
    lines = "#define min(a, b) ((a) < (b) ? (a) : (b))\n#define result 3\n#define old(x) x\n#include <string.h>\nint add("
    assert _comparison(tmp_path, ADD_BODY.format("min(a, result)"), header=PLAIN_HEADER.replace("int add(", lines)) is None


@pytest.mark.usefixtures("needs_framac", "needs_clang")
@pytest.mark.parametrize("annotated", CONTRACTS_BY_COMPILER.values(), ids=CONTRACTS_BY_COMPILER)
def test_a_contract_that_depends_on_the_compiler_is_an_error(tmp_path, annotated):
    summary = _comparison(tmp_path, ADD_BODY.format("0"), header=PLAIN_HEADER.replace("int add(", f"{annotated}\nint add("))
    assert "is not annotated as Frama-C reads it (clang: " in summary and CONTRACT_CONSEQUENCE in summary


@pytest.mark.usefixtures("needs_framac", "needs_clang")
def test_a_contract_limit_from_the_spec_that_depends_on_the_compiler_is_an_error(tmp_path):
    header = PLAIN_HEADER.replace("int add(", f"{LIMIT_BY_COMPILER}\n{CONTRACT.format(limit='BOUND')}\nint add(")
    summary = _comparison(tmp_path, ADD_BODY.format("0"), header=header, defines=["BOUND=LIMIT"])
    assert "at include/add.h:9 is not annotated as Frama-C reads it (clang: '8 && 0 <=" in summary


@pytest.mark.usefixtures("needs_framac", "needs_clang")
def test_a_contract_of_another_prototype_is_an_error(tmp_path):
    summary = _comparison(tmp_path, ADD_BODY.format("0"), header=CONTRACTS_OF_OTHER_PROTOTYPES)
    assert "clang: '<annotation after token 0> requires" in summary and "Frama-C: '<annotation after token 10> requires" in summary


@pytest.mark.usefixtures("needs_framac", "needs_clang")
def test_one_contract_in_both_branches_reads_alike(tmp_path):
    assert _comparison(tmp_path, ADD_BODY.format("0"), header=ONE_CONTRACT_IN_BOTH_BRANCHES) is None


@pytest.mark.usefixtures("needs_framac", "needs_clang")
def test_annotated_statements_with_macro_calls_over_several_lines_read_alike(tmp_path):
    assert _comparison(tmp_path, ANNOTATED_MACRO_CALLS_C, header=PLAIN_HEADER) is None


@pytest.mark.usefixtures("needs_framac", "needs_clang")
@pytest.mark.parametrize("line_end", ["\n", "\r\n"])
def test_annotations_of_every_style_read_alike(tmp_path, line_end):
    header, src = (text.replace("\n", line_end) for text in (ANNOTATION_STYLES_H, ANNOTATION_STYLES_C))
    assert _comparison(tmp_path, src, header=header) is None


def _comparison(
    tmp_path: Path, src: str, *, header: str = PLAIN_HEADER, standard: str = "c17", defines: Sequence[str] = (), flags: Sequence[str] = ()
) -> str | None:
    ctx = make_project(tmp_path, header=header, src='#include "add.h"\n' + src)
    ctx.spec.language.standard = standard
    ctx.spec.compile.defines, ctx.spec.compile.flags = list(defines), list(flags)
    verdict = compare_without_proving(ctx)
    assert verdict is None or verdict.outcome is Outcome.ERROR, verdict
    return verdict and verdict.summary


@pytest.mark.usefixtures("needs_framac", "needs_clang")
@pytest.mark.parametrize("standard", ["c99", "c17", "gnu17"])
def test_the_usual_header_idioms_read_alike(tmp_path, standard):
    src = "#include <stdlib.h>\n#include <assert.h>\n" + ADD_BODY.format("zero()")
    assert _comparison(tmp_path, src, header=USUAL_HEADER, standard=standard) is None


@pytest.mark.usefixtures("needs_framac", "needs_clang")
@pytest.mark.parametrize("standard", ["c17", "gnu17"])
@pytest.mark.parametrize("src", AGREED_CONSTANTS.values(), ids=AGREED_CONSTANTS)
def test_constants_both_tools_compute_alike_are_accepted(tmp_path, src, standard):
    assert _comparison(tmp_path, src, standard=standard) is None


@pytest.mark.usefixtures("needs_framac", "needs_clang")
@pytest.mark.parametrize(("src", "shown"), REFUSED_CONSTANTS.values(), ids=REFUSED_CONSTANTS)
def test_a_constant_frama_c_computes_otherwise_is_an_error(tmp_path, src, shown):
    summary = _comparison(tmp_path, src, header=VA_LIST_HEADER)
    assert shown in summary and CONSTANT_CONSEQUENCE in summary


@pytest.mark.usefixtures("needs_framac", "needs_clang")
def test_a_size_only_one_c_library_spells_cannot_be_paired(tmp_path):
    src = "#include <stdatomic.h>\nint add(int a, int b)\n{\n    atomic_int n = b;\n    return a + atomic_load(&n);\n}\n"
    assert "cannot be paired" in _comparison(tmp_path, src)


@pytest.mark.usefixtures("needs_framac", "needs_clang")
def test_the_line_of_an_assert_is_the_only_line_number_that_may_differ(tmp_path):
    header = PLAIN_HEADER.replace("int add(", "#define AT(x) ((x) * 0 + __LINE__)\nint add(")
    src = "int add(int a, int b)\n{\n    return AT(a +\n              b);\n}\n"
    assert "(clang: '5 ) ; }'; Frama-C: '4 ) ; }')" in _comparison(tmp_path, src, header=header)


@pytest.mark.usefixtures("needs_framac", "needs_clang")
def test_an_out_of_bounds_write_behind_a_va_list_size_is_not_proved(tmp_path):
    ctx = make_project(tmp_path, header=ADD_H.format(contract=GOOD_CONTRACT), src=VA_LIST_INDEX_C)
    result = run_wp(ctx)
    assert result.outcome is Outcome.ERROR, result.summary
    (diagnostic,) = result.diagnostics
    assert (diagnostic.rule_id, diagnostic.location.file, diagnostic.location.line) == (CONSTANT_RULE_ID, "src/impl.c", 7)


def _limits_of_the_frama_c_runs(monkeypatch) -> list[float]:
    limits: list[float] = []
    answer = BackendContext.run

    def run(self, argv, **kwargs):
        if Path(argv[0]).name == "frama-c":
            limits.append(kwargs["limits"].timeout_s)
        return answer(self, argv, **kwargs)

    monkeypatch.setattr(BackendContext, "run", run)
    return limits


@pytest.mark.usefixtures("needs_framac", "needs_clang")
def test_the_sizes_cost_one_more_frama_c_run_before_the_smoke_tests_are_repeated(tmp_path, monkeypatch):
    src = '#include "add.h"\n' + AGREED_CONSTANTS["local bound"]
    ctx = make_project(tmp_path, header=ADD_H.format(contract=GOOD_CONTRACT), src=src, wp={"provers": ["alt-ergo", "z3"]})
    limits = _limits_of_the_frama_c_runs(monkeypatch)
    result = run_wp(ctx)
    assert result.outcome is Outcome.PASS, result.summary
    runs = [name for name, argv in result.details["argv"].items() if Path(argv[0]).name == "frama-c"]
    assert runs == ["wp", "frama-c-check-0", "wp-smoke-0", "wp-smoke-1", "wp-assumed-properties"]
    assert limits == [ctx.spec.wp.timeout_s] * len(runs)
