from __future__ import annotations

import subprocess
import time
from dataclasses import replace

import pytest
from enum_operand_support import (
    ENUM_DECLARATIONS,
    INTEGER_DECLARATIONS,
    SOURCE,
    TOOL_TIMEOUT_S,
    Form,
    checked_program,
    converted,
    enum_context,
    failed_optional_checks,
    refuted_forms,
    same_value_program,
)

from leanc.backends.cbmc import operand_conversions as conversions_module
from leanc.backends.cbmc.operand_conversions import (
    OPERAND_RULE_ID,
    MAX_DUMP_BYTES,
    MEANING_CHANGED,
    NOT_CONVERTIBLE_IN_PLACE,
    SHORT_ENUMS_PROBLEM,
    SIGN_STILL_READ,
    operands_converted,
)
from leanc.backends.cbmc.execution import ToolProblem, cbmc_limits
from leanc.foundation.runner import Limits, ProcResult
from leanc.foundation.status import Outcome
from leanc.rules.clang_tree import RefusedCode, constant_of
from leanc.rules.enum_operands import (
    DEFINED_IN_AN_EXPRESSION, FILE_SCOPE, EnumRewrite, differing_function, may_read_enums_differently,
)

pytestmark = pytest.mark.usefixtures("needs_cbmc")

FORMS = [
    Form("a - 1 < 0"), Form("a > 1"), Form("a <= b"), Form("i < a"), Form("a >> 1"), Form("a / 2"), Form("a % 3"), Form("(long)a"),
    Form("a + 0L"), Form("(a - 1) + 1L"), Form("({ long l = a; l; })"), Form("a == 0xffffffffL"), Form("-a < 0"), Form("~a > 0"),
    Form("(a & b) > 3"), Form("(a | 1) > 3"), Form("(i ? a : b) > 5"), Form("(i, a) > 5"), Form("(a = b) > 5"), Form("a-- > 5", False),
    Form("(a -= 1, a < 0)"), Form("(a /= 2, a)"), Form("(a >>= 1, a)"), Form("(a %= 3, a)"), Form("(a <<= 1, a > 5)"),
    Form("(a += 1L, a > 5)"), Form("h > 5"), Form("(long)h"), Form("t - 1 < 0"), Form("p > 100"), Form("p == 200"), Form("(int)p"),
    Form("(p += 3, p + 0)"), Form("(p /= 3, p + 0)"), Form("q == 60000"), Form("q + 1L"), Form("v > 5"), Form("r.w > 5", False),
    Form("r.c - 1 < 0"), Form("r.m[1] > 5"), Form("*z - 1 < 0"), Form("(double)a > 0"), Form("a * 1.0 > 0"), Form("(double)s < 0"),
    Form("({ __auto_type l = a; l > 5; })"), Form("({ __typeof__(a) l = b; l > 5; })"), Form("({ int l = i; l /= a | 1; l; }) > 0"),
    Form("(a & 3) == 3 ? table[(a & 3) + 1] : *(table + (a & 3))", False), Form("(table + 4)[a - x]", False),
    Form("(a & ~1) == 4", False), Form("a == b", False), Form("a != -1", False), Form("(int)a", False), Form("(short)(a - 1)", False),
    Form("!a + (a && b)", False), Form("({ int n = a - 1; n < 0; })", False), Form("({ int n = a - b; n; })", False),
    Form("({ int n = 0; switch (a) { case A1: n = 1; break; default: n = 2; } n; })", False),
    Form("({ int n = 0; switch (a) { case 5 ... 7: n = 1; break; default: n = 2; } n; })", False),
    Form("r.k - 1 < 0", False), Form("(long)r.k", False), Form("(r.k += 3, r.k + 0L)", False), Form("((r.k) &= 2L, r.k)", False),
    Form("(r.k /= 2L, r.k + 0L)", False), Form("(r.k %= 3u, r.k)", False), Form("(r.k >>= 1, r.k)", False),
    Form("(r.w /= 2, r.w + 0L)"), Form("(r.w %= 3u, r.w + 0L)", False), Form("(r.w += b, r.w + 0L)", False), Form("(r.w += p, r.w + 0L)"),
    Form("(v >>= 1, v)"), Form("(v %= 3, v)"), Form("(r.c >>= 1, r.c)"),
    Form("({ __typeof__(a) k = a & 3; const int *c = table + 4; c -= k; c += k; *(c - k); })", False),
    Form("({ __typeof__(a) k = a & 1; const int (*c)[2] = pairs; c += k; (*c)[1] + (*(pairs + k))[0]; })", False),
    Form("({ const int *c = table; c += (a & 1) + 1; *c; })", False), Form("(a |= 4, a == 4)", False),
    Form("({ long l[3] = {a}; l[0]; })"), Form("({ struct { long l[2]; } l = {{[1] = a}}; l.l[1]; })"),
    Form("s < 0", False), Form("s - 1L", False), Form("s / 2", False), Form("(s >>= 1, s)", False), Form("H0 - 1 < 0", False),
]
RESIDUAL_SIGN_READS = {
    "typeof an operand": "int f(enum u a) { __typeof__(a - 1) d = a - 1; return d < 0; }",
    "size of a variable-length array": "int f(enum u a) { int v[a + 1L]; return sizeof v > 8; }",
    "type selection": "int f(enum u a) { return _Generic(a, unsigned: 1, int: 2); }",
    "function no other code calls": "static int f(enum u a) { __typeof__(a - 1) d = a - 1; return d < 0; }",
    "C99 inline function": "inline int f(enum u a) { __typeof__(a - 1) d = a - 1; return d < 0; } int g(enum u a) { return f(a); }",
}
NO_ENUM_TYPE = {
    "no enumeration": 'const char *enumerate(void) { return "an enumeration"; }',
    "constants only": "enum { SIZE = 4, NEXT = SIZE + 1, LAST, };\nint f(int a) { return a - SIZE; }",
    "int expressions": "enum { A = 1 << 4, B = (3 | 1) * 2, C = -(5), D = 0x7fffffff, E = 7, F };\nint f(int a) { return a - B; }",
    "tag nobody uses": '# 3 "/usr/include/x.h" 3 4\nenum tag\n  {\n    X =\n# 4 "/usr/include/x.h" 3 4\n        1,\n    Y\n  };\nint f(int a) { return a - X; }',
}
READ_DIFFERENTLY = {
    "object of the definition": "enum { A, B } x;",
    "later use of the tag": "enum u { A, B };\nint f(enum u x) { return x; }",
    "typedef": "typedef enum { A, B } u;",
    "operand of sizeof": "int f(void) { return sizeof(enum { A }); }",
    "operand of an enumerator": "enum u { A, B };\nenum { LAST = ((enum u)0 - 1 > 0) ? 9 : 2 };",
    "enumerator after one that does not fit int": "enum { ALL = 0xffffffff, FIRST = 1 };",
    "decimal number that does not fit int": "enum { ALL = 2147483648, FIRST = 1 };",
    "number counted past the largest int": "enum { TOP = 0x7fffffff, NEXT, FIRST = 1 };",
    "expression counted past the largest int": "enum { TOP = (1 << 30) - 1 + (1 << 30), NEXT, FIRST = 1 };",
    "enumerator of another enumeration": "enum { NEXT = OTHER, FIRST = 1 };",
    "unsigned number": "enum { TOP = 3u - 4, FIRST = 1 };",
    "size": "enum { TOP = sizeof(int) - 5, FIRST = 1 };",
    "definition opened in a string": 'const char *s = "enum {"; int f(enum u x) { return x; }; const char *t = "};";',
}
DEFINED_IN_AN_EXPRESSION_OR_A_PARAMETER = {
    "enum { A, B }": "int f(int x) { return (enum { A, B })x - 1 > 0; }",
    "enum u { A, B }": "int f(int x) { return sizeof(enum u { A, B }) + ((enum u)x - 1 > 0); }",
    "enum __attribute__((packed)) { A, B }": "int f(int x) { return (enum __attribute__((packed)) { A, B })x; }",
    "enum u : short { A }": "int f(int x) { return (enum u : short { A })x; }",
    "enum <% A, B %>": "int f(int x) { return (enum <% A, B %>){x} - 1 > 0; }",
    "enum { ALL = 0xffffffff, ONE = 1 }": "int f(void) { return sizeof(enum { ALL = 0xffffffff, ONE = 1 }) + (0 - ONE < 0); }",
    "enum v { A }": "int f(int x) { return ((struct { enum v { A } k; } *)&x)->k - 1 > 0; }",
    "enum w { A }": "int f(int x) { int m[2] = {(enum w { A })x - 1 > 0}; return m[0]; }",
    "enum p { A }": "int f(enum p { A } x) { return x - 1 > 0; }",
    "enum { A, C }": "int f(int x) { return (enum\n#pragma GCC diagnostic push\n{ A, C })x - 1 > 0; }",
}
DEFINED_WHERE_THE_TREE_SHOWS_IT = [
    "int f(int x) { for (enum u { A, B } a = x;;) return a - 1 > 0; }",
    "struct s { enum { A, B } k; enum u { C } m : 2; } r;\nint f(int x) { return (r.k = x) - 1 > 0; }",
    "typedef enum u { A, B } u;\nenum u g(void) { return A; }\nint f(int x) { return x ? (enum u)x : (enum u){1}; }",
    'const char *s = "(enum {"; enum u { A };\nint f(enum u a) { return ({ enum { C } c = a; c - 1 > 0; }); }',
]


MODULE = (
    "define internal i32 @f(i32 %0) #0 {\n  %2 = add nsw i32 %0, 1\n  ret i32 %2\n}\n"
    'define i32 @"g"() {\n  ret i32 0\n}\ndeclare i32 @k()'
)
ASSEMBLY = (
    "define void @f(ptr align 8 %0) {\n  call void asm sideeffect \"pause\", \"~{memory}\"() #2, !srcloc !5\n  %2 = load ptr, ptr %0, align 8, !align !6\n"
    '  ret void\n}\n@s = constant [13 x i8] c", !srcloc !7\\00", align 1\n!5 = !{i64 189, i64 200}\n!6 = !{i64 4}\n!7 = !{i64 9}'
)
NUMBERS_IN_ONE_ENUMERATOR = 26
SECONDS_FOR_ONE_ENUMERATOR = 5.0
ENUMERATORS_AFTER_A_LARGE_ONE = 10_000
SECONDS_FOR_MANY_ENUMERATORS = 10.0
ENUMERATORS = "enum { LOW = 1, WIDE = 0xffffffffu, WIDER = 0x100000000, NEXT_LOW = 2, BELOW = -1 };\n"
TRUE_OF_THE_ENUMERATORS = ["0 - NEXT_LOW < 0", "0 - WIDE < 0", "BELOW / 2 == 0 && sizeof(BELOW - 1) == 4", "0 - (LOW ? NEXT_LOW : BELOW) < 0L"]


def _problem(tmp_path, text: str, flags: tuple[str, ...] = ()) -> str:
    problem, _ = converted(enum_context(tmp_path, flags), text)
    assert isinstance(problem, ToolProblem), problem
    assert problem.outcome is Outcome.ERROR and [item.rule_id for item in problem.diagnostics] == [OPERAND_RULE_ID]
    return problem.summary


def test_cbmc_computes_with_converted_enum_operands_as_with_their_integer_types(tmp_path):
    text = same_value_program(FORMS)
    result, runs = converted(enum_context(tmp_path), text)
    assert isinstance(result, str), result.summary
    assert len(runs) == 4
    assert {FORMS[index].expression for index in refuted_forms(tmp_path, result)} == set()
    wrong = {FORMS[index].expression for index in refuted_forms(tmp_path, text)}
    assert wrong == {form.expression for form in FORMS if form.wrong_as_written}


def test_the_optional_checks_fail_for_an_enum_operand_as_for_its_integer_type(tmp_path):
    text = checked_program(FORMS, ENUM_DECLARATIONS)
    result, _ = converted(enum_context(tmp_path), text)
    assert isinstance(result, str), result.summary
    expected = failed_optional_checks(tmp_path, checked_program(FORMS, INTEGER_DECLARATIONS))
    assert failed_optional_checks(tmp_path, result) == expected
    assert len(expected - failed_optional_checks(tmp_path, text)) > len(expected) / 2


@pytest.mark.parametrize(
    "other, place",
    [
        (MODULE, None),
        (MODULE.replace("add nsw", "add"), "f"),
        (MODULE.replace("i32 0", "i32 1"), "g"),
        (MODULE.replace("@k", "@l"), FILE_SCOPE),
        (MODULE + "\ndeclare void @m()", FILE_SCOPE),
    ],
)
def test_the_function_whose_code_differs_is_found(other, place):
    assert differing_function(MODULE, other) == place
    assert differing_function(other, MODULE) == place
    assert differing_function(MODULE, MODULE.replace("add nsw", "add"), whatever_the_sign=True) is None


def test_the_places_of_assembly_statements_are_no_code():
    assert differing_function(ASSEMBLY, ASSEMBLY.replace("i64 189, i64 200", "i64 247, i64 258")) is None
    for code, other in (('"pause"', '"nop"'), ("!{i64 4}", "!{i64 8}"), ("!{i64 9}", "!{i64 8}"), ("!srcloc !7", "!srcloc !8")):
        assert differing_function(ASSEMBLY, ASSEMBLY.replace(code, other)) is not None


def test_a_conversion_above_an_assembly_statement_changes_no_code(tmp_path):
    text = "enum u { A, B };\nint f(enum u a) { return a - 1 < 0; }\nstatic inline void relax(void) { __asm__ volatile(\"nop\\n\\t\" \"pause\" ::: \"memory\"); }\n"
    result, runs = converted(enum_context(tmp_path), text)
    assert result == text.replace("a - 1 < 0", "((unsigned int)(a)) - 1 < 0"), result
    assert len(runs) == 4


@pytest.mark.parametrize("text", NO_ENUM_TYPE.values(), ids=NO_ENUM_TYPE.keys())
def test_a_text_whose_enums_both_tools_read_alike_is_recognised(text):
    assert not may_read_enums_differently(text)


@pytest.mark.parametrize("text", READ_DIFFERENTLY.values(), ids=READ_DIFFERENTLY.keys())
def test_a_text_cbmc_may_read_differently_is_recognised(text):
    assert may_read_enums_differently(text)


def test_an_enumerator_of_many_numbers_is_read_in_bounded_time():
    numbers = " | ".join(["0x0000001"] * NUMBERS_IN_ONE_ENUMERATOR)
    started = time.process_time()
    assert may_read_enums_differently(f"enum {{ BASE = 1, ALL = {numbers} | BASE }};")
    assert not may_read_enums_differently(f"enum {{ BASE = 1, ALL = {numbers} }};")
    assert time.process_time() - started < SECONDS_FOR_ONE_ENUMERATOR


def test_an_enumerator_after_one_that_does_not_fit_int_keeps_the_type_clang_gives_it(tmp_path):
    asserts = "".join(f'_Static_assert({truth}, "");\n' for truth in TRUE_OF_THE_ENUMERATORS)
    in_the_build, _ = converted(enum_context(tmp_path / "build"), ENUMERATORS + asserts)
    assert isinstance(in_the_build, str), in_the_build.summary
    claims = " ".join(f'__CPROVER_assert({truth}, "form {index}");' for index, truth in enumerate(TRUE_OF_THE_ENUMERATORS))
    text = f'{ENUMERATORS}const char *names = "LOW WIDE";\nint main(void) {{ {claims} return 0; }}\n'
    result, runs = converted(enum_context(tmp_path / "cbmc"), text)
    assert isinstance(result, str), result.summary
    assert len(runs) == 3
    assert refuted_forms(tmp_path, text) == set(range(len(TRUE_OF_THE_ENUMERATORS)))
    assert refuted_forms(tmp_path, result) == set()


def test_many_enumerators_after_one_that_does_not_fit_int_are_read_in_bounded_time(tmp_path):
    names = [f"K{index}" for index in range(ENUMERATORS_AFTER_A_LARGE_ONE)]
    text = f"enum {{ TOP = 0x80000000u, {', '.join(f'{name} = 1' for name in names)} }};\nlong v[] = {{{', '.join(names)}}};\n"
    started = time.process_time()
    result, _ = converted(enum_context(tmp_path), text)
    assert isinstance(result, str) and "((int)(K1))" in result
    assert time.process_time() - started < SECONDS_FOR_MANY_ENUMERATORS


@pytest.mark.parametrize(
    "name, why", [("LOW", "does not show every use of that name"), ("LOW$", "does not show every use of that name"), ("Lé", "is not ASCII")]
)
def test_an_enumerator_cbmc_retypes_where_the_syntax_tree_is_silent_is_an_error(tmp_path, name, why):
    text = f"enum {{ TOP = 0x80000000, {name} = 1 }};\nchar buffer[(0 - {name} < 0) + 1];\nint f(void) {{ return buffer[0]; }}\n"
    assert why in _problem(tmp_path, text)


def test_constants_without_an_enum_operand_need_one_clang_run(tmp_path):
    text = "enum { SIZE = sizeof(int), NEXT };\nint f(int a) { return a - NEXT; }\n"
    result, runs = converted(enum_context(tmp_path), text)
    assert result == text and len(runs) == 1


def test_an_enumerator_and_a_width_of_type_bool_are_read(tmp_path):
    text = "enum u { NO = (_Bool)0, YES = (_Bool)5 };\nstruct s { unsigned k : (_Bool)7; };\nint f(enum u a) { return a - YES < 0; }\n"
    result, _ = converted(enum_context(tmp_path), text)
    assert result == text.replace("a - YES", "((unsigned int)(a)) - YES")


@pytest.mark.parametrize("flag", ["-funsigned-char", "--unsigned-char", "-fno-signed-char"])
def test_every_spelling_of_an_unsigned_char_reaches_the_enumerators(tmp_path, flag):
    text = "enum u { A = (char)200 };\nint f(enum u a) { return a - 201 > 0; }\n"
    result, _ = converted(enum_context(tmp_path, (flag,)), text)
    assert result == text.replace("return a", "return ((unsigned int)(a))")


def test_a_number_in_an_attribute_is_not_the_value_of_the_enumerator(tmp_path):
    text = 'enum u { A __attribute__((annotate("level", -5))), B };\nint f(enum u a) { return a - 1 > 0; }\n'
    result, _ = converted(enum_context(tmp_path), text)
    assert result == text.replace("return a", "return ((unsigned int)(a))")


def test_a_constant_that_is_a_truth_value_is_read_as_a_number(tmp_path):
    text = "enum u { OFF = 4, ON = (_Bool)OFF - 5, NO = (_Bool)0 };\nstruct s { enum u k : (_Bool)1; };\nint f(enum u a, enum u b) { return a - b > ON; }\n"
    result, _ = converted(enum_context(tmp_path), text)
    assert result == text.replace("a - b", "((int)(a)) - ((int)(b))")


@pytest.mark.parametrize("value", ["", "4.5", "(void *)4", "0x4"])
def test_a_constant_without_a_number_is_refused(value):
    with pytest.raises(RefusedCode):
        constant_of({"kind": "EnumConstantDecl", "name": "ON", "inner": [{"kind": "ConstantExpr", "value": value}]})


@pytest.mark.parametrize("declared", ["enum u : unsigned;", "enum u : unsigned char { A };", "enum u : unsigned long { A };"])
def test_an_enum_type_that_names_its_underlying_type_is_an_error(tmp_path, declared):
    assert "names its underlying type" in _problem(tmp_path, f"{declared}\nint f(enum u a) {{ return a - 1 > 0; }}\n")


def test_the_type_flags_and_the_preprocessing_standard_reach_clang(tmp_path):
    ctx = enum_context(tmp_path, ("-Wall", "-funsigned-char", "-fno-common", "-ftrapv"))
    result, runs = converted(ctx, "enum u { A, B };\nint f(enum u a) { return a + 1 > 1; }\n")
    assert isinstance(result, str) and len(runs) == 4
    for argv in runs:
        assert {"-std=gnu11", "-funsigned-char", "-fno-common"} <= set(argv) and not {"-Wall", "-ftrapv"} & set(argv)


@pytest.mark.parametrize("flag", ["-fstack-usage", "-fembed-bitcode", "-fembed-bitcode=marker"])
def test_an_option_that_only_adds_output_does_not_change_the_compared_code(tmp_path, flag):
    result, _ = converted(enum_context(tmp_path, (flag,)), "enum u { A, B };\nint f(enum u a) { return a - 1 > 0; }\n")
    assert isinstance(result, str), result.summary


@pytest.mark.parametrize("failing_run", range(4), ids=["tree", "as written", "converted", "with signed enums"])
@pytest.mark.parametrize(
    "change, outcome, shown",
    [
        ({"timed_out": True, "exit_code": None}, Outcome.TIMEOUT, "timed out after"),
        ({"output_truncated": True}, Outcome.ERROR, "was truncated"),
        ({"exit_code": 1}, Outcome.ERROR, "failed with exit code 1"),
    ],
)
def test_a_clang_run_without_a_result_is_named_with_its_outcome(tmp_path, failing_run, change, outcome, shown):
    ctx, limits = enum_context(tmp_path), []

    def run(what: str, argv: list[str], given: Limits) -> ProcResult:
        limits.append(given)
        proc = ctx.run(argv, limits=given)
        return replace(proc, **change) if len(limits) == failing_run + 1 else proc

    text = "enum u { A, B };\nint f(enum u a) { return a - 1 > 0; }\n"
    problem = operands_converted(ctx, cbmc_limits(ctx), SOURCE, text, ctx.build_dir / "enum", run, ()).text
    assert isinstance(problem, ToolProblem) and problem.outcome is outcome and shown in problem.summary, problem
    assert {given.max_output_bytes for given in limits} == {MAX_DUMP_BYTES}


def test_the_system_headers_gcc_preprocessed_are_read(tmp_path):
    source = "#define _GNU_SOURCE\n#include <math.h>\n#include <stdlib.h>\n#include <wchar.h>\nenum u { A, B };\nint f(enum u a) { return a - 1 > 0; }\n"
    preprocessed = subprocess.run(["gcc", "-std=gnu11", "-E", "-"], input=source, capture_output=True, text=True, timeout=TOOL_TIMEOUT_S, check=True)
    result, _ = converted(enum_context(tmp_path), preprocessed.stdout)
    assert isinstance(result, str), result.summary
    assert "((unsigned int)(a)) - 1 > 0" in result


@pytest.mark.parametrize("function", RESIDUAL_SIGN_READS.values(), ids=RESIDUAL_SIGN_READS.keys())
def test_code_that_still_reads_the_sign_of_an_enum_type_is_an_error(tmp_path, function):
    summary = _problem(tmp_path, f"enum u {{ A, B }};\nint other(int a) {{ return a; }}\n{function}\n")
    assert SIGN_STILL_READ in summary and summary.startswith(f"{SOURCE} in f(): ")


@pytest.mark.parametrize("definition", DEFINED_IN_AN_EXPRESSION_OR_A_PARAMETER)
def test_an_enum_type_the_syntax_tree_does_not_show_is_an_error(tmp_path, definition):
    text = f"{DEFINED_IN_AN_EXPRESSION_OR_A_PARAMETER[definition]}\n"
    assert may_read_enums_differently(text)
    assert DEFINED_IN_AN_EXPRESSION.format(code=definition) in _problem(tmp_path, text)


@pytest.mark.parametrize("text", DEFINED_WHERE_THE_TREE_SHOWS_IT)
def test_an_enum_type_the_syntax_tree_shows_is_converted(tmp_path, text):
    result, _ = converted(enum_context(tmp_path), f"{text}\n")
    assert isinstance(result, str) and "((unsigned int)(" in result, result


@pytest.mark.parametrize(
    "tag, use", [("u", "int f(enum u a) { return a == B; }"), ("u$", "int f(enum u$ a) { return a == B; }"), ("u", "enum { C = ((enum u)0 - 1 > 0) ? 9 : 2 };")]
)
def test_an_enum_type_wider_than_int_is_an_error(tmp_path, tag, use):
    summary = _problem(tmp_path, f"enum {tag} {{ A, B = 0x100000000 }};\n{use}\n")
    assert f"the enum {tag} has an enumerator that fits neither int nor unsigned int" in summary


def test_an_object_of_an_unnamed_enum_type_wider_than_int_is_an_error(tmp_path):
    summary = _problem(tmp_path, "enum { A, B = 0x100000000 } mode;\nint f(void) { return mode == B; }\n")
    assert "the unnamed enum has an enumerator that fits neither int nor unsigned int" in summary


def test_constants_wider_than_int_are_allowed_next_to_an_enum_type(tmp_path):
    text = "enum { WIDE = 0x100000000 };\nenum u { A, B };\nlong f(enum u a) { return a - 1 > 0 ? WIDE : 0; }\n"
    result, _ = converted(enum_context(tmp_path), text)
    assert isinstance(result, str) and "((unsigned int)(a)) - 1 > 0" in result


def test_short_enums_are_an_error_even_in_a_function(tmp_path):
    text = "int f(void) { enum { A, B } a = A; return a - 1 < 0; }\n"
    assert SHORT_ENUMS_PROBLEM in _problem(tmp_path, text, ("-fshort-enums",))
    result, _ = converted(enum_context(tmp_path / "off", ("-fshort-enums", "-fno-short-enums")), text)
    assert isinstance(result, str)


def test_two_enum_types_of_one_name_and_different_signs_are_an_error(tmp_path):
    text = "int f(int x) { { enum u { A = -1 } a = x; if (a > 0L) return 1; } enum u { B } b = x; return b > 0L; }\n"
    assert "enum u names enum types of different sizes or signs" in _problem(tmp_path, text)


def test_a_bit_field_narrower_than_int_stays_int_through_an_assignment_and_a_comma(tmp_path):
    text = "enum u { A };\nstruct s { enum u k : 3; };\nint f(struct s *p, int x) { return (p->k = x) - 3 < 0 || (x, p->k) - 3 < 0; }\n"
    result, _ = converted(enum_context(tmp_path), text)
    assert result == text


@pytest.mark.parametrize("function", ["void f(struct s *p) { p->k >>= 1; }", "void f(struct s *p) { p->k += 1L; }", "int f(int x) { register enum u a = x; a >>= 1; return a; }"])
def test_an_in_place_operator_without_an_address_to_convert_is_an_error(tmp_path, function):
    assert NOT_CONVERTIBLE_IN_PLACE in _problem(tmp_path, f"enum u {{ A }};\nstruct s {{ enum u k : 32; }};\n{function}\n")


def test_code_clang_cannot_compile_is_an_error(tmp_path):
    assert "clang" in _problem(tmp_path, "enum u { A };\nint f(enum u a) { return __CPROVER_forall { int i; a > i }; }\n")


def test_a_rewrite_that_changes_the_meaning_is_an_error(tmp_path, monkeypatch):
    real = conversions_module.enum_rewrite

    def signed_casts(dump: str, text: str) -> EnumRewrite:
        found = real(dump, text)
        wrong = tuple(type(wrap)(wrap.begin, wrap.end, "((int)(", "))") for wrap in found.operands)
        return EnumRewrite(wrong, found.signed_types)

    monkeypatch.setattr(conversions_module, "enum_rewrite", signed_casts)
    assert MEANING_CHANGED in _problem(tmp_path, "enum u { A, B };\nint f(enum u a) { return a - 1 > 0; }\n")


def test_a_missed_operand_is_an_error(tmp_path, monkeypatch):
    real = conversions_module.enum_rewrite
    monkeypatch.setattr(conversions_module, "enum_rewrite", lambda dump, text: EnumRewrite((), real(dump, text).signed_types))
    assert SIGN_STILL_READ in _problem(tmp_path, "enum u { A, B };\nint f(enum u a) { return a - 1 > 0; }\n")


def test_atomic_enum_objects_and_the_macros_of_gcc_are_read(tmp_path):
    exchange = "__extension__ ({ __auto_type p = (&c); __typeof__ ((void)0, *p) t = (B); __atomic_exchange_n (p, t, 5); })"
    text = f"enum u {{ A, B }};\n_Atomic enum u c;\n_Atomic (enum u) d;\nint f(void) {{ d -= 1; return {exchange} - 1 > 0; }}\n"
    result, _ = converted(enum_context(tmp_path), text)
    assert result == text.replace("d -= 1", "d -= ((unsigned int)(1))").replace(exchange, f"((unsigned int)({exchange}))")


def test_offsets_count_bytes(tmp_path):
    text = 'enum u { A, B };\nconst char *s = "日本";\nint f(enum u a) { const char *t = "é"; return (a - 1 > 0) + (*t == *s); }\n'
    result, _ = converted(enum_context(tmp_path), text)
    assert result == text.replace("(a - 1", "(((unsigned int)(a)) - 1")
