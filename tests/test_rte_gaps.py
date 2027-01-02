from __future__ import annotations

import re

import pytest
from clang_tree_support import UNIT, problems_at_lines, syntax_tree
from front_end_words_support import run_in
from wp_support import make_project

from leanc.backends.wp import model_gaps, run_wp
from leanc.backends.wp.argv import rte_flags
from leanc.backends.wp.gate_state import WpGate
from leanc.foundation.status import Outcome
from leanc.rules.clang_tree import RefusedCode
from leanc.rules.rte_gaps import (
    FROM_AN_ENUM, INTO_A_WIDER_UNSIGNED_TYPE, INTO_AN_ENUM, UNSIGNED_NEGATION, code_without_a_goal,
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
NEGATED_H = "/*@ requires 0 < a; assigns \\nothing; ensures \\result == 4294967296 - a; */\nunsigned below(unsigned a);\n"


RULE_IDS = {
    UNSIGNED_NEGATION: "unsigned-negation",
    INTO_A_WIDER_UNSIGNED_TYPE: "widened-negative-value",
    INTO_AN_ENUM: "conversion-to-an-enum",
    FROM_AN_ENUM: "conversion-from-an-enum",
}


def _found(tmp_path, text: str, checks: tuple[str, ...] = CHECKS) -> list[str]:
    gaps = code_without_a_goal({UNIT: syntax_tree(tmp_path, DECLARATIONS + text)}, checks)
    assert [gap.rule_id for gap in gaps] == [RULE_IDS[gap.problem] for gap in gaps]
    return [gap.problem for gap in gaps]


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
    assert _found(tmp_path, text, ()) == [] and problems_at_lines(tmp_path, DECLARATIONS + text)
    assert "float_to_int" not in _printed(tmp_path, text)


def _with_claimed_checks(tmp_path, checks: list[str], source: str):
    ctx = make_project(tmp_path, header=NEGATED_H, src=f'#include "add.h"\n{source}', function="below")
    data = ctx.spec.model_dump(mode="json")
    data["contract"]["safety"] = [{"id": "SAFE1", "text": "no wrap-around", "checks": checks}]
    ctx.spec = Spec.model_validate(data)
    return ctx


def test_enum_types_that_cannot_be_read_are_a_gap(tmp_path, monkeypatch):
    def refuse(*_):
        raise RefusedCode("why")

    monkeypatch.setattr(model_gaps, "code_without_a_goal", refuse)
    gate = WpGate(_with_claimed_checks(tmp_path, ["conversion"], "unsigned below(unsigned a) { return a; }\n"))
    assert model_gaps.gaps_in_code(gate, {}) == [(None, None, "the enum types cannot be read: why", "unread-enum-types")]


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
