from __future__ import annotations

import pytest
from check_agreement_support import checked_text
from enum_operand_support import is_refused_at

from leanc.backends.cbmc.execution import ToolProblem
from leanc.rules.inserted_checks import BEYOND_THE_FLOAT, CHECKED_VALUE, NOT_A_NUMBER, ZERO_DIVISOR
from leanc.rules.missing_checks import COMPUTED_OFFSET, MULTIPLIED_IN_PLACE, NARROWED_IN_PLACE

pytestmark = pytest.mark.usefixtures("needs_clang")

DECLARATIONS = "enum { FEW = 4 }; struct box { int head; int cell[FEW]; }; void take(int a);\n"
FUNCTION = "int f(unsigned u, unsigned char c, int a, double x, float y, char *p) {{ {code} return 0; }}\n"
HELD = "({{ {type} " + CHECKED_VALUE + " = ({value}); " + CHECKED_VALUE + "; }})"
NEGATIONS = {
    "u = -u;": "u = ((unsigned int)0 -u);", "u = - (u + 1);": "u = ((unsigned int)0 - (u + 1));", "u = -8u;": "u = ((unsigned int)0 -8u);",
    "u = -sizeof(int);": "u = ((unsigned long)0 -sizeof(int));", "u = - -u;": "u = ((unsigned int)0 - ((unsigned int)0 -u));",
    "a = -c;": "a = -c;", "a = -a;": "a = -a;", "static unsigned s = -1u;": "static unsigned s = -1u;", "switch (a) { case -1u: break; }": "switch (a) { case -1u: break; }",
}
DROPPED = {
    "__builtin_prefetch(p + a);": f"__builtin_prefetch({HELD.format(type='const void *', value='p + a')});",
    "a = __builtin_expect(a, 7 / a);": f"a = __builtin_expect(a, {HELD.format(type='long', value='7 / a')});",
    "switch (7 / a) { default: a = 1; }": f"switch ({HELD.format(type='int', value='7 / a')}) {{ default: a = 1; }}",
    "switch (7u / u) { default: switch (a) { case 1: a = 1; } }": f"switch ({HELD.format(type='unsigned int', value='7u / u')}) {{ default: switch (a) {{ case 1: a = 1; }} }}",
    "__builtin_prefetch(p);": None, "__builtin_prefetch(p, 0, 3);": None, "a = __builtin_expect(a != 0, 1);": None, "switch (a) { default: a = 1; }": None,
    "switch (7 / a) { case 1: a = 1; }": None, "a = __builtin_expect(!!(a), 0);": None,
}
RETURNED = {
    "return (void)(7 / a);": "return ({ (void)(7 / a); });", "return a ? (void)p[a] : (void)0;": "return ({ a ? (void)p[a] : (void)0; });",
    "return (void)(take(a), 7 / a);": "return ({ (void)(take(a), 7 / a); });",
    "return (void)a;": None, "return (void)0;": None, "return take(7 / a);": None, "return (void)take(a);": None, "return;": None,
}
NO_ZERO_TO_FIND = ["x = x / 2.0;", "x = x / a;", "x /= 4;", "a = a / 3;", "x = x / (1 + 1.5);", "static double s = 1 / 3.0;"]
MAY_DIVIDE_BY_ZERO = {"x = x / y;": "double", "y = y / -y;": "float", "x /= x - 1;": "double", "y /= y;": "float", "x = 1 / 0.0;": "double"}
MAY_DIVIDE_BY_ZERO |= {"x = 1.0 / ((void)0, x);": "double", "x = 1.0 / ({ (void)0; x; });": "double"}
NO_NAN_TO_FIND = ["x = x * 2.0;", "x = 0.5 * x;", "x = x * a;", "x *= 100.0;", "a = a * a;", "static double s = 2.0 * 3.0;"]
FITS_FLOAT = ["y = 1.5;", "y = (float)2e30;", "x = y;", "y = a;", "y += y;", "static float s = 0.1;"]
REFUSED = {
    "x *= y;": ("nan", MULTIPLIED_IN_PLACE.format(code="x *= y")),
    "y += x;": ("float-overflow", NARROWED_IN_PLACE.format(code="y += x")),
    "u = __builtin_offsetof(struct box, cell[u - 1]);": ("unsigned-overflow", COMPUTED_OFFSET.format(code="__builtin_offsetof(struct box, cell[u - 1])")),
}


def _unit(code: str) -> str:
    return DECLARATIONS + FUNCTION.format(code=code)


@pytest.mark.parametrize("code", NEGATIONS)
def test_an_unsigned_negation_becomes_a_subtraction_only_if_the_spec_asks_for_its_check(tmp_path, code):
    assert checked_text(tmp_path / "asked", _unit(code), ["unsigned-overflow"]).text == _unit(NEGATIONS[code])
    assert checked_text(tmp_path / "not-asked", _unit(code), []).text == _unit(code)


@pytest.mark.parametrize("code", DROPPED)
def test_an_operand_that_cbmc_drops_is_evaluated_first(tmp_path, code):
    assert checked_text(tmp_path, _unit(code), []).text == _unit(DROPPED[code] or code)


@pytest.mark.parametrize("code", RETURNED)
def test_a_value_that_a_void_function_returns_is_evaluated_first(tmp_path, code):
    text = f"{DECLARATIONS}void f(int a, char *p) {{ @ }}\n"
    assert checked_text(tmp_path, text.replace("@", code), []).text == text.replace("@", RETURNED[code] or code)


@pytest.mark.parametrize("code", [*NO_ZERO_TO_FIND, *MAY_DIVIDE_BY_ZERO])
def test_a_floating_divisor_is_compared_with_both_zeros(tmp_path, code):
    text = checked_text(tmp_path, _unit(code), []).text
    expected = f'({{ {MAY_DIVIDE_BY_ZERO.get(code)} {CHECKED_VALUE} = ('
    assert (expected in text and f'__CPROVER_assert({CHECKED_VALUE} != 0, "{ZERO_DIVISOR}")' in text) if code in MAY_DIVIDE_BY_ZERO else text == _unit(code)


@pytest.mark.parametrize("code, check", [*((code, "nan") for code in NO_NAN_TO_FIND), *((code, "float-overflow") for code in FITS_FLOAT)])
def test_an_operation_that_cannot_fail_gets_no_check(tmp_path, code, check):
    assert checked_text(tmp_path, _unit(code), [check]).text == _unit(code)


def test_the_optional_checks_are_left_out_of_the_text_of_the_inductive_gate(tmp_path):
    code = "y = (float)(x * (x + 1)); u = -u; x = 1 / x;"
    read = checked_text(tmp_path, _unit(code), ["nan", "float-overflow", "unsigned-overflow"])
    assert all(found in read.text for found in (NOT_A_NUMBER, BEYOND_THE_FLOAT, ZERO_DIVISOR))
    assert ZERO_DIVISOR in read.mandatory_checks_beside(read.member_arrays)
    assert not any(found in read.mandatory_checks_beside(read.member_arrays) for found in (NOT_A_NUMBER, BEYOND_THE_FLOAT))


@pytest.mark.parametrize("code", ["x = 1 / x;", "x = x * y;", "a = p == q;", "a = e.truth;", "a = r->mode;", "again: if (a--) goto again;"])
def test_the_names_of_inserted_code_are_reserved_where_code_is_inserted(tmp_path, code):
    declared = "union { char c; _Bool truth; } e; struct room { enum mode { OFF, ON } mode; } *r; void *q;"
    used, unused = _unit(f"{declared} int lean_c_own; {code}"), _unit(f"{declared} int lean_c_own, my_lean_c_own; a = 7;")
    problem = checked_text(tmp_path / "used", used, ["nan", "enum-range"]).text
    assert isinstance(problem, ToolProblem) and "the text holds the name lean_c_own, which" in problem.summary
    free = used.replace("lean_c_own", "my_lean_c_own")
    assert checked_text(tmp_path / "free", free, ["nan", "enum-range"]).text != free
    assert checked_text(tmp_path / "unused", unused, ["nan", "enum-range"]).text == unused


@pytest.mark.parametrize("code", REFUSED)
def test_what_cannot_be_checked_in_place_is_refused_only_if_the_spec_asks_for_the_check(tmp_path, code):
    check, why = REFUSED[code]
    problem = checked_text(tmp_path / "asked", f'# 1 "src/impl.c"\n{_unit(code)}', [check]).text
    assert isinstance(problem, ToolProblem) and is_refused_at(problem, 2, why), problem
    assert isinstance(checked_text(tmp_path / "not-asked", _unit(code), []).text, str)
