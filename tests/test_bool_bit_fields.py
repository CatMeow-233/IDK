from __future__ import annotations

import pytest
from enum_operand_support import converted, enum_context, refuted_forms

from leanc.backends.cbmc.execution import ToolProblem
from leanc.foundation.status import Outcome
from leanc.rules.bit_field_operands import TRUNCATED

pytestmark = pytest.mark.usefixtures("needs_cbmc")

TYPES = """
typedef _Bool flag;
enum { ONE_BIT = 1 };
struct bits { _Bool a : 1; unsigned n; flag b : ONE_BIT; };
struct nest { struct bits in; _Bool c : 1; };
unsigned nondet_uint(void);
struct bits filed = {4, 4, .b = 6};
"""
INITIALISED = {
    "struct bits s = {x}; s.a": "x != 0",
    "struct bits s = {x & 6u}; s.a": "(x & 6u) != 0",
    "struct bits s = {p}; s.a": "1",
    "struct bits s = {.b = x}; s.b": "x != 0",
    "struct bits s = {0.5}; s.a": "1",
    "struct bits s = ((struct bits){x, x, 2}); s.a + s.b": "(x != 0) + 1",
    "struct nest s = {{x, 1, 2}, 4}; s.in.a + s.in.b + s.c": "(x != 0) + 2",
    "struct bits s[2] = {{2}, {x}}; s[0].a + s[1].a": "1 + (x != 0)",
    "struct bits s[3] = {{4}}; s[0].a + s[1].a": "1",
    "static struct bits s[4] = {[1] = {4}}; s[1].a": "1",
    "struct { struct bits in[2]; } s = {{{.b = p}}}; s.in[0].b": "1",
    "struct bits s = filed; s.a + s.b": "2",
}
RIGHT_FOR_AN_UNKNOWN_INTEGER = {0, 1, 3}
COMPUTED_AS_IN_THE_BUILD = {
    "struct bits s = {x > 3}; s.a": "x > 3",
    "struct bits s = {0}; s.a = x; s.a": "x != 0",
    "struct bits s = {0}; s.a = p; s.a": "1",
    "struct bits s = {0}; s.a |= x == 3; s.a": "x == 3",
    "struct bits s = {0}; s.a |= (flag)x; s.a": "x != 0",
    "struct bits s = {1}; s.a |= !x; s.a": "1",
    "struct bits s = {1}; s.b ^= s.a; s.b": "1",
    "struct bits s = {1}; s.a ^= 1; s.a": "0",
    "struct bits s = {1}; s.a &= x; s.a": "x & 1",
    "struct bits s = {0}; s.a -= x > 3; s.a": "x > 3",
    "struct bits s = {1}; s.a *= x > 3; s.a": "x > 3",
    "struct bits s = {1}; s.a >>= x & 3; s.a": "(x & 3) == 0",
    "_Bool s = 0; s |= x; s": "x != 0",
}
CUT_TO_ONE_BIT = [
    "s.a |= x", "s.a |= x & 4", "s.b += 1", "s.a <<= 1", "s.a ^= 3", "s.a -= x", "s.a *= x", "s.a *= 0.5", "s.a /= 2.0", "((s.a)) |= x",
    "(__extension__ s.a) |= x", "__builtin_choose_expr(1, s.a, 0) |= x",
]
NOT_SHOWN_BY_THE_TREE = {
    "(void)sizeof(struct late { _Bool d : 1; }); struct late h; h.d = 1; h.d |= x;": "does not show the bit-fields of `struct late { _Bool d : 1; }`",
    "struct bits s = {1}; _Generic(x, unsigned: s.a) |= x;": "does not show every use of the bit-field name a",
}
NO_BIT_FIELD = "_Bool v = 0, w[2] = {0}, *p = &v; struct { _Bool m; union { _Bool n; }; } r = {0}; v |= x; (w[1]) |= x; *p += x; r.m |= x; r.n |= x;"

CONVERTED_FILED = "{((_Bool)(4)), 4, .b = ((_Bool)(6))}"


def _program(forms: dict[str, str]) -> str:
    checks = "".join(
        f'{{ long long got = ({{ {form}; }}); __CPROVER_assert(got == ({value}), "form {index}"); }}\n'
        for index, (form, value) in enumerate(forms.items())
    )
    return f"{TYPES}int main(void)\n{{\nunsigned x = nondet_uint();\nunsigned *p = &x;\n{checks}return 0;\n}}\n"


def test_cbmc_stores_the_truth_of_a_value_that_initialises_a_bool_bit_field(tmp_path):
    text = _program(INITIALISED)
    result, runs = converted(enum_context(tmp_path), text)
    assert isinstance(result, str), result.summary
    assert len(runs) == 3
    assert refuted_forms(tmp_path, text) == set(range(len(INITIALISED))) - RIGHT_FOR_AN_UNKNOWN_INTEGER
    assert refuted_forms(tmp_path, result) == set()


def test_other_stores_in_a_bool_bit_field_are_computed_as_in_the_build(tmp_path):
    text = _program(COMPUTED_AS_IN_THE_BUILD)
    result, _ = converted(enum_context(tmp_path), text)
    assert isinstance(result, str), result.summary
    assert refuted_forms(tmp_path, result) == set()


@pytest.mark.parametrize("statement", CUT_TO_ONE_BIT)
def test_an_in_place_operator_whose_value_cbmc_truncates_is_an_error(tmp_path, statement):
    result, _ = converted(enum_context(tmp_path), f"{TYPES}void f(unsigned x) {{ struct bits s = {{1}}; {statement}; }}\n")
    assert isinstance(result, ToolProblem) and result.outcome is Outcome.ERROR
    assert TRUNCATED.format(code=statement) in result.summary


@pytest.mark.parametrize("statements", NOT_SHOWN_BY_THE_TREE)
def test_an_in_place_operator_the_syntax_tree_does_not_show_is_an_error(tmp_path, statements):
    result, _ = converted(enum_context(tmp_path), f"{TYPES}void f(unsigned x) {{ {statements} }}\n")
    assert isinstance(result, ToolProblem) and NOT_SHOWN_BY_THE_TREE[statements] in result.summary


@pytest.mark.parametrize("size", ["((struct bits){x}).a + 1", "({ struct bits s = {4}; s.a; }) + 1"])
def test_a_value_the_syntax_tree_does_not_show_is_an_error(tmp_path, size):
    result, _ = converted(enum_context(tmp_path), f"{TYPES}int f(unsigned x) {{ int v[{size}]; return sizeof v; }}\n")
    assert isinstance(result, ToolProblem) and "an array size holds a compound literal" in result.summary
    allowed = f"{TYPES}int f(int x) {{ __typeof__(({{ int v[2] = {{x}}; v[0]; }})) *p = &x; return *p; }}\n"
    assert converted(enum_context(tmp_path / "allowed"), allowed)[0] == allowed.replace("{4, 4, .b = 6}", CONVERTED_FILED)


def test_an_in_place_operator_on_another_bool_is_left_alone(tmp_path):
    text = f"{TYPES}void f(unsigned x) {{ {NO_BIT_FIELD} }}\n"
    result, _ = converted(enum_context(tmp_path), text)
    assert isinstance(result, str), result.summary


def test_a_bool_bit_field_does_not_need_the_size_of_an_enum(tmp_path):
    text = "struct bits { _Bool a : 1; };\nstruct bits s = {4};\n"
    result, _ = converted(enum_context(tmp_path, ("-fshort-enums",)), text)
    assert result == text.replace("{4}", "{((_Bool)(4))}")
