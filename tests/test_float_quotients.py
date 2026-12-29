from __future__ import annotations

import re
from pathlib import Path

import pytest
from enum_operand_support import SOURCE, converted, enum_context, is_refused_at
from front_end_words_support import run_in
from record_layout_support import HARNESS, HARNESS_FILE, SOURCE_FILE, layout_project, tally_source, without_the_operand_conversions

from leanc.backends.approved_view import APPROVED_FILE_PROBLEMS
from leanc.backends.cbmc import run_cbmc
from leanc.backends.cbmc.library_models import model_sections
from leanc.foundation.status import Outcome
from leanc.rules.float_quotients import DIVIDED_IN_PLACE, DIVIDED_VECTORS, DIVIDEND, DIVISOR, UNSURE_QUOTIENT
from leanc.rules.inserted_checks import ZERO_DIVISOR, copied
from leanc.rules.library_models import EXACT_QUOTIENTS
from leanc.rules.store_places import STORED_AT
from leanc.toolchain.tools import find_cbmc, find_clang

HEAD = f'# 1 "{SOURCE}"\n'
WITHOUT_FOLDING = ("--no-simplify", "--no-propagation")
FAILED_RE = re.compile(r"^\[case_(\d+)\.assertion\.\d+\] line \d+ (.*): FAILURE$", re.MULTILINE)
WRONG = "another quotient"
SUBNORMAL = {
    "float": ["0x1p-149f", "-0x5p-149f", "0x7p-149f", "0x2aaabp-149f", "0x1.fffffcp-127f"],
    "double": ["0x1p-1074", "-0x5p-1074", "0x2aaaaaaabp-1074", "0x1.ffffffffffffep-1023"],
}
NORMAL = {"float": ["0x1p-126f", "0x1.8p-100f", "1.1f", "0x1.fffffep127f"], "double": ["0x1p-1022", "0x1.8p-900", "1.1", "0x1.8p1000"]}
SMALL_DIVISORS = {"float": ["0x1.fffffep-2f", "-0.3f", "3e-39f", "0x1.8p-120f"], "double": ["0x1.fffffffffffffp-2", "-0.3", "3e-310", "0x1.8p-1000"]}
OTHER_DIVISORS = {"float": ["0.5f", "-0.7f", "1.0f", "3.3f", "0x1.8p120f"], "double": ["0.5", "-0.7", "1.0", "3.3", "0x1.8p1000"]}
CHECKED = {
    "float f(float x, float y) { return x / y; }": 1,
    "double f(double x, double y) { return x / y / x; }": 2,
    "double f(double x) { return x / 0.1; }": 1,
    "float f(float *p, float y) { *p /= y; return *p; }": 1,
    "struct s { double part; }; double f(struct s *p, double y) { p->part /= y; return p->part; }": 1,
    "float f(float x, float y, int n) { return n ? x / y : (x + y) / (y - x); }": 2,
    "double f(double x, float y) { return x / y; }": 1,
    "float f(float y) { return 1e-40f / y; }": 1,
    "void f(float *v, int n, float y) { for (int i = 0; i < n; i++) v[i] /= y; }": 1,
    "struct m { double at[3][3]; }; void f(struct m *a, int i, double s) { a->at[i][i ? 0 : i + 1] /= s; (*(a + 1)).at[2]\n[1] /= s; }": 2,
}
UNCHECKED = [
    "float f(float x) { return x / 2.0f + x / 0.25f + x / 100 + x / -0.5f; }",
    "float f(float x, int n) { return x / n + x / (float)(n + 1); }",
    "float f(float y, int n) { return 1.0f / y + n / y + 0.0f / y; }",
    "double f(float x, double y) { return x / y; }",
    "float f(float x, double y) { x /= y; x /= 3; return x; }",
    "static double part = 1e-310 / 0.3; double f(double x, double y) { return part + sizeof(x / y); }",
    "int f(int a, int b) { return b ? a / b : 0; }",
    "typedef int v4 __attribute__((vector_size(16))); v4 f(v4 a) { return a / 2; }",
]
VECTOR = "typedef float v4 __attribute__((vector_size(16))); "
REFUSED = {
    "float f(float *p, float y) { p[({ 1; })] /= y; return *p; }": DIVIDED_IN_PLACE.format(code="p[({ 1; })] /= y"),
    VECTOR + "v4 f(v4 a, v4 b) { return a / b; }": DIVIDED_VECTORS.format(code="a / b"),
    VECTOR + "v4 f(v4 a, float b) { a /= b; return a; }": DIVIDED_VECTORS.format(code="a /= b"),
    "__attribute__((vector_size(16))) double two; void f(void) { two = two / two; }": DIVIDED_VECTORS.format(code="two / two"),
    "float f(float *p, float y) { *p++ /= y; return *p; }": DIVIDED_IN_PLACE.format(code="*p++ /= y"),
    "int g(void); float f(float *p, float y) { p[g()] /= y; return *p; }": DIVIDED_IN_PLACE.format(code="p[g()] /= y"),
}
PART = (
    "static int w_part(unsigned level)\n{{\n    static const float parts[2] = {{0x8p-149f, 0x5p-149f}};\n    static const int kept[1] = {{0}};\n"
    "    float part = {part};\n    return kept[part / 3e-39f == {quotient}f];\n}}\n"
)
SUBNORMAL_PART, NORMAL_PART = "parts[level > 255]", "parts[level > 255] * 0x1p30f"
QUOTIENT_OF_THE_BUILD = "0x1.39771p-19"
CALL = "w_part(table[0] + 256u * (count == 4 && table[1] == 0xA7))"

Case = tuple[str, str, str]


def program(cases: list[Case], expression: str) -> str:
    functions = "".join(
        f'void case_{index}(void) {{ {kind} a = {dividend}, b = {divisor}; {expression.format(index=index)} }}\n'
        for index, (kind, dividend, divisor) in enumerate(cases)
    )
    return f"{functions}int main(void) {{ {' '.join(f'case_{index}();' for index in range(len(cases)))} return 0; }}\n"


def failed(tmp_path: Path, text: str) -> dict[str, set[int]]:
    (tmp_path / "unit.i").write_text(text + "".join(model_sections()[name] for name in EXACT_QUOTIENTS), encoding="utf-8")
    done = run_in(tmp_path, [str(find_cbmc()), "unit.i", *WITHOUT_FOLDING])
    assert "VERIFICATION" in done.stdout, done.stdout[-800:]
    found: dict[str, set[int]] = {WRONG: set(), UNSURE_QUOTIENT: set(), ZERO_DIVISOR: set()}
    for index, description in FAILED_RE.findall(done.stdout):
        found[description].add(int(index))
    return found


@pytest.mark.usefixtures("needs_cbmc", "needs_clang")
@pytest.mark.parametrize("kind", SUBNORMAL)
@pytest.mark.parametrize("divisors", [SMALL_DIVISORS, OTHER_DIVISORS])
def test_the_check_fails_wherever_cbmc_gives_another_quotient_than_the_build(tmp_path, kind, divisors):
    cases = [(kind, dividend, divisor) for dividend in (*SUBNORMAL[kind], *NORMAL[kind]) for divisor in divisors[kind]]
    unsure = {index for index, (_, dividend, _) in enumerate(cases) if dividend in SUBNORMAL[kind] and divisors is SMALL_DIVISORS}
    (tmp_path / "native.c").write_text("#include <stdio.h>\n" + program(cases, 'printf("%a\\n", a / b);'), encoding="utf-8")
    built = run_in(tmp_path, [str(find_clang()), "-O0", "-o", "native", "native.c"])
    assert built.returncode == 0, built.stderr
    quotients = run_in(tmp_path, ["./native"]).stdout.split()
    assert len(quotients) == len(cases)
    text = program(cases, '__CPROVER_assert(a / b == q_{index}, "' + WRONG + '");')
    for index, quotient in enumerate(quotients):
        value = f"(1 / 0.0) * {quotient[:-3] or 1}1" if "inf" in quotient else quotient
        text = text.replace(f"q_{index},", f"{value},")
    checked, _ = converted(enum_context(tmp_path), HEAD + text)
    assert isinstance(checked, str), checked
    found = failed(tmp_path, checked)
    assert found[UNSURE_QUOTIENT] == unsure
    assert found[WRONG] <= unsure and bool(found[WRONG]) is bool(unsure)


@pytest.mark.usefixtures("needs_cbmc", "needs_clang")
@pytest.mark.parametrize(("kind", "smallest"), [("float", "0x1p-126f"), ("double", "0x1p-1022")])
def test_the_check_fails_for_exactly_the_unsure_operands(tmp_path, kind, smallest):
    checked, _ = converted(enum_context(tmp_path), f"{HEAD}{kind} f({kind} x, {kind} y) {{ return x / y; }}")
    condition = checked.split(f', "{UNSURE_QUOTIENT}"')[0].rsplit("__CPROVER_assert(", 1)[1]
    unsure = f"x != 0 && x > -{smallest} && x < {smallest} && y != 0 && y > -0.5 && y < 0.5"
    as_written = condition.replace(DIVIDEND, "x").replace(DIVISOR, "y")
    (tmp_path / "unit.c").write_text(f"int main(void) {{ {kind} x, y; __CPROVER_assert({as_written} == !({unsure}), \"same\"); }}\n")
    done = run_in(tmp_path, [str(find_cbmc()), "unit.c"])
    assert "same: SUCCESS" in done.stdout, done.stdout[-800:]


@pytest.mark.usefixtures("needs_clang")
@pytest.mark.parametrize("text", CHECKED)
def test_a_quotient_that_cbmc_may_round_wrongly_is_checked(tmp_path, text):
    result, _ = converted(enum_context(tmp_path), HEAD + text)
    assert isinstance(result, str) and result.count(UNSURE_QUOTIENT) == CHECKED[text], result
    assert result.count("\n") == (HEAD + text).count("\n"), result


@pytest.mark.usefixtures("needs_clang")
@pytest.mark.parametrize("text", UNCHECKED)
def test_a_quotient_that_is_right_whatever_the_values_is_not_checked(tmp_path, text):
    result, _ = converted(enum_context(tmp_path), HEAD + text)
    assert isinstance(result, str) and UNSURE_QUOTIENT not in result, result


@pytest.mark.usefixtures("needs_clang")
@pytest.mark.parametrize("text", REFUSED)
def test_a_division_in_place_with_an_effect_is_refused(tmp_path, text):
    problem, _ = converted(enum_context(tmp_path), HEAD + text)
    assert is_refused_at(problem, 1, REFUSED[text]), problem


@pytest.mark.usefixtures("needs_clang")
def test_the_check_reads_the_target_as_the_division_does(tmp_path):
    text = "enum e { A, B }; struct s { float row[2][2]; }; void f(float *p, enum e at, float y) { p[at - B] /= y; }"
    result, _ = converted(enum_context(tmp_path), HEAD + text)
    target, _, divided = result.partition(DIVIDEND)
    assert f"(*({{ &p[({{ __auto_type {STORED_AT} = (((unsigned int)(at)) - B); " in target, result
    assert divided.count("(*({ &p[((unsigned int)(at)) - B]; }))") == 1, result


@pytest.mark.usefixtures("needs_clang")
def test_a_name_outside_ascii_is_kept(tmp_path):
    result, _ = converted(enum_context(tmp_path), f"{HEAD}float f(float größe, float y) {{ größe /= y; return größe; }}")
    assert f"{DIVIDEND} = ({copied('größe')})" in result


@pytest.mark.usefixtures("needs_cbmc", "needs_layout_tools")
def test_the_bounded_gate_does_not_pass_a_quotient_that_cbmc_rounds_wrongly(tmp_path, monkeypatch):
    source = tally_source(PART.format(part=SUBNORMAL_PART, quotient=QUOTIENT_OF_THE_BUILD), CALL)
    refused = run_cbmc(layout_project(tmp_path / "refused", source=source))
    assert refused.outcome is Outcome.INCONCLUSIVE and f"{SOURCE_FILE}:7" in refused.summary, refused.summary
    assert UNSURE_QUOTIENT in refused.summary and refused.failures == [] and len(refused.details["cbmc_limits"]) == 1
    without_the_operand_conversions(monkeypatch)
    assert run_cbmc(layout_project(tmp_path / "as-written", source=source)).outcome is Outcome.PASS


@pytest.mark.usefixtures("needs_cbmc", "needs_layout_tools")
def test_a_quotient_of_the_harness_is_a_problem_of_an_approved_file(tmp_path):
    part = PART.format(part=SUBNORMAL_PART, quotient=QUOTIENT_OF_THE_BUILD)
    harness = HARNESS.replace("int main(void)", f"{part}int main(void)").replace("assert(total", "assert(w_part(0) >= 0 && total")
    result = run_cbmc(layout_project(tmp_path, source=tally_source(""), harness=harness))
    assert result.outcome is Outcome.INCONCLUSIVE and result.details[APPROVED_FILE_PROBLEMS] == result.details["cbmc_limits"], result.summary
    assert len(result.details["cbmc_limits"]) == 1 and HARNESS_FILE in result.details["cbmc_limits"][0]


@pytest.mark.usefixtures("needs_cbmc", "needs_layout_tools")
def test_a_quotient_of_normal_numbers_passes_and_a_wrong_one_is_a_counterexample(tmp_path):
    honest = tally_source(PART.format(part=NORMAL_PART, quotient="0x1p90"), CALL)
    assert run_cbmc(layout_project(tmp_path / "honest", source=honest)).outcome is Outcome.PASS
    harness = HARNESS.replace("assert(total <= 4u * 255u);", "assert(total <= 4u * 254u);")
    source = tally_source(PART.format(part=SUBNORMAL_PART, quotient=QUOTIENT_OF_THE_BUILD), CALL)
    wrong = run_cbmc(layout_project(tmp_path / "wrong", source=source, harness=harness))
    assert wrong.outcome is Outcome.FAIL and UNSURE_QUOTIENT in wrong.summary
    assert all(failure.description != UNSURE_QUOTIENT for failure in wrong.failures)
