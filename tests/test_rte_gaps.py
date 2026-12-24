from __future__ import annotations

import re

import pytest
from clang_tree_support import UNIT, syntax_tree
from front_end_words_support import run_in
from wp_support import make_project

from leanc.backends.wp import run_wp
from leanc.backends.wp.argv import rte_flags
from leanc.foundation.status import Outcome
from leanc.rules.rte_gaps import (
    DROPPED, FLOATING_INTO_AN_ENUM, FROM_AN_ENUM, INTO_A_WIDER_UNSIGNED_TYPE, INTO_AN_ENUM, UNSIGNED_NEGATION, code_without_a_goal,
)
from leanc.specs.model import Spec
from leanc.toolchain.framac import find_framac

CHECKS = ("unsigned-overflow", "conversion")
RTE_ARGV = ("-machdep", "x86_64", "-rte", "-warn-invalid-pointer", "-warn-unsigned-overflow", "-warn-signed-downcast", "-warn-unsigned-downcast", "-then", "-print")
DECLARATIONS = "enum mode { OFF, ON }; typedef enum { LEFT = -1 } side;\n"
WITHOUT_A_GOAL = {
    "unsigned f(unsigned a) { return -a; }": UNSIGNED_NEGATION,
    "unsigned long f(unsigned long a) { return -a; }": UNSIGNED_NEGATION,
    "unsigned long f(int a) { return a; }": INTO_A_WIDER_UNSIGNED_TYPE,
    "unsigned short f(signed char a) { return (unsigned short)a; }": INTO_A_WIDER_UNSIGNED_TYPE,
    "unsigned long f(side a) { return a; }": FROM_AN_ENUM,
    "unsigned char f(enum mode a) { return a; }": FROM_AN_ENUM,
    "int f(enum mode a) { return a; }": FROM_AN_ENUM,
    "enum mode f(enum mode a, side b) { a &= b; return a; }": FROM_AN_ENUM,
    "enum mode f(enum mode a, long b) { a &= b; return a; }": INTO_AN_ENUM,
    "enum mode f(int a) { return a; }": INTO_AN_ENUM,
    "side f(unsigned a) { return (side)a; }": INTO_AN_ENUM,
}
WITH_A_GOAL = [
    "unsigned f(unsigned a) { return 0u - a; }", "int f(int a) { return -a; }", "unsigned long f(int a) { return (unsigned)a; }", "unsigned f(int a) { return a; }",
    "unsigned char f(int a) { return a; }", "int f(unsigned a) { return a; }", "int f(long a) { return a; }",
    "int f(enum mode a) { return (int)(long)a; }", "unsigned char f(side a) { return (unsigned char)(long)a; }",
]
NEEDS_NO_GOAL = [
    "unsigned long f(unsigned char a) { return (int)a; }", "unsigned long f(void) { return 7; }", "enum mode f(void) { enum mode m = ON; return m; }",
    "enum mode f(void) { return 0; }", "unsigned long f(unsigned long a) { return a / 2 + 1; }", "int f(enum mode a) { return a == ON; }",
    "unsigned f(enum mode a) { return a; }", "long f(side a) { return a; }", "side f(int a) { return a; }", "enum mode f(unsigned a) { return a; }",
    "enum mode f(int a) { return a ? ON : OFF; }", "enum mode f(void) { return ON | 2; }", "unsigned long f(int a) { return (a > 5) + 'x'; }",
    "unsigned long f(int a) { return a ? ON : 4 * 256; }", "unsigned long f(unsigned char a) { return a + 1; }", "unsigned long f(unsigned long a, unsigned b) { a += b; return a; }",
]
LEFT_OPERAND = {"10ul": [INTO_A_WIDER_UNSIGNED_TYPE], "10u": []}
FLOATING = ["enum mode f(double a) { return a; }", "side f(side a, double b) { a += b; return a; }", "enum mode f(float a) { return (enum mode)a; }"]
KEPT = [
    "*p;", "(void)p[n - 1];", "p[n], n++;", "7 / a && n;", "if (7 / a) { }", "if (7 / a) n = 1;", "(void)({ int k = 7 / a; k; });", "(void)(n = 7 / a);", "n = ({ 7 / a; });", "through(7 / a);",
    "(void)!p[n++];", "(void)0, __extension__ ({ if (7 / a) ; else through(1); });", "do ; while (7 / a);", "for (; 7 / a; ) ;", "for (; n < 3; *p, n++) ;", "(void)(p[n] / a);", "switch (n) { case 1 + 1: *p; }", "while (n) *p;",
    "7 / a ? (void)0 : (void)through(1);", "7 / a ? n : *p;",
]
LOST = [
    "7 / a;", "(void)(7 / a);", "n = (7 / a, 1);", "n ? 7 / a : 0;", "(void)(n ? 1 : 7 / a);", "({ 7 / a; });", "if (7 / a) ;", "if (7 / a) n;", "(void)!(7 / a);", "(void)(double)(7 / a);",
    "through(1) + 7 / a;", "for (; n < 3; n++, *p) ;", "for (*p; n < 3; n++) ;", "for (; n < 3; 7 / a, n++) ;", "while (n) 7 / a;", "do 7 / a; while (n);", "L: 7 / a;",
    "switch (n) { default: 7 / a; }", "p[n++];", "(void)*p++;", "int k = ({ 7 / a; n; }); (void)k;", "(void)&p[n];",
    "(void)!({ 7 / a; });", "(void)(7 / a ? 1 : 2);", "__extension__ (7 / a);",
]
NOTHING_TO_LOSE = ["(void)a;", "a, n;", "(void)(a < n);", "n++;", "through(a);", "(void)sizeof(7 / a);", "(void)&*p;", "(void)~a;", "a ? (void)0 : (void)through(1);", "through(({ n; }));"]
GOAL_OF_THE_EXPRESSION = ("division_by_zero:", "valid_read(")
NEGATED_H = "/*@ requires 0 < a; assigns \\nothing; ensures \\result == 4294967296 - a; */\nunsigned below(unsigned a);\n"


def _found(tmp_path, text: str, checks: tuple[str, ...] = CHECKS) -> list[str]:
    return [gap.problem for gap in code_without_a_goal({UNIT: syntax_tree(tmp_path, DECLARATIONS + text)}, checks)]


@pytest.mark.usefixtures("needs_clang")
@pytest.mark.parametrize("text", [*WITHOUT_A_GOAL, *WITH_A_GOAL, *NEEDS_NO_GOAL])
def test_code_without_a_goal_is_named_if_the_spec_asks_for_the_check(tmp_path, text):
    assert _found(tmp_path, text) == ([WITHOUT_A_GOAL[text]] if text in WITHOUT_A_GOAL else [])
    assert _found(tmp_path, text, ()) == []


@pytest.mark.usefixtures("needs_framac")
def test_frama_c_makes_a_goal_for_the_others_only(tmp_path):
    texts = [*WITHOUT_A_GOAL, *WITH_A_GOAL]
    functions = "\n".join(re.sub(r"\bf\(", f"f_{index}(", text, count=1) for index, text in enumerate(texts))
    (tmp_path / "unit.c").write_text(DECLARATIONS + functions + "\n", encoding="utf-8")
    printed = run_in(tmp_path, [str(find_framac().frama_c), "unit.c", *RTE_ARGV]).stdout
    bodies = dict(re.findall(r"\bf_(\d+)\([^)]*\)\n\{(.*?)\n\}", printed, re.DOTALL))
    assert len(bodies) == len(texts)
    assert ["assert rte:" in bodies[str(index)] for index in range(len(texts))] == [text in WITH_A_GOAL for text in texts]


def _printed(tmp_path, text: str) -> str:
    (tmp_path / "unit.c").write_text(DECLARATIONS + text, encoding="utf-8")
    return " ".join(run_in(tmp_path, [str(find_framac().frama_c), "unit.c", *RTE_ARGV]).stdout.split())


@pytest.mark.usefixtures("needs_framac", "needs_clang")
@pytest.mark.parametrize("operand", LEFT_OPERAND)
def test_the_converted_left_operand_of_a_compound_assignment_has_no_goal(tmp_path, operand):
    text = f"int f(int a) {{ a &= {operand}; return a; }}\n"
    assert _found(tmp_path, text) == LEFT_OPERAND[operand]
    assert ("assert rte: unsigned_downcast: 0 ≤ a;" in _printed(tmp_path, text)) is not bool(LEFT_OPERAND[operand])


@pytest.mark.usefixtures("needs_framac", "needs_clang")
@pytest.mark.parametrize("text", FLOATING)
def test_a_floating_point_value_never_becomes_an_enum_unseen(tmp_path, text):
    assert _found(tmp_path, text, ()) == [FLOATING_INTO_AN_ENUM]
    assert "float_to_int" not in _printed(tmp_path, text)


@pytest.mark.usefixtures("needs_framac", "needs_clang")
def test_an_expression_that_frama_c_drops_is_named(tmp_path):
    codes = [*KEPT, *LOST, *NOTHING_TO_LOSE]
    head = "int through(int a);\n"
    functions = [f"void f_{index}(int a, int n, int *p) {{ {code} }}" for index, code in enumerate(codes)]
    found = code_without_a_goal({UNIT: syntax_tree(tmp_path, head + "\n".join(functions))}, ())
    lines = {(head + "\n".join(functions))[: gap.offset].count("\n") - 1 for gap in found}
    assert {gap.problem for gap in found} == {DROPPED} and {codes[line] for line in lines} == set(LOST)
    (tmp_path / "unit.c").write_text(head + "\n".join(functions) + "\n", encoding="utf-8")
    printed = run_in(tmp_path, [str(find_framac().frama_c), "unit.c", *RTE_ARGV]).stdout
    bodies = dict(re.findall(r"\bf_(\d+)\([^)]*\)\n\{(.*?)\n\}", printed, re.DOTALL))
    assert {codes[int(index)] for index, body in bodies.items() if any(goal in body for goal in GOAL_OF_THE_EXPRESSION)} == set(KEPT)


def _with_claimed_checks(tmp_path, checks: list[str], source: str):
    ctx = make_project(tmp_path, header=NEGATED_H, src=f'#include "add.h"\n{source}', function="below")
    data = ctx.spec.model_dump(mode="json")
    data["contract"]["safety"] = [{"id": "SAFE1", "text": "no wrap-around", "checks": checks}]
    ctx.spec = Spec.model_validate(data)
    return ctx


def test_a_check_that_only_the_safety_clause_names_reaches_wp(tmp_path):
    flags, honoured = rte_flags(_with_claimed_checks(tmp_path, ["conversion"], ""))
    assert flags[1:] == ["-warn-signed-downcast", "-warn-unsigned-downcast"] and honoured == ["conversion"]


@pytest.mark.usefixtures("needs_framac")
def test_an_unsigned_negation_is_not_proved_free_of_a_wrap(tmp_path):
    source = "unsigned below(unsigned a) { return -a; }\n"
    asked = run_wp(_with_claimed_checks(tmp_path / "asked", ["unsigned-overflow"], source))
    assert asked.outcome is Outcome.INCONCLUSIVE and UNSIGNED_NEGATION in asked.summary, asked.summary
    not_asked = run_wp(_with_claimed_checks(tmp_path / "not-asked", ["memory-leak"], source))
    assert not_asked.outcome is Outcome.PASS, not_asked.summary
    assert "these checks that the spec asks for: memory-leak" in " ".join(not_asked.details["assumptions"])
