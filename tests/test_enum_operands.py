from __future__ import annotations

import pytest
from enum_operand_support import Form, converted, enum_context, refuted_forms, same_value_program

from leanc.backends.cbmc import enum_conversions as conversions_module
from leanc.backends.cbmc.enum_conversions import ENUM_RULE_ID, MEANING_CHANGED, SHORT_ENUMS_PROBLEM, SIGN_STILL_READ
from leanc.backends.cbmc.execution import ToolProblem
from leanc.foundation.status import Outcome
from leanc.rules.enum_operands import EnumRewrite, uses_enum_type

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
    Form("r.k - 1 < 0", False), Form("(long)r.k", False), Form("(r.k += 3, r.k + 0L)", False), Form("((r.k) &= 2L, r.k)", False), Form("(r.w += 1L, r.w + 0L)", False),
    Form("(a |= 4, a == 4)", False),
    Form("s < 0", False), Form("s - 1L", False), Form("s / 2", False), Form("(s >>= 1, s)", False), Form("H0 - 1 < 0", False),
]
RESIDUAL_SIGN_READS = {
    "typeof an operand": "int f(enum u a) { __typeof__(a - 1) d = a - 1; return d < 0; }",
    "size of a variable-length array": "int f(enum u a) { int v[a + 1L]; return sizeof v > 8; }",
    "built-in function with an operand of its own type": "int f(enum u a) { int out; return __builtin_add_overflow(a, -1, &out); }",
    "type selection": "int f(enum u a) { return _Generic(a - 1, unsigned: 1, int: 2); }",
    "function no other code calls": "static int f(enum u a) { __typeof__(a - 1) d = a - 1; return d < 0; }",
    "C99 inline function": "inline int f(enum u a) { __typeof__(a - 1) d = a - 1; return d < 0; } int g(enum u a) { return f(a); }",
}
NO_ENUM_TYPE = {
    "no enumeration": 'const char *enumerate(void) { return "an enumeration"; }',
    "constants only": "enum { SIZE = 4, NEXT = SIZE + 1 };\nint f(int a) { return a - SIZE; }",
    "tag nobody uses": '# 3 "/usr/include/x.h" 3 4\nenum tag\n  {\n    X =\n# 4 "/usr/include/x.h" 3 4\n        1,\n    Y\n  };\nint f(int a) { return a - X; }',
}
ENUM_TYPE = {
    "object of the definition": "enum { A, B } x;",
    "later use of the tag": "enum u { A, B };\nint f(enum u x) { return x; }",
    "typedef": "typedef enum { A, B } u;",
    "operand of sizeof": "int f(void) { return sizeof(enum { A }); }",
    "definition opened in a string": 'const char *s = "enum {"; int f(enum u x) { return x; }; const char *t = "};";',
}


def _problem(tmp_path, text: str, flags: tuple[str, ...] = ()) -> str:
    problem, _ = converted(enum_context(tmp_path, flags), text)
    assert isinstance(problem, ToolProblem), problem
    assert problem.outcome is Outcome.ERROR and [item.rule_id for item in problem.diagnostics] == [ENUM_RULE_ID]
    return problem.summary


def test_cbmc_computes_with_converted_enum_operands_as_with_their_integer_types(tmp_path):
    text = same_value_program(FORMS)
    result, runs = converted(enum_context(tmp_path), text)
    assert isinstance(result, str), result.summary
    assert len(runs) == 4
    assert {FORMS[index].expression for index in refuted_forms(tmp_path, result)} == set()
    wrong = {FORMS[index].expression for index in refuted_forms(tmp_path, text)}
    assert wrong == {form.expression for form in FORMS if form.wrong_as_written}


@pytest.mark.parametrize("text", NO_ENUM_TYPE.values(), ids=NO_ENUM_TYPE.keys())
def test_a_text_without_enum_types_is_recognised(text):
    assert not uses_enum_type(text)


@pytest.mark.parametrize("text", ENUM_TYPE.values(), ids=ENUM_TYPE.keys())
def test_a_text_with_an_enum_type_is_recognised(text):
    assert uses_enum_type(text)


@pytest.mark.parametrize("function", RESIDUAL_SIGN_READS.values(), ids=RESIDUAL_SIGN_READS.keys())
def test_code_that_still_reads_the_sign_of_an_enum_type_is_an_error(tmp_path, function):
    assert SIGN_STILL_READ in _problem(tmp_path, f"enum u {{ A, B }};\n{function}\n")


def test_an_enum_type_wider_than_int_is_an_error(tmp_path):
    summary = _problem(tmp_path, "enum u { A, B = 0x100000000 };\nint f(enum u a) { return a == B; }\n")
    assert "the enum u has an enumerator that fits neither int nor unsigned int" in summary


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


def test_a_sign_reading_assignment_to_a_bit_field_as_wide_as_int_is_an_error(tmp_path):
    text = "enum u { A };\nstruct s { enum u k : 32; };\nvoid f(struct s *p) { p->k /= 2; }\n"
    assert "address of bit-field requested" in _problem(tmp_path, text)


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
    assert result == text.replace(exchange, f"((unsigned int)({exchange}))")


def test_offsets_count_bytes(tmp_path):
    text = 'enum u { A, B };\nconst char *s = "日本";\nint f(enum u a) { const char *t = "é"; return (a - 1 > 0) + (t == s); }\n'
    result, _ = converted(enum_context(tmp_path), text)
    assert result == text.replace("(a - 1", "(((unsigned int)(a)) - 1")
