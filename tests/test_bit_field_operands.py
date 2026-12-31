from __future__ import annotations

import subprocess
from dataclasses import dataclass

import pytest
from enum_operand_support import TOOL_TIMEOUT_S, converted, enum_context, refuted_forms
from union_support import leave_unions_as_written

from leanc.backends.cbmc import operand_conversions as conversions_module
from leanc.backends.cbmc.execution import ToolProblem
from leanc.backends.cbmc.operand_conversions import MEANING_CHANGED, OPERAND_RULE_ID
from leanc.foundation.status import Outcome
from leanc.rules.bit_field_operands import COMPUTED_OTHERWISE, DEFINED_IN_AN_EXPRESSION, NOT_SHOWN
from leanc.rules.clang_tree import shortened
from leanc.toolchain.tools import find_clang

pytestmark = pytest.mark.usefixtures("needs_cbmc")

FIELDS = """struct fields {
    unsigned low : 3, same : 3; unsigned full : 32; unsigned long far : 5; unsigned long half : 32; long below : 7; long wide : 40;
    unsigned char byte : 3; int sign : 4; unsigned count : 30, most : 31; enum { E0, E1 } kind : 2;
};
"""
INPUTS = "unsigned x = nondet_uint(); int i = (int)nondet_uint(); struct fields r = {0}, *p = &r; (void)p; (void)i;"
NATIVE_START = """#include <stdio.h>
static unsigned next;
static unsigned nondet_uint(void) { return next++ * 0x9e3779b1u + (next & 1 ? 0xfffffff0u : 0); }
#define __CPROVER_assert(holds, text) (void)((holds) || printf("%s\\n", text))
"""
MODEL_START = "unsigned nondet_uint(void);\n"
NATIVE_ROUNDS = 500
LOW, SIGN = "(int)(x & 7)", "((int)(x << 28) >> 28)"


@dataclass(frozen=True)
class Form:
    expression: str
    meaning: str
    wrong_as_written: bool = True


FORMS = [
    Form("(r.low = x) - 3 < 0", f"{LOW} - 3 < 0"), Form("-(p->low = x) < 0", f"-{LOW} < 0"), Form("~(r.low = x)", f"~{LOW}"),
    Form("(r.low = x) > -1", f"{LOW} > -1"), Form("((r.low = x) << 30) / 2", f"({LOW} << 30) / 2"),
    Form("(r.low += 2) - 5 < 0", "2 - 5 < 0"), Form("(r.low |= x) - 5 < 0", f"{LOW} - 5 < 0"), Form("(++r.low) - 5 < 0", "1 - 5 < 0"),
    Form("(--r.low) - 9 < 0", "7 - 9 < 0"), Form("(0, r.low = x) - 3 < 0", f"{LOW} - 3 < 0"),
    Form("(x & 1 ? (r.low = x) : (r.same = x)) - 3 < 0", f"{LOW} - 3 < 0"), Form("((r.low = x) ?: 1) - 3 < 0", f"({LOW} ?: 1) - 3 < 0"),
    Form("(r.low = r.same = x) - 3 < 0", f"{LOW} - 3 < 0"), Form("__builtin_choose_expr(1, (r.low = x), 0) - 3 < 0", f"{LOW} - 3 < 0"),
    Form("(r.low = x, ({ r.low; }) - 3 < 0)", "(x & 7) - 3 < 0"), Form("(r.low = x, ({ 0, p->low; }) > -1)", "(x & 7) > -1"),
    Form("(r.far = x) - 3 < 0", "(int)(x & 31) - 3 < 0"), Form("sizeof((r.far = x) + 0)", "4"), Form("(r.half = x) - 5L < 0", "x - 5L < 0"),
    Form("(r.far = x) - 5L < 0", "(int)(x & 31) - 5L < 0"), Form("(r.far = x) - 5.5 < 0", "(int)(x & 31) - 5.5 < 0", False),
    Form("sizeof(-(r.half = x))", "4"), Form("(r.below = -1) - 7u > 0", "1"), Form("sizeof(-(r.below = 1))", "4"),
    Form("r.low = x, r.low - 3 < 0", f"{LOW} - 3 < 0", False), Form("(r.low = x, r.low++) - 3 < 0", "(x & 7) - 3 < 0", False),
    Form("(long)(r.low = x)", LOW, False), Form("(r.full = x) - 3 < 0", "0", False), Form("(r.byte = x) - 3 < 0", f"{LOW} - 3 < 0", False),
    Form("(r.sign = x) - 3 < 0", f"{SIGN} - 3 < 0", False), Form("(r.wide = i) - 3 < 0", "i - 3L < 0", False),
    Form("(r.low = x, r.low /= 3, r.low)", f"{LOW} / 3", False), Form("(r.low = x, r.low %= 5u, r.low)", f"{LOW} % 5", False),
    Form("(r.low = x, r.low += 200, r.low)", "x & 7", False), Form("(r.low = x, r.low -= x, r.low)", "0", False),
    Form("(r.low = x, r.low *= (unsigned char)x, r.low)", "x * x & 7", False), Form("(r.low = x, r.low <<= 2, r.low)", "x << 2 & 7", False),
    Form("(r.low = x, r.low >>= 1, r.low)", f"{LOW} >> 1", False), Form("(r.low = x, r.low /= -2L, r.low)", f"({LOW} / -2) & 7", False),
    Form("(r.far = x, r.far /= (unsigned char)3, r.far)", "(x & 31) / 3", False), Form("(r.half = x, r.half += i, r.half)", "x + i", False),
    Form("(r.half = x, r.half /= 7, r.half)", "x / 7", False), Form("(r.below = -9, r.below /= 2, r.below)", "-4", False),
    Form("(r.low = x, r.count = i, r.count -= r.low, r.count)", "(i & 0x3fffffff) - (int)(x & 7) & 0x3fffffff", False),
    Form("(r.count = x, r.count += 0x3fffffff, r.count)", "x + 0x3fffffff & 0x3fffffff", False), Form("(r.byte = x, r.byte /= -2, r.byte)", f"({LOW} / -2) & 7", False),
    Form("(r.sign = x, r.sign %= 3, r.sign)", f"{SIGN} % 3", False), Form("(r.wide = i, r.wide /= -2, r.wide)", "i / -2L", False),
    Form("(r.kind = E1, r.kind += 1, r.kind)", "2", False),
    Form("(r.low = x, r.low += i == 3, r.low)", "x + (i == 3) & 7", False), Form("(r.low = x, r.low -= !i, r.low)", "x - !i & 7", False),
    Form("(r.count = x, r.count *= i > 3, r.count)", "i > 3 ? x & 0x3fffffff : 0", False),
    Form("(r.low = x, r.low /= (i != 3) || i, r.low)", LOW, False), Form("(r.low = x, r.low *= 0.5, r.low)", f"{LOW} / 2"),
    Form("(r.byte = x, r.byte += 0.5f, r.byte)", LOW), Form("(r.full = x | 8, r.full -= 2.5, r.full)", "(x | 8) - 3"),
]
STORED_OTHERWISE = ["r.low /= i", "(r.low) /= i", "r.low %= i", "r.low /= -2", "r.far %= -2L", "r.half /= i", "r.below /= 2u", "r.half %= (signed char)200"]
OVERFLOWS_UNSEEN = ["r.kind *= 0.5", "r.low += i", "r.low -= i", "r.low *= i", "r.low <<= i", "r.low <<= 29", "r.low += (short)i", "r.most += 1", "r.most += i == 3", "r.most += r.low", "r.count += 0x40000000", "r.count *= 4", "r.far += (long)i", "r.half <<= 4", "r.half >>= i"]
NAMES_THE_TREE_HIDES = [
    "__typeof__((0, r.low)) t = 9; (void)t;", "__typeof__(x ? p->low : 0) t = 9; (void)t;",
    "char t[sizeof(__typeof__(({ r.kind; })))]; (void)t;", "char t[sizeof(+(r . far = 1))]; (void)t;",
]
MEMBER_PATHS = [
    "p->low", "( p->low)", "(((p->low) ))", "(p)->low", "((struct other *)0)->low", "q [ 1 ] . low", "(*p).low", "p->in[1].low", "(p->in + 1)->low",
]
OTHER_USES_OF_THE_NAME = [
    "(0, p->low)", "+p->low", "-(p->low)", "~p->low", "p->low + 0", "x ? p->low : 0", "({ p->low; })", "p->low = 1", "p->low++", "p->low <<= 1",
    "__real__ p->low", "__real__ (p)->low", "sizeof (p)->low", "(unsigned)p->low", "(unsigned)(p)->low", "__builtin_choose_expr(1, p->low, 0)",
    "same(p)->low", "p->in[p->low].wide[0]", "p->in[\"(\"[0] - '('].low",
]
OTHER_RECORDS = """struct other { struct { unsigned low, wide[4]; } in[2]; unsigned low; };
struct other *same(struct other *);
unsigned f(struct other *p, struct other *q, int x) { struct fields r; """
DEFINED_IN_AN_EXPRESSION_OR_A_PARAMETER = {
    "struct h { unsigned b : 3; }": "return (((struct h { unsigned b : 3; } *)p)->b = x) - 1 < 0;",
    "union <% unsigned b : 3; %>": "return ((union <% unsigned b : 3; %>){.b = x}.b) - 1 < 0;",
    "struct __attribute__((packed)) h { unsigned b : 3; }": "(void)sizeof(struct __attribute__((packed)) h { unsigned b : 3; }); struct h t; return (t.b = x) - 1 < 0;",
    "struct __attribute__((aligned(sizeof(struct { int a; })))) h { unsigned b : 3; }": (
        "return (((struct __attribute__((aligned(sizeof(struct { int a; })))) h { unsigned b : 3; } *)p)->b = x) - 1 < 0;"
    ),
    "struct { struct h { unsigned b : 3; } t; }": "int s[sizeof(struct { struct h { unsigned b : 3; } t; })]; (void)s;",
}
HIDDEN_BIT_FIELDS = [
    "struct s { unsigned : 2, a : 3; }", "struct s { int b; unsigned long a\n: sizeof(int); }", "struct s <% u32 a : 1 ? 2 : 3; %>",
    'struct s { __attribute__((annotate("?;{"))) unsigned a : 3; }', 'struct s { __attribute__((annotate("a ?? b"))) unsigned a : 3; }',
    "union u { u32 a:3, b:4; }", "struct s { __typeof__(1 ? 1u : 2u) a : 3; }",
]


def _program(start: str, forms: list[Form], rounds: int = 1) -> str:
    functions = "".join(
        f"static void form_{index}(void) {{ {INPUTS} long long seen = ({form.expression}); long long meant = ({form.meaning});\n"
        f'__CPROVER_assert(seen == meant, "form {index}"); }}\n'
        for index, form in enumerate(forms)
    )
    calls = " ".join(f"form_{index}();" for index in range(len(forms)))
    return f"{start}{FIELDS}{functions}int main(void) {{ for (int n = 0; n < {rounds}; n++) {{ {calls} }} return 0; }}\n"


def _built(tmp_path, text: str, *options: str) -> str:
    (tmp_path / "native.c").write_text(text, encoding="utf-8")
    argv = [str(find_clang()), "-std=gnu17", "-w", *options, "-o", "native", "native.c"]
    subprocess.run(argv, cwd=tmp_path, check=True, timeout=TOOL_TIMEOUT_S)
    ran = subprocess.run([str(tmp_path / "native")], capture_output=True, text=True, timeout=TOOL_TIMEOUT_S, check=False)
    return ran.stdout + ran.stderr


def _function(statements: str) -> str:
    return f"{MODEL_START}{FIELDS}int main(void) {{ {INPUTS} {statements} return 0; }}\n"


def _problem(tmp_path, text: str) -> str:
    problem, _ = converted(enum_context(tmp_path), text)
    assert isinstance(problem, ToolProblem), problem
    assert problem.outcome is Outcome.ERROR and [item.rule_id for item in problem.diagnostics] == [OPERAND_RULE_ID]
    return problem.summary


def test_the_stated_meaning_of_each_form_is_what_clang_computes(tmp_path):
    assert _built(tmp_path, _program(NATIVE_START, FORMS, NATIVE_ROUNDS)) == ""


def test_cbmc_computes_the_converted_forms_as_clang_does(tmp_path):
    text = _program(MODEL_START, FORMS)
    result, runs = converted(enum_context(tmp_path), text)
    assert isinstance(result, str), result.summary
    assert len(runs) == 4
    assert {FORMS[index].expression for index in refuted_forms(tmp_path, result)} == set()
    wrong = {FORMS[index].expression for index in refuted_forms(tmp_path, text)}
    assert wrong == {form.expression for form in FORMS if form.wrong_as_written}


@pytest.mark.parametrize("statement", STORED_OTHERWISE + OVERFLOWS_UNSEEN)
def test_an_in_place_operator_cbmc_computes_in_another_type_is_refused(tmp_path, statement):
    assert COMPUTED_OTHERWISE.format(code=statement) in _problem(tmp_path, _function(f"r.low = x; {statement};"))


def test_cbmc_stores_another_value_after_each_refused_operator_with_one_result(tmp_path):
    before = "r.low = r.far = r.byte = r.full = 5, r.half = -1, r.below = -5, i = -2"
    member = [statement.split()[0].strip("()") for statement in STORED_OTHERWISE]
    written_out = [f"{name} = {name} {statement.split()[1][:-1]} {statement.split('= ')[1]}" for name, statement in zip(member, STORED_OTHERWISE)]
    forms = [
        Form(f"({before}, {statement}, {name})", f"({before}, {same}, {name})")
        for name, statement, same in zip(member, STORED_OTHERWISE, written_out)
    ]
    assert _built(tmp_path, _program(NATIVE_START, forms)) == ""
    assert refuted_forms(tmp_path, _program(MODEL_START, forms)) == set(range(len(forms)))


def test_cbmc_misses_an_overflow_the_build_has(tmp_path):
    overflowing = "r.low = 7; r.low += 0x7fffffff;"
    assert "signed integer overflow" in _built(tmp_path, _function(overflowing).replace(MODEL_START, NATIVE_START), "-fsanitize=undefined")
    for statements, found in ((overflowing, False), (overflowing.replace("+= ", "= r.low + "), True)):
        (tmp_path / "model.i").write_text(_function(statements), encoding="utf-8")
        checked = subprocess.run(
            ["cbmc", "model.i", "--signed-overflow-check"], cwd=tmp_path, capture_output=True, text=True, timeout=TOOL_TIMEOUT_S, check=False
        )
        assert ("FAILED" in checked.stdout) is found, checked.stdout


@pytest.mark.parametrize("statements", NAMES_THE_TREE_HIDES)
def test_a_bit_field_where_the_syntax_tree_is_silent_is_refused(tmp_path, statements):
    name = next(name for name in ("low", "far", "kind") if name in statements)
    assert NOT_SHOWN.format(name=name) in _problem(tmp_path, _function(statements))


def _use_beside_a_bit_field(operand: str, word: str = "__typeof__") -> str:
    fields = FIELDS.replace(" enum { E0, E1 } kind : 2;", "")
    return f"{fields}{OTHER_RECORDS}(void)q; {word}({operand}) t = 0; r.low = x; return t + r.low; }}\n"


@pytest.mark.parametrize("operand", MEMBER_PATHS)
@pytest.mark.parametrize("word", ["typeof", "__typeof__ ", "__typeof"])
def test_typeof_of_a_plain_member_may_use_the_name_of_a_bit_field(tmp_path, operand, word):
    text = _use_beside_a_bit_field(operand, word)
    result, _ = converted(enum_context(tmp_path), text)
    assert result == text, result


@pytest.mark.parametrize("operand", ["r.low", "(r.low)", "p->low", "((p)->low)", "((struct fields *)0)->low", "p[1].low", "(*p).low"])
def test_clang_refuses_typeof_of_a_bit_field(tmp_path, operand):
    assert "failed with exit code 1" in _problem(tmp_path, _function(f"__typeof__({operand}) t; (void)sizeof t;"))


@pytest.mark.parametrize("operand", OTHER_USES_OF_THE_NAME)
def test_typeof_of_any_other_use_of_the_name_is_refused(tmp_path, operand):
    assert NOT_SHOWN.format(name="low") in _problem(tmp_path, _use_beside_a_bit_field(operand))


def test_a_bit_field_with_a_name_gcc_prints_in_escapes_is_found(tmp_path):
    text = (
        "struct s { unsigned \\U000000e9 : 3, low\\U000000e9 : 3; };\n"
        "int f(struct s *p, int x) { __typeof__((0, p->{})) end = x; end += 8; return end; }\n"
    )
    for name, shown in (("\\U000000e9", "\u00e9"), ("low\\U000000e9", "low\u00e9")):
        assert NOT_SHOWN.format(name=shown) in _problem(tmp_path, text.replace("{}", name))


def test_a_refusal_names_the_file_and_line_of_the_code(tmp_path):
    text = f'# 1 "src/impl.c"\n# 1 "include/w.h" 1\n{FIELDS}\nstatic void add(struct fields *p, int i)\n{{\n    p->low += i;\n}}\n# 2 "src/impl.c" 2\n'
    problem, _ = converted(enum_context(tmp_path), text)
    line = FIELDS.count("\n") + 4
    assert f": include/w.h:{line}: {COMPUTED_OTHERWISE.format(code='p->low += i')}" in problem.summary
    assert [(item.location.file, item.location.line) for item in problem.diagnostics] == [("include/w.h", line)]


@pytest.mark.parametrize("definition", DEFINED_IN_AN_EXPRESSION_OR_A_PARAMETER)
def test_a_bit_field_of_a_record_the_syntax_tree_does_not_show_is_refused(tmp_path, definition):
    text = _function(DEFINED_IN_AN_EXPRESSION_OR_A_PARAMETER[definition])
    assert DEFINED_IN_AN_EXPRESSION.format(code=shortened(definition)) in _problem(tmp_path, text)


def test_a_record_without_a_bit_field_may_be_defined_in_an_expression(tmp_path, monkeypatch):
    leave_unions_as_written(monkeypatch)
    size = "sizeof(struct { char c; int m[sizeof(x) ? 1 : 2]; }) + ((union { int n; unsigned char b[4]; }){7}).b[0]"
    text = _function("(void)size(x);").replace("int main", f"static int size(unsigned x) {{ return {size}; }}\nint main")
    result, _ = converted(enum_context(tmp_path), text)
    assert result == text, result


def test_designators_strings_and_members_of_another_record_may_use_the_name_of_a_bit_field(tmp_path):
    text = _function(
        'struct outer { struct fields f[2]; int low; } o = {.f[1].low = 1, .f = {[0].same = 2, [1] = {.far = 3}}, .low = 4}; '
        '__typeof__(x) t = o.low; t += sizeof(o.f[0]); const char *q = "r.low"; t += q[0];'
    )
    text = text.replace(" enum { E0, E1 } kind : 2;", "")
    result, runs = converted(enum_context(tmp_path), text)
    assert result == text, result
    assert len(runs) == 1


def test_a_type_no_one_measured_is_refused(tmp_path):
    text = "struct s { unsigned __int128 a : 3; };\nint f(struct s *p, int x) { return (p->a = x) - 3 < 0; }\n"
    assert "has the type unsigned __int128" in _problem(tmp_path, text)


def test_a_bit_field_of_a_named_or_unnamed_enum_type_is_left_to_the_enum_operands(tmp_path):
    declared = "enum tag { A, B }; typedef enum { C, D } named; typedef named again;\nstruct s { enum tag a : 3; named b : 3; again c : 2; };\n"
    text = f"{declared}int f(struct s *p, int x) {{ return (p->a = x) - 3 < 0 || (p->b = x) - 3 < 0 || p->c - 3 < 0; }}\n"
    result, _ = converted(enum_context(tmp_path), text)
    assert result == text, result


def test_short_enums_do_not_matter_to_a_unit_without_an_enum(tmp_path):
    text = "struct s { unsigned a : 3; };\nint f(struct s *p, int x) { return (p->a = x) - 3 < 0; }\n"
    result, _ = converted(enum_context(tmp_path, ("-fshort-enums",)), text)
    assert result == text.replace("(p->a = x)", "((int)((p->a = x)))"), result


def test_a_cast_that_changes_the_meaning_is_refused(tmp_path, monkeypatch):
    real = conversions_module.bit_field_casts

    def wider(root: dict, text: str):
        return tuple(type(wrap)(wrap.begin, wrap.end, "((unsigned)(", "))") for wrap in real(root, text))

    monkeypatch.setattr(conversions_module, "bit_field_casts", wider)
    assert MEANING_CHANGED in _problem(tmp_path, _function("return (r.low = x) - 3 < 0;"))


@pytest.mark.parametrize("definition", HIDDEN_BIT_FIELDS)
def test_every_spelling_of_a_hidden_bit_field_is_refused(tmp_path, definition):
    text = f"typedef unsigned u32;\nint f(void) {{ return sizeof({definition}); }}\n"
    assert DEFINED_IN_AN_EXPRESSION.partition("`")[0] in _problem(tmp_path, text)
