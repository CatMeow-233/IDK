from __future__ import annotations

import re
import time

import pytest
from front_end_words_support import (
    EDITABLE,
    HEADER,
    cbmc_agrees,
    cbmc_disagrees,
    clang_builtin_types,
    run_in,
    window_context,
)
from record_layout_support import layout_spec

from leanc.backends.cbmc import run_cbmc
from leanc.foundation.status import Outcome, Status
from leanc.rules.c_rules import c_source_violations, preprocessed_violations
from leanc.rules.c_text import (
    LITERAL_RE,
    UNREADABLE_LIST,
    has_uncertain_literal_ends,
    lines_where,
    names_declared_with,
    without_certain_literals,
)
from leanc.rules.extended_floats import (
    COMPLEX,
    COMPLEX_TYPE_WORDS,
    EXTENDED_FLOAT_BUILTIN,
    EXTENDED_FLOAT_BUILTINS,
    GCC_DOUBLE_LIMITS,
    LONG_DOUBLE,
    ExtendedFloatUse,
    extended_float_uses,
    mentions_an_extended_float,
)
from leanc.rules.front_end_words import DECLARED_WITH_A_DIVERGENT_TYPE, FRONT_END_WORD_RULE, verified_text_word_sites

HEADER_MARKER = f'# 1 "{HEADER}"\n'
SYSTEM_MATH = (
    '# 1 "/usr/include/math.h" 1 3 4\n'
    "extern double fabs (double __x) __attribute__ ((__nothrow__ , __leaf__));\n"
    "extern long double fabsl (long double __x) __attribute__ ((__nothrow__ , __leaf__)) __attribute__ ((__const__));\n"
    "extern double nexttoward (double __x, long double __y);\n"
    "typedef struct {\n  long long __max_align_ll __attribute__((__aligned__(__alignof__(long long))));\n"
    "  long double __max_align_ld __attribute__((__aligned__(__alignof__(long double))));\n} max_align_t;\n"
    "typedef long double (*w_callback) (int);\nextern long __const__ int w_wide; extern double w_plain;\n"
    "extern double _Complex conj (double _Complex __z) __attribute__ ((__nothrow__ , __leaf__));\n"
)
FUNCTION = "{before}\nstatic long probe(void)\n{{\n    {body}\n    return {value};\n}}\n"
MATH = "#include <complex.h>\n#include <float.h>\n#include <math.h>\n#include <stddef.h>"
_GCC_LIMIT_RE = re.compile(r"^#define __DBL_(?:MAX|MIN|EPSILON|DENORM_MIN|NORM_MAX)__ (.*)$", re.MULTILINE)
MANY_WORDS = 200000
MANY_GROUPS = 20000
SCAN_BUDGET_S = 20
LONG_LINES = {
    "type_words": ("long " * MANY_WORDS, []),
    "type_words_and_double": ("long " * MANY_WORDS + "double", ["long double"]),
    "imaginary_digits": ("1" * MANY_WORDS + "i", ["1" * MANY_WORDS + "i"]),
    "exponents": ("1e+" * MANY_WORDS, []),
    "alignments": ("_Alignas(8) " * MANY_GROUPS, []),
    "alignments_in_each_other": ("_Alignas(" * MANY_GROUPS + ")" * MANY_GROUPS, []),
    "alignments_without_an_end": ("_Alignas(" * MANY_GROUPS, ["_Alignas"]),
}
IEEE754_USE = "#include <ieee754.h>\nunion {tag} u;\nint f(int d)\n{{\n    u.d = d;\n    return u.ieee.exponent;\n}}\n"
DIVERGENT_PROGRAMS = {
    "variable": ("one + tiny > one", "volatile long double one = 1; long double tiny = 0x1p-70;"),
    "constant": ("1.0L + 0x1p-70L > 1.0L", ""),
    "library": ("fabsl(one) + tiny > one", "volatile double one = 1.0; double tiny = 0x1p-70;"),
    "complex_alignment": ("_Alignof(double _Complex)", ""),
    "imaginary_product": ("__real__ (1.0i * 1.0i)", ""),
    "complex_builtin": ("_Alignof(__typeof__(__builtin_conj(1.0)))", ""),
    "complex_library_name": ("_Alignof(__typeof__(conj(1.0)))", ""),
}
AGREED_PROGRAMS = {
    "size_and_alignment": ("sizeof(long double) * 100 + _Alignof(long double)", ""),
    "max_align_t": ("sizeof(max_align_t) * 100 + _Alignof(max_align_t)", ""),
    "isnormal": ("isnormal(value) * 10 + isnan(value)", "double value = 2.5;"),
    "huge_val": ("value < HUGE_VAL", "double value = 2.5;"),
}


def program(value: str, body: str = "") -> str:
    return FUNCTION.format(before=MATH, body=body, value=value)


def uses(code: str) -> list[ExtendedFloatUse]:
    return extended_float_uses(code, lines_where(code, has_uncertain_literal_ends))


def used(code: str) -> list[str]:
    return [use.word for use in uses(code)]


def words(text: str) -> list[str]:
    return [site.message.split("'")[1] for site in verified_text_word_sites(text, lambda name: not name.startswith("/"))]


@pytest.mark.parametrize(
    "code",
    [
        "long double x;",
        "double long x;",
        "long const double x;",
        "static long\n    volatile double x;",
        "long __attribute__((unused)) double x;",
        "long _Alignas(sizeof(long)) double x;",
        "int y = (int)((long double)1 + 1);",
        "_Alignas(sizeof(char[(long double)1 > 0 ? 8 : 16])) char c;",
        "#define W_REAL long double",
        "va_arg(ap, long double);",
    ],
)
def test_long_double_is_found_in_every_specifier_order(code):
    assert used(code) == ["long double"]


@pytest.mark.parametrize(
    "code",
    [
        "long a; double b;",
        "void f(long a, double b);",
        "long f(double a);",
        "#define W_COUNT long\nstatic double x;",
        "#define W_A long\n#define W_B double",
        "double y = (double)(long)x;",
        "_Alignas(long double) unsigned char block[sizeof(long double)];",
        "unsigned long s = _Alignof(long double) + __alignof__ ( long  double );",
        "long longer; int doubled, long_double;",
        "long n = 5L, m = 0x1FL, k = 10l;",
        "int i5 = a.i, x1i;",
        "double d = 1.5e3, e = 1.5f;",
        *GCC_DOUBLE_LIMITS,
    ],
)
def test_long_double_free_code_is_accepted(code):
    assert used(code) == []


@pytest.mark.parametrize("constant", ["1.0L", "1.l", ".5L", "1e5L", "0x1p-70L", "0x.8p1l"])
def test_a_long_double_constant_is_found(constant):
    [use] = uses(f"double d = {constant};")
    assert (use.word, use.what) == (constant, LONG_DOUBLE)


def test_a_double_cast_of_another_long_double_constant_is_found():
    assert used("double d = ((double)2.5L);") == ["2.5L"]
    assert used(f"double d = {GCC_DOUBLE_LIMITS[0]} * 2.0L;") == ["2.0L"]


@pytest.mark.parametrize("constant", ["1.0i", "5i", "2.0fi", "1.5iF", ".5j", "3J"])
def test_an_imaginary_constant_is_found(constant):
    [use] = uses(f"x = {constant};")
    assert (use.word, use.what) == (constant, COMPLEX)


@pytest.mark.parametrize("word", sorted(COMPLEX_TYPE_WORDS))
def test_a_complex_type_is_found(word):
    assert used(f"double {word} z;") == [word]


@pytest.mark.parametrize("name", ["popcountll", "ctzll", "clzll", "ffsll", "isnormal", "huge_val", "labs", "ceil", "copysign"])
def test_a_builtin_without_long_double_is_accepted(name):
    assert used(f"x = __builtin_{name}(y);") == []


def test_each_builtin_with_long_double_or_a_complex_type_is_found():
    for name in EXTENDED_FLOAT_BUILTINS:
        [use] = uses(f"x = {name}(y);")
        assert (use.word, use.what) == (name, EXTENDED_FLOAT_BUILTIN)


@pytest.mark.parametrize("directive", ["#pragma w_note", "  #pragma GCC diagnostic push", "#pragma w (", "#pragma w don't"])
def test_a_directive_line_does_not_split_a_type_in_the_verified_text(directive):
    assert words(f"{HEADER_MARKER}volatile long\n{directive}\n    double one;\n") == ["long double"]
    assert words(f"{HEADER_MARKER}long one;\n{directive}\ndouble two;\n") == []


@pytest.mark.parametrize(
    "alignment",
    ["_Alignas(\n#pragma w don't\n16)", '_Alignas(sizeof(")??") > 0 ? 16 : 16)', "_Alignas('??/'') 16)", "alignas (16"],
)
def test_an_alignment_whose_end_cannot_be_read_is_reported(alignment):
    [site] = verified_text_word_sites(f"{HEADER_MARKER}long {alignment} double one;\n", lambda name: True)
    assert UNREADABLE_LIST in site.message


def test_an_alignment_word_without_a_list_is_accepted():
    assert used("#define W_ALIGN _Alignas\nint a;") == []


@pytest.mark.usefixtures("needs_cbmc")
@pytest.mark.parametrize(
    ("tag", "found"), [("ieee754_double", []), ("ieee754_float", []), ("ieee854_long_double", ["ieee854_long_double"])]
)
def test_only_the_record_with_a_long_double_member_of_a_system_header_is_found(tmp_path, tag, found):
    (tmp_path / "bits.c").write_text(IEEE754_USE.format(tag=tag), encoding="utf-8")
    assert words(run_in(tmp_path, ["gcc", "-std=gnu11", "-E", "bits.c"]).stdout) == found


def test_the_names_a_system_header_declares_with_long_double_or_a_complex_type():
    names = names_declared_with(SYSTEM_MATH, mentions_an_extended_float)
    assert names == {"fabsl", "nexttoward", "__max_align_ld", "w_callback", "conj"}


def test_the_verified_text_reports_a_system_name_in_project_text_only():
    text = f'{HEADER_MARKER}{SYSTEM_MATH}# 9 "{HEADER}" 2\ndouble a = fabsl(b);\nmax_align_t c;\ndouble d = fabs(b);\n'
    [site] = verified_text_word_sites(text, lambda name: not name.startswith("/"))
    assert DECLARED_WITH_A_DIVERGENT_TYPE in site.message and site.origin.line == 9
    assert "'fabsl'" in site.message


def test_a_system_name_in_editable_code_is_found_after_expansion():
    text = f'# 1 "{EDITABLE}"\n{SYSTEM_MATH}# 2 "{EDITABLE}" 2\ndouble a = fabsl(1.0);\ndouble c = fabs(1.0);\n'
    [found] = [item for item in preprocessed_violations(EDITABLE, text) if item.rule == FRONT_END_WORD_RULE]
    assert "'fabsl'" in found.message and found.line == 2


@pytest.mark.parametrize(
    ("line", "found"),
    [
        ('const char *s = "%5i 1.5L of long double";', []),
        ("int c = '\"'; const char *s = \"1.5L\";", []),
        ('const char *s = "\\"1.5L\\""; double d = 1.5L;', ["1.5L"]),
        ('const char *s = "a??/" 1.5L ";', ["1.5L"]),
        ('int a __attribute__((annotate("1.5L"))); double d = 1.5L;', ["1.5L"]),
        ("don't 1.5L", ["1.5L"]),
    ],
)
def test_constants_in_literals_are_skipped_only_where_the_literal_ends_are_certain(line, found):
    assert words(HEADER_MARKER + line + "\n") == found


def test_masking_keeps_every_offset_and_the_quotes():
    text = 'a = "x(1.5L)"; b = \'(\';\nint c __attribute__((\n annotate("1.5L")));\nd = "1.5L ??";\n'
    masked = without_certain_literals(text)
    assert len(masked) == len(text) and masked.count("1.5L") == 1
    assert [found.span() for found in LITERAL_RE.finditer(masked)] == [found.span() for found in LITERAL_RE.finditer(text)]


@pytest.mark.parametrize("shape", sorted(LONG_LINES))
def test_a_long_line_is_read_within_the_budget(shape):
    text, found = LONG_LINES[shape]
    started = time.perf_counter()
    assert used(text) == found
    assert time.perf_counter() - started < SCAN_BUDGET_S


@pytest.mark.parametrize("gates", [("compile", "cbmc"), ("compile", "static_analysis")], ids=["cbmc", "no_cbmc"])
def test_editable_long_double_is_a_tool_divergence_only_beside_a_gcc_preprocessed_gate(gates):
    text = "int before;\nstatic long double sum;\nstatic double _Complex z;\n"
    found = [item.line for item in c_source_violations(layout_spec(gates=gates), EDITABLE, text) if item.rule == FRONT_END_WORD_RULE]
    assert found == ([2, 3] if "cbmc" in gates else [])


@pytest.mark.usefixtures("needs_clang")
def test_the_extended_float_builtins_are_those_of_the_installed_clang(tmp_path):
    declared = clang_builtin_types(tmp_path)
    divergent = {name for name, signature in declared.items() if "long double" in signature or "_Complex" in signature}
    assert EXTENDED_FLOAT_BUILTINS == divergent


@pytest.mark.usefixtures("needs_cbmc")
def test_the_accepted_double_limits_are_those_gcc_predefines(tmp_path):
    (tmp_path / "empty.c").write_text("", encoding="utf-8")
    macros = run_in(tmp_path, ["gcc", "-std=gnu17", "-dM", "-E", "empty.c"]).stdout
    assert set(_GCC_LIMIT_RE.findall(macros)) == set(GCC_DOUBLE_LIMITS)


@pytest.mark.usefixtures("needs_clang", "needs_cbmc")
@pytest.mark.parametrize("name", sorted(DIVERGENT_PROGRAMS))
def test_cbmc_computes_another_value_with_long_double_or_complex(tmp_path, name):
    assert cbmc_disagrees(tmp_path, program(*DIVERGENT_PROGRAMS[name]))


@pytest.mark.usefixtures("needs_clang", "needs_cbmc")
@pytest.mark.parametrize("name", sorted(AGREED_PROGRAMS))
def test_cbmc_agrees_with_the_build_on_an_accepted_neighbour(tmp_path, name):
    assert cbmc_agrees(tmp_path, program(*AGREED_PROGRAMS[name]))


@pytest.mark.usefixtures("needs_clang", "needs_cbmc")
@pytest.mark.parametrize("limit", GCC_DOUBLE_LIMITS)
def test_cbmc_reads_each_accepted_double_limit_as_clang_does(tmp_path, limit):
    macro = {"+308L": "DBL_MAX", "e-308L": "DBL_MIN", "e-16L": "DBL_EPSILON", "e-324L": "DBL_TRUE_MIN"}
    [name] = [name for ending, name in macro.items() if limit.endswith(f"{ending})")]
    text = program(f"((union {{ double d; long l; }}){{ .d = {name} }}).l")
    assert cbmc_agrees(tmp_path, text)


@pytest.mark.usefixtures("needs_cbmc", "needs_clang", "needs_dwarfdump")
def test_the_bounded_gate_does_not_pass_with_long_double_in_a_protected_header(tmp_path):
    header = (
        "static inline size_t w_slot(void)\n{\n    volatile long double one = 1;\n"
        "    return one + 0x1p-70 > one ? 3 : 9;\n}\n"
    )
    result = run_cbmc(window_context(tmp_path, header=header, index="w_slot()"))
    assert result.outcome is Outcome.INCONCLUSIVE and result.status is Status.UNKNOWN, result.summary
    [listed] = result.details["front_end_words"]
    assert listed.startswith(f"{HEADER}:6: 'long double'")
