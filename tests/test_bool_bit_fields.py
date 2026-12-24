from __future__ import annotations

import time

import pytest
from enum_operand_support import converted, enum_context, refuted_forms

from leanc.backends.cbmc.execution import ToolProblem
from leanc.backends.cbmc.operand_conversions import may_compute_differently
from leanc.foundation.status import Outcome
from leanc.rules.bit_field_operands import DEFINED_IN_AN_EXPRESSION, TRUNCATED
from leanc.rules.enum_operands import CODE_IN_AN_ARRAY_SIZE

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
    "struct bits s[4] = {[1] = {2}}; s[1].a": "1",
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
    "s.a |= x;", "s.a |= x & 4;", "s.b += 1;", "s.a <<= 1;", "s.a ^= 3;", "s.a -= x;", "s.a *= x;", "s.a *= 0.5;", "s.a /= 2.0;",
    "((s.a)) |= x;", "(__extension__ s.a) |= x;", "__builtin_choose_expr(1, s.a, 0) |= x;", "_Generic(x, unsigned: s.a) |= x;",
]
A_LATE_TYPE = "(void)sizeof(struct late { _Bool d : 1; }); struct late h; h.d = 1; h.d |= x;"
OTHER_BOOLS = "_Bool v = 0, w[2] = {0}, *p = &v; struct { _Bool m; union { _Bool n; }; } r = {0}; v |= x; (w[1]) |= x; *p += x; r.m |= x; r.n |= x;"
MAY_HOLD_A_BOOL_BIT_FIELD = (
    "struct s { _Bool a : 1; };",
    "typedef _Bool flag;\nstruct s { int n; struct { int m; } in;\n# 4 \"x.h\"\n flag a:WIDTH; };",
    "struct s { __typeof__((X ? (_Bool)1 : 2)) n, : 0; };",
    "extern _Bool b;\nstruct s { int n; __typeof__(b) a : 1; };",
    "_Bool typedef flag;\nstruct s { flag a : 1; };",
    "struct r { _Bool x; };\ntypedef __typeof__(((struct r *)0)->x) flag;\nstruct s { flag a : 1; };",
    "typedef __typeof__(__builtin_add_overflow(1, 2, (int *)0)) flag;\nstruct s { flag a : 1; };",
    'struct s { _Bool __attribute__((deprecated("why; or not?"))) a : 1; };',
    "struct s <% _Bool a : 1; %>;",
    "struct s { _Bool : 1, a : 1; };",
    "struct s { _Bool (a) : 1; };",
    "struct s { unsigned n : 1, m : 1; _Bool a : 1; };",
    "struct s { _Bool a : sizeof(struct { char c; }) ? 1 : 2; };",
    "int f(int c) { switch (c) { default: { struct s { _Bool a : 1; } x = {c}; return c ? x.a : 0; } } }",
    "int case$ = 1;\nstruct s { _Bool a : 1; };",
    'const char *w = "why??";\nstruct s { _Bool a : 1; };',
    "#pragma omp parallel default(none)\nstruct s { _Bool a : 1; };",
    "char q = '?;\nstruct s { _Bool a : 1; };",
    "int x = 'a; struct s { _Bool a : 1; }; int y = 'b; int z = 'c;",
    '__attribute__((annotate(R"(a" ? "b)"))) int x;\nstruct s { _Bool a : 1; };',
    'struct s { _Bool __attribute__((annotate(R"(a" ? "b)"))) a : 1; };',
    "struct s { _Bool case\\U000000e9 : 1; };",
    "struct s { _Bool default\\U000000e9 : 1; };",
)
NO_BIT_FIELD = (
    "struct s { _Bool a; };",
    "_Bool a, b;\nint f(void) { if (a) goto out; b = a ?: b;\nout: return b ? sizeof(\":\") : ':'; }",
    "_Bool f(int c) { switch (c) { case 1 ... 3: return 1; case'a': c = 2; default: ; } return 0; }",
    "int f(_Bool a, int b) { switch (b) { case 1: return a; default: b = 2; } return a ? b : -b; }",
)

CONVERTED_FILED = "{((_Bool)(4)), 4, .b = ((_Bool)(6))}"
MANY = 100_000
SECONDS_FOR_ONE_TEXT = 5.0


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
    result, _ = converted(enum_context(tmp_path), f"{TYPES}void f(unsigned x) {{ struct bits s = {{1}}; {statement} }}\n")
    assert isinstance(result, ToolProblem) and result.outcome is Outcome.ERROR
    assert TRUNCATED.format(code=statement.removesuffix(";")) in result.summary


def test_a_bool_bit_field_of_a_type_the_syntax_tree_does_not_show_is_an_error(tmp_path):
    result, _ = converted(enum_context(tmp_path), f"{TYPES}void f(unsigned x) {{ {A_LATE_TYPE} }}\n")
    assert isinstance(result, ToolProblem) and DEFINED_IN_AN_EXPRESSION.format(code="struct late { _Bool d : 1; }") in result.summary


@pytest.mark.parametrize("size", ["((struct bits){x}).a + 1", "({ struct bits s = {4}; s.a; }) + 1"])
def test_a_value_the_syntax_tree_does_not_show_is_an_error(tmp_path, size):
    result, _ = converted(enum_context(tmp_path), f"{TYPES}int f(unsigned x) {{ int v[{size}]; return sizeof v; }}\n")
    assert isinstance(result, ToolProblem) and CODE_IN_AN_ARRAY_SIZE in result.summary
    allowed = f"{TYPES}int f(int x) {{ __typeof__(({{ int v[2] = {{x}}; v[0]; }})) *p = &x; return *p; }}\n"
    assert converted(enum_context(tmp_path / "allowed"), allowed)[0] == allowed.replace("{4, 4, .b = 6}", CONVERTED_FILED)


def test_an_in_place_operator_on_another_bool_is_left_alone(tmp_path):
    text = f"{TYPES}void f(unsigned x) {{ {OTHER_BOOLS} }}\n"
    result, _ = converted(enum_context(tmp_path), text)
    assert isinstance(result, str), result.summary


@pytest.mark.parametrize("text", MAY_HOLD_A_BOOL_BIT_FIELD)
def test_a_text_that_may_hold_a_bool_bit_field_is_read_by_clang(text):
    assert may_compute_differently(text)


@pytest.mark.parametrize("text", NO_BIT_FIELD)
def test_a_text_without_a_bit_field_is_not(text):
    assert not may_compute_differently(text)


@pytest.mark.parametrize("unit", ['"typedef" ', "; const x ", "; case "])
def test_a_text_is_searched_in_linear_time(unit):
    started = time.process_time()
    assert not may_compute_differently("_Bool f(void);\n" + unit * MANY)
    assert time.process_time() - started < SECONDS_FOR_ONE_TEXT


def test_a_bool_bit_field_does_not_need_the_size_of_an_enum(tmp_path):
    text = "struct bits { _Bool a : 1; };\nstruct bits s = {4};\n"
    result, _ = converted(enum_context(tmp_path, ("-fshort-enums",)), text)
    assert result == text.replace("{4}", "{((_Bool)(4))}")
