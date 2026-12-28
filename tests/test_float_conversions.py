from __future__ import annotations

import re
import subprocess
from pathlib import Path

import pytest
from enum_operand_support import SOURCE, converted, enum_context, is_refused_at
from front_end_words_support import TOOL_TIMEOUT_S, run_in
from record_layout_support import (
    HARNESS, HARNESS_FILE, PLAIN_HEADER, SIGNATURE, SOURCE_FILE, layout_project, tally_source, without_the_operand_conversions,
)

from leanc.backends.cbmc import run_cbmc
from leanc.backends.cbmc.execution import ToolProblem, cbmc_limits
from leanc.backends.cbmc.operand_conversions import NESTED_TOO_DEEPLY
from leanc.backends.cbmc.program_inputs import prepare_inputs
from leanc.foundation.status import Outcome, Status
from leanc.rules.clang_tree import integer_types
from leanc.rules.float_conversions import CHECKED_VALUE, OUT_OF_RANGE, OUTSIDE, UNKNOWN
from leanc.rules.float_updates import IN_PLACE
from leanc.toolchain.tools import find_cbmc, find_clang

HEAD = f'# 1 "{SOURCE}"\n'
INTEGERS = integer_types(char_is_unsigned=False)
TYPES = [name for name in INTEGERS if name not in ("void", "_Bool", "long long", "unsigned long long")]
INSIDE_INT = "lean_c_value > -2147483649.0 && lean_c_value < 2147483648.0"
CASE = "{declared} = {value}; {kind} to_{index} = from_{index};"
PLACES = {
    "cast": "int f(double x) { return (int)x; }",
    "return": "int f(double x) { return x; }",
    "initialiser": "int f(double x) { int r[2] = {1, x}; return r[1]; }",
    "assignment": "int f(double x) { int r; r = x; return r; }",
    "argument": "static int g(int a) { return a; } int f(double x) { return g(x); }",
    "index": "static int t[1]; int f(double x) { return x < 1 && x >= 0 ? t[(int)x] : (int)x; }",
    "condition": "int f(double x) { return x >= 1 && (int)x > 3; }",
    "loop": "int f(double x) { int r = 0; for (int i = 0; i < (int)x && i < 2; i++) r++; return r; }",
    "switch": "int f(double x) { switch ((int)x) { case 1: return 2; default: return 0; } }",
    "comma": "int f(double x) { return (int)(1.0, x); }",
    "single_precision": "int f(double x) { return (int)((float)x / 2); }",
    "of_a_conversion": "int f(double x) { return (int)((short)x + 0.5f); }",
    "in_place": "int f(double x) { int r = 1; r += x; return r; }",
    "in_place_behind_a_pointer": "int f(double x) { unsigned char r[2] = {1, 2}, *p = r; int i = 1; return p[i] *= (float)x; }",
    "in_place_of_a_bit_field": "struct s { unsigned a : 3; int b : 4; }; int f(double x) { struct s s = {1, 2}; s.b -= x; return s.b; }",
    "initialiser_of_a_bit_field": "struct s { int a : 4; }; int f(double x) { struct s s = {.a = x}; return s.a; }",
    "atomic": "int f(double x) { _Atomic int r = x; return r + 0; }",
    "declared_with_an_attribute": "extern __attribute__((pure)) double level(int a); int f(double x) { return level(1); }",
    "declared_with_an_attribute_after_the_type": "extern double __attribute__((const)) level(int a); int f(double x) { return level(1); }",
    "declared_second": "extern double other(int a), level(int a); int f(double x) { return level(1); }",
    "declared_with_an_alignment": "extern _Alignas(16) double level; int f(double x) { return level; }",
}
GUARDED = {
    "both_sides": "int f(double x) { return x > -1.0 && x < 100.0 ? (int)x : 0; }",
    "statement": "int f(double x) { if (!(x >= 0 && x < 256)) return 0; unsigned char r = x; return r; }",
    "bounded_loop": "int f(double x) { int r = 0; if (!(x >= 0 && x <= 2)) return 0; for (int i = 0; i < (int)x; i++) r++; return r; }",
}
CONSTANTS = [
    "static const int limits[] = {(int)(0.75 * 1000), -1.5, +2.5f};", "enum { HALF = (int)(9 / 2.0) };", "enum { RATE = 44100, NEXT }; static int n = (int)(NEXT * 0.02);",
    "static int n = (int)((4 * 1024 - 7 / 2) * 1.5f);", "static int n = 2147483583.0f;", "void f(void) { _Static_assert((int)2.5 == 2, \"\"); }", "struct s { int k : (int)3.5; };",
    "int f(int a) { static int n = 2.5; switch (a) { case (int)1e3: return n; } return 2147483647.5; }",
    "unsigned long f(void) { return sizeof((int)1e30) + (int)-(2.0 + 1); }", "_Bool f(double x) { return x; }", "float f(int a, float b) { b += a; return b; }",
]
REFUSED = {
    "static int n = 1e10;": OUTSIDE.format(code="1e10"),
    "int f(void) { return (int)(3e9 - 1); }": OUTSIDE.format(code="(int)(3e9 - 1)"),
    "static unsigned n = -1.0;": OUTSIDE.format(code="-1.0"),
    "static int n = (int)(3e9 * (1 - 1 / 2));": OUTSIDE.format(code="(int)(3e9 * (1 - 1 / 2))"),
    "static int n = (int)(float)2147483647;": OUTSIDE.format(code="(int)(float)2147483647"),
    "enum { LOW = 100, NEXT }; static signed char n = NEXT * 1.27;": OUTSIDE.format(code="NEXT * 1.27"),
    "static int n = 2147483584.0f;": OUTSIDE.format(code="2147483584.0f"),
    "int f(void) { return (int)(2147483520.0f + 100.0f); }": OUTSIDE.format(code="(int)(2147483520.0f + 100.0f)"),
    "static int n = (int)(sizeof(int) * 1.5);": UNKNOWN.format(code="(int)(sizeof(int) * 1.5)"),
    "static long n = (long)((0u - 1) * 1.0);": UNKNOWN.format(code="(long)((0u - 1) * 1.0)"),
    "static int n = (int)(-7 / 2 * 1.0);": UNKNOWN.format(code="(int)(-7 / 2 * 1.0)"),
    "void f(void) { _Static_assert((int)(sizeof(int) * 1.5) == 6, \"\"); }": UNKNOWN.format(code="(int)(sizeof(int) * 1.5)"),
    "int f(__float128 x) { return (int)x; }": UNKNOWN.format(code="(int)x"),
    "static int n = (int)(1 / 0.0);": UNKNOWN.format(code="(int)(1 / 0.0)"),
    "enum mode { OFF, ON }; enum mode f(double x) { return x; }": UNKNOWN.format(code="x"),
    "int f(int *p, double x) { *p++ += x; return *p; }": IN_PLACE.format(code="*p++ += x"),
    "int f(int n, long double x) { n += x; return n; }": IN_PLACE.format(code="n += x"),
    "_Bool f(_Bool b, float x) { b *= x; return b; }": IN_PLACE.format(code="b *= x"),
    "enum mode { OFF, ON }; enum mode f(enum mode m) { m *= 0.5; return m; }": IN_PLACE.format(code="m *= 0.5"),
    f"int f(double {CHECKED_VALUE}) {{ return {CHECKED_VALUE}; }}": f"the text holds the name {CHECKED_VALUE}",
}
DEEP = 1200
LEVEL = "static int w_level(double level)\n{{\n    static const int slots[4] = {{0, 1, 2, 3}};\n    if ({outside})\n        return 0;\n    return slots[(int)level];\n}}\n"
NAN_REACHES_THE_CAST = "level < 0.0 || level >= 4.0"
NAN_IS_LEFT_OUT = "!(level >= 0.0 && level < 4.0)"


def checked(tmp_path: Path, text: str) -> str | ToolProblem:
    return converted(enum_context(tmp_path), HEAD + text)[0]


def failing_functions(tmp_path: Path, text: str, *options: str) -> set[str]:
    (tmp_path / "unit.i").write_text(text, encoding="utf-8")
    done = run_in(tmp_path, [str(find_cbmc()), "unit.i", "--unwind", "4", "--unwinding-assertions", *options])
    assert "VERIFICATION" in done.stdout, done.stdout[-800:]
    return set(re.findall(rf"^\[(\w+)\.assertion\.\d+\] line \d+ {re.escape(OUT_OF_RANGE)}: FAILURE$", done.stdout, re.MULTILINE))


def boundary_values() -> list[tuple[str, str]]:
    edges = []
    for name in TYPES:
        values = INTEGERS[name].values
        half = 0.5 if len_in_bits(values) < 53 else 0.0
        edges += [(name, f"{limit}") for limit in (float(values.start) - half, float(values.stop) - half, float(values.stop), 2.0**140, -(2.0**140))]
        edges += [(name, f"{float(values.start) - (1 if half else 2.0**80)}"), (name, "0.0 / zero")]
    return edges


def len_in_bits(values: range) -> int:
    return (values.stop - values.start - 1).bit_length()


@pytest.mark.usefixtures("needs_clang")
def test_the_check_surrounds_the_converted_value_and_moves_no_line(tmp_path):
    text = "int f(double a,\n    float b)\n{\n    return (int)(a +\n        b);\n}\n"
    result = checked(tmp_path, text)
    inserted = f'(int)({{ double {CHECKED_VALUE} = ((a +\n        b)); __CPROVER_assert({INSIDE_INT}, "{OUT_OF_RANGE}"); {CHECKED_VALUE}; }})'
    assert result == HEAD + text.replace("(int)(a +\n        b)", inserted)


@pytest.mark.usefixtures("needs_cbmc", "needs_clang")
def test_the_check_fails_exactly_where_ubsan_reports_the_conversion(tmp_path):
    cases = boundary_values()
    functions = "".join(
        f"void case_{index}(void) {{ {CASE.format(declared=f'volatile double from_{index}', value=value, kind=kind, index=index)} (void)to_{index}; }}\n"
        for index, (kind, value) in enumerate(cases)
    )
    calls = " ".join(f"case_{index}();" for index in range(len(cases)))
    program = f"static volatile double zero = 0.0;\n{functions}int main(void) {{ {calls} return 0; }}\n"
    result = checked(tmp_path, program)
    assert isinstance(result, str), result
    (tmp_path / "native.c").write_text(program, encoding="utf-8")
    built = run_in(tmp_path, [str(find_clang()), "-fsanitize=float-cast-overflow", "-fsanitize-recover=all", "-o", "native", "native.c"])
    assert built.returncode == 0, built.stderr
    done = subprocess.run([str(tmp_path / "native")], capture_output=True, text=True, timeout=TOOL_TIMEOUT_S, check=False)
    reported = {f"case_{int(line) - 2}" for line in re.findall(r"native\.c:(\d+):\d+: runtime error", done.stderr)}
    assert len(reported) > len(TYPES) * 3 and failing_functions(tmp_path, result) == reported


@pytest.mark.usefixtures("needs_cbmc", "needs_clang")
@pytest.mark.parametrize("name", [*PLACES, *GUARDED])
def test_a_conversion_is_checked_wherever_the_code_evaluates_it(tmp_path, name):
    text = {**PLACES, **GUARDED}[name]
    result = checked(tmp_path, f"double nondet_double(void);\n{text}\nint main(void) {{ return f(nondet_double()); }}\n")
    assert isinstance(result, str), result
    assert failing_functions(tmp_path, result) == ({"f"} if name in PLACES else set())


@pytest.mark.usefixtures("needs_clang")
@pytest.mark.parametrize("text", CONSTANTS)
def test_constants_that_fit_and_other_conversions_need_no_check(tmp_path, text):
    assert checked(tmp_path, text) == HEAD + text


@pytest.mark.usefixtures("needs_clang")
@pytest.mark.parametrize("text", REFUSED)
def test_a_conversion_that_cannot_be_checked_is_refused(tmp_path, text):
    problem = checked(tmp_path, text)
    assert isinstance(problem, ToolProblem) and problem.outcome is Outcome.ERROR and REFUSED[text] in problem.summary
    assert CHECKED_VALUE in text or is_refused_at(problem, 1, REFUSED[text]), problem


@pytest.mark.usefixtures("needs_cbmc", "needs_clang")
@pytest.mark.parametrize("flag, options, outside", [("-funsigned-char", ["--unsigned-char"], {"below"}), ("-Wall", [], {"above"})])
def test_the_range_of_char_follows_the_flag(tmp_path, flag, options, outside):
    text = "char above(double x) { return x; }\nchar below(double x) { return x; }\nint main(void) { above(200.5); below(-5.0); return 0; }\n"
    result = converted(enum_context(tmp_path, (flag,)), HEAD + text)[0]
    assert failing_functions(tmp_path, result, *options) == outside


@pytest.mark.usefixtures("needs_clang")
def test_a_very_deep_expression_is_an_error(tmp_path):
    assert NESTED_TOO_DEEPLY in checked(tmp_path, f"int f(double x) {{ return (int)(x{' + 1.0' * DEEP}); }}").summary


def level_project(tmp_path: Path, outside: str):
    harness = HARNESS.replace("int main(void)", "double nondet_double(void);\nint main(void)")
    source = tally_source(LEVEL.format(outside=outside), "w_level(w_input()) * 0").replace("static int w_level", "double w_input(void);\nstatic int w_level")
    return layout_project(tmp_path, source=source, harness=harness.replace("int main(void)", "double w_input(void) { return nondet_double(); }\nint main(void)"))


@pytest.mark.usefixtures("needs_cbmc", "needs_clang")
def test_both_copies_of_a_header_function_are_checked(tmp_path):
    header = PLAIN_HEADER.replace(SIGNATURE, f"inline int w_whole(double level) {{ return (int)level; }}\n{SIGNATURE}")
    ctx = layout_project(tmp_path, source=tally_source(""), header=header)
    inputs = prepare_inputs(ctx, cbmc_limits(ctx), [], with_vacuity=False)
    assert [Path(unit).read_text(encoding="utf-8").count(OUT_OF_RANGE) for unit in inputs.verify] == [1, 1]


@pytest.mark.usefixtures("needs_cbmc", "needs_layout_tools")
def test_a_check_in_the_harness_is_no_assertion_of_the_harness(tmp_path):
    harness = HARNESS.replace("int main(void)\n{", "double nondet_double(void);\nint main(void)\n{\n    double level = nondet_double();\n    int whole = @;")
    kept = run_cbmc(layout_project(tmp_path / "kept", source=tally_source(""), harness=harness.replace("@", "level > 0 && level < 9 ? (int)level : 0")))
    assert kept.outcome is Outcome.PASS and kept.details["harness_assertions"] == {"in_source": 1, "cbmc_properties": 1}, kept.summary
    lost = run_cbmc(layout_project(tmp_path / "lost", source=tally_source(""), harness=harness.replace("@", "(int)level")))
    assert [(f.description, f.location.file) for f in lost.failures] == [(OUT_OF_RANGE, HARNESS_FILE)], lost.summary


@pytest.mark.usefixtures("needs_cbmc", "needs_layout_tools")
def test_the_bounded_gate_finds_the_number_that_is_none(tmp_path, monkeypatch):
    found = run_cbmc(level_project(tmp_path / "found", NAN_REACHES_THE_CAST))
    assert found.outcome is Outcome.FAIL and found.status is Status.COUNTEREXAMPLE_FOUND, found.summary
    [failure] = found.failures
    assert failure.description == OUT_OF_RANGE and failure.location.file == SOURCE_FILE and failure.location.function == "w_level"
    assert "undefined behaviour in C (C17 6.3.1.4)" in failure.explanation
    assert run_cbmc(level_project(tmp_path / "guarded", NAN_IS_LEFT_OUT)).outcome is Outcome.PASS
    without_the_operand_conversions(monkeypatch)
    assert run_cbmc(level_project(tmp_path / "as-written", NAN_REACHES_THE_CAST)).outcome is Outcome.PASS
