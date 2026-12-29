from __future__ import annotations

import random
import re

import pytest
from call_shapes_support import CHOICE, HEAD, OPTIONS, compared_for_any_argument, converted, failed_checks, named, results_of_the_build
from check_agreement_support import checked_text
from enum_operand_support import SOURCE
from front_end_words_support import run_in
from record_layout_support import HARNESS, SOURCE_FILE, layout_project, tally_source

from leanc.backends.cbmc import run_cbmc
from leanc.backends.cbmc.operand_conversions import NAME_IN_USE
from leanc.foundation.status import Outcome
from leanc.rules.inserted_checks import ZERO_DIVISOR
from leanc.rules.number_macros import NAN_WITH_OTHER_BITS

pytestmark = pytest.mark.usefixtures("needs_cbmc", "needs_clang")

BUILDS = (("clang", "-O0"), ("clang", "-O2"), ("gcc", "-O0"), ("gcc", "-O2"))
BITS = {"float": "unsigned", "double": "unsigned long"}
MACROS = """#define INFINITY (__builtin_inff ())
#define NAN (__builtin_nanf (""))
#define HUGE_VAL (__builtin_huge_val ())
#define HUGE_VALF (__builtin_huge_valf ())
double nan(const char *); float nanf(const char *);
"""
DECLARED = """union f { float x; unsigned b; }; union d { double x; unsigned long b; };
static unsigned float_bits(float x) { union f u = {.x = x}; return u.b; } static unsigned long double_bits(double x) { union d u = {.x = x}; return u.b; }
static float float_of(unsigned b) { union f u = {.b = b}; return u.x; } static double double_of(unsigned long b) { union d u = {.b = b}; return u.x; }
"""
CONSTANTS = [
    "INFINITY", "-INFINITY", "HUGE_VAL", "-HUGE_VAL", "HUGE_VALF", "(-(HUGE_VALF))", "__builtin_inf()", "NAN", "-NAN", "+NAN", "-(-NAN)", '__builtin_nan("")',
    "(double)NAN", "-(float)NAN", '(double)-(float)-__builtin_nan("")', "INFINITY + 1", "1 ? INFINITY : 2", "0 ? 1 : HUGE_VAL",
]
CALLS = ['nan("")', '-nan("")', 'nanf("")', '(float)nan("")', '(double)-(float)-nan("")']
AS_WRITTEN = {
    "double f(void) { double best = INFINITY; return best; }": "division by zero in 1.0f / 0.0f",
    "double f(void) { return HUGE_VAL; }": "division by zero in 1.0 / 0.0",
    "float f(void) { return -NAN; }": "division by zero in 0.0f / 0.0f",
    "static double table[2] = {1.5, INFINITY}; double f(void) { return table[1]; }": "division by zero in 1.0f / 0.0f",
}
WRITTEN_DIVISIONS = ["double f(void) { return 1.0 / 0.0; }", "float f(void) { float zero = 0; return NAN / zero; }", "double f(void) { return INFINITY / (0 * 1.0); }"]
CLASSES = [
    "__builtin_isfinite(x)", "__builtin_isnan(x)", "__builtin_isinf_sign(x)", "__builtin_isnormal(x)", "__builtin_signbit(x)", "__builtin_fpclassify(0, 1, 4, 3, 2, x)",
    *(f"__builtin_is{name}(x, y)" for name in ("greater", "greaterequal", "less", "lessequal", "lessgreater", "unordered")),
]
EDGES = {
    "float": [0, 1, 0x7FFFFF, 0x800000, 0x3F800000, 0x7F7FFFFF, 0x7F800000, 0x7F800001, 0x7FC00000], "double": [
        0, 1, 0xFFFFFFFFFFFFF, 0x10000000000000, 0x3FF0000000000000, 0x7FEFFFFFFFFFFFFF, 0x7FF0000000000000, 0x7FF0000000000001, 0x7FF8000000000000,
    ],
}
WIDTH, SUFFIX, RANDOM_PATTERNS = {"float": 32, "double": 64}, {"float": "U", "double": "UL"}, 40
ONCE = """static int calls; static double next(double *x) { *x += 1; calls++; return *x; } static float nextf(float *x) { *x += 1; calls++; return *x; }
"""
READ_ONCE = {
    "classes": "int F(int n) { double x = n; int a = __builtin_fpclassify(0, 1, 4, 3, 2, next(&x)); return a * 100 + (int)x; }",
    "infinite": "int F(int n) { float x = n ? n : __builtin_inff(); calls = 0; int a = __builtin_isinf_sign(nextf(&x)); return a * 100 + calls; }",
    "finite": "int F(int n) { double x = n; int a = __builtin_isfinite(next(&x)) + __builtin_isnan(x); return a * 100 + (int)x; }",
    "compared": "int F(int n) { double x = n, y = 3; int a = __builtin_isgreater(next(&x), next(&y)) + __builtin_islessgreater(next(&y), 5); return a * 100 + (int)(x * 10 + y); }",
    "steps": "int F(int n) { double t[4] = {1, 2, 3, 4}, *p = t; int a = __builtin_isless(*p++, n) + __builtin_isunordered(*p++, *p) * 2; return a * 10 + (int)(p - t); }",
    "nested": "int F(int n) { float a = n, b = 2; return __builtin_isgreater(__builtin_isless(a, b) ? b / 3.0f : a, b / (a + 1.0f)) * 2 + __builtin_isfinite(a / b); }",
    "beside_a_call": "int F(int n) { double x = n; int k = n; int a = __builtin_isgreaterequal(x, k) + (k = 5); return a * 10 + k; }",
}


def _native(directory, program):
    (directory / "native.c").write_text(f"int printf(const char *, ...);\n{program}", encoding="utf-8")
    found = []
    for compiler, level in BUILDS:
        built = run_in(directory, [compiler, "-w", "-std=gnu17", level, "-o", "native", "native.c", "-lm"])
        assert built.returncode == 0, built.stderr[:1500]
        found.append(run_in(directory, ["./native"]).stdout.split())
    return found


def _constants(kind, check):
    names = {name: f"{name}_{kind}" for name in ("file", "table", "inside", "row")}
    listed = ", ".join(CONSTANTS)
    objects = [f"static const {kind} {names['table']}[] = {{{listed}}};"]
    objects += [f"static {kind} {names['file']}{at} = {constant};" for at, constant in enumerate(CONSTANTS)]
    lines = [f"static const {kind} {names['row']}[] = {{{listed}}};"]
    for at, constant in enumerate(CONSTANTS):
        lines.append(f"{{ static {kind} {names['inside']} = {constant}; {kind} value = {constant};")
        places = (f"{names['table']}[{at}]", f"{names['file']}{at}", names["inside"], f"{names['row']}[{at}]", "value", f"({kind})({constant})")
        lines.append(" ".join(check(f"{kind}_bits({place})", f"{kind} {at}") for place in places) + " }")
    lines += [f"{{ {kind} value = {call}; {check(f'{kind}_bits(value)', f'{kind} call {CALLS.index(call)}')} }}" for call in CALLS]
    return "\n".join(objects) + "\n", "\n".join(lines) + "\n"


def test_infinity_and_nan_have_the_bits_of_the_build_everywhere_and_no_check(tmp_path):
    parts = [_constants(kind, lambda bits, name: f'printf("%lu\\n", (unsigned long){bits});') for kind in BITS]
    objects, lines = map("".join, zip(*parts))
    [bits, *others] = _native(tmp_path, f"{MACROS}{DECLARED}{objects}int main(void) {{ {lines} return 0; }}\n")
    assert len(bits) == 2 * (6 * len(CONSTANTS) + len(CALLS)) and others == [bits] * len(others)
    expected = iter(bits)
    parts = [_constants(kind, lambda found, name: f'__CPROVER_assert({found} == {next(expected)}UL, "{name}");') for kind in BITS]
    objects, lines = map("".join, zip(*parts))
    text = _preprocessed(f"{MACROS}{DECLARED}{objects}int main(void) {{ {lines} __CPROVER_assert(0, \"end\"); return 0; }}\n", tmp_path)
    assert failed_checks(tmp_path, converted(tmp_path, text), *OPTIONS, "--object-bits", "12") == {("main", "end")}


def _preprocessed(text, directory):
    (directory / "macros.c").write_text(text, encoding="utf-8")
    return re.sub(r"^#.*\n", "", run_in(directory, ["gcc", "-E", "macros.c"]).stdout, flags=re.MULTILINE)


@pytest.mark.parametrize("code", AS_WRITTEN)
def test_cbmc_itself_reports_a_division_by_zero(tmp_path, code):
    text = _preprocessed(f"{MACROS}{code}\nint main(void) {{ f(); return 0; }}\n", tmp_path)
    assert {found for _, found in failed_checks(tmp_path, HEAD + text)} == {AS_WRITTEN[code]}
    assert failed_checks(tmp_path, converted(tmp_path, text)) == set()


def test_cbmc_itself_takes_neither_as_a_constant_inside_a_function(tmp_path):
    for constant in ("INFINITY", "HUGE_VAL", "NAN"):
        text = _preprocessed(f"{MACROS}int main(void) {{ static double low = {constant}; return low > 0 && low < 1; }}\n", tmp_path)
        with pytest.raises(AssertionError, match="expected constant expression"):
            failed_checks(tmp_path, HEAD + text)
        assert failed_checks(tmp_path, converted(tmp_path, text)) == set()


@pytest.mark.parametrize("code", WRITTEN_DIVISIONS)
def test_a_division_by_zero_that_the_program_writes_is_still_reported(tmp_path, code):
    text = converted(tmp_path, _preprocessed(f"{MACROS}{code}\nint main(void) {{ f(); return 0; }}\n", tmp_path))
    assert ("f", ZERO_DIVISOR) in failed_checks(tmp_path, text)


def _patterns(kind):
    chosen = random.Random(kind)
    sign = 1 << WIDTH[kind] - 1
    edges = [bits | side for bits in EDGES[kind] for side in (0, sign)]
    return edges + [chosen.getrandbits(WIDTH[kind]) for _ in range(RANDOM_PATTERNS)]


@pytest.mark.parametrize("kind", BITS)
def test_every_class_and_comparison_gives_the_value_of_the_build(tmp_path, kind):
    patterns, integer = _patterns(kind), BITS[kind]
    chosen = random.Random(f"{kind} pairs")
    pairs = [(one, other) for one in patterns for other in (one, *chosen.sample(patterns, 3))]
    table = f"static const {integer} left[] = {{{', '.join(f'{one}{SUFFIX[kind]}' for one, _ in pairs)}}}, right[] = {{{', '.join(f'{other}{SUFFIX[kind]}' for _, other in pairs)}}};\n"
    read = f"{kind} x = {kind}_of(left[i]), y = {kind}_of(right[i]);"
    printed = " ".join(f'printf("%d ", {"!!" if "signbit" in form else ""}({form}));' for form in CLASSES)
    values = _native(tmp_path, f"{DECLARED}{table}int main(void) {{ for (int i = 0; i < {len(pairs)}; i++) {{ {read} {printed} }} return 0; }}\n")
    assert len(values[0]) == len(pairs) * len(CLASSES) and all(other == values[0] for other in values[1:])
    rows = [values[0][at :: len(CLASSES)] for at in range(len(CLASSES))]
    expected = "".join(f"static const signed char row{at}[] = {{{', '.join(row)}}};\n" for at, row in enumerate(rows))
    checks = " ".join(f'__CPROVER_assert(({form}) == row{at}[i], "{form}");' for at, form in enumerate(CLASSES))
    program = f"{CHOICE}{DECLARED}{table}{expected}int main(void) {{ int i = nondet_int(); if (i < 0 || i >= {len(pairs)}) return 0; {read} {checks} return 0; }}\n"
    assert failed_checks(tmp_path, converted(tmp_path, program), "--bounds-check") == set()


def test_the_operands_are_computed_once(tmp_path):
    values = results_of_the_build(tmp_path, ONCE, READ_ONCE, range(4))
    program = f"{ONCE}{named(READ_ONCE)}{compared_for_any_argument(values, 1)}"
    assert failed_checks(tmp_path, converted(tmp_path, program)) == {("main", f"{name} is reached") for name in READ_ONCE}


def test_cbmc_itself_computes_an_operand_several_times(tmp_path):
    shapes = {name: READ_ONCE[name] for name in ("classes", "infinite")}
    values = results_of_the_build(tmp_path, ONCE, shapes, range(4))
    failed = failed_checks(tmp_path, f"{HEAD}{ONCE}{named(shapes)}{compared_for_any_argument(values, 1)}")
    assert {("main", name) for name in shapes} <= failed


@pytest.mark.parametrize("code, shown", [('double f(void) { return nan("1"); }', 'nan("1")'), ("double f(const char *t) { return -nan(t); }", "nan(t)")])
def test_a_nan_with_other_bits_is_refused_with_a_way_out(tmp_path, code, shown):
    problem = checked_text(tmp_path, f"{HEAD}double nan(const char *);\n{code}\n", ()).text
    assert problem.outcome is Outcome.INCONCLUSIVE and f"{SOURCE}:2: {NAN_WITH_OTHER_BITS.format(code=shown)}" in problem.summary


@pytest.mark.parametrize("code, name", [
    ("int f(double lean_c_right) { return __builtin_isgreater(1.5, lean_c_right); }", "lean_c_right"),
    ("struct s { double d; }; int g(int, ...); int f(struct s lean_c_union_value) { return g(1, lean_c_union_value); }", "lean_c_union_value"),
])
def test_a_name_of_the_inserted_code_is_refused(tmp_path, code, name):
    problem = checked_text(tmp_path, f"{HEAD}{code}\n", ()).text
    assert problem.outcome is Outcome.ERROR and NAME_IN_USE.format(name=name) in problem.summary


def test_a_check_inside_code_that_is_replaced_is_refused(tmp_path):
    code = "int f(double y, double x) { return __builtin_fpclassify((int)y, 1, 4, 3, 2, x++); }"
    problem = checked_text(tmp_path, f"{HEAD}{code}\n", ()).text
    assert problem.outcome is Outcome.ERROR and "the value of a macro of <math.h>" in problem.summary and "each would end inside the other" in problem.summary


@pytest.mark.usefixtures("needs_layout_tools")
def test_the_gate_passes_with_the_macros_of_math_h_and_finds_a_wrong_use(tmp_path):
    helper = (
        "#include <math.h>\nstatic double w_low(const unsigned char *table, size_t count)\n{\n    static const double start[2] = {INFINITY, NAN};\n"
        "    double low = start[0];\n    for (size_t i = 0; i < count && i < 4; i++) {\n        low = fmin_of(table[i], low);\n    }\n    return low;\n}\n"
    ).replace("fmin_of(table[i], low)", "isless(table[i], low) ? table[i] : low")
    source = tally_source(helper, "0").replace("    unsigned total = 0;", "    double low = w_low(table, count);\n    unsigned total = @START@;")
    right, wrong = source.replace("@START@", "isfinite(low) ? (unsigned)low * 0u : 0u"), source.replace("@START@", "(unsigned)low * 0u")
    assert run_cbmc(layout_project(tmp_path / "right", source=right, harness=HARNESS)).outcome is Outcome.PASS
    [failure] = run_cbmc(layout_project(tmp_path / "wrong", source=wrong, harness=HARNESS)).failures
    assert failure.location.file == SOURCE_FILE and failure.description.startswith("arithmetic overflow on float to integer")
