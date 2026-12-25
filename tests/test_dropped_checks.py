from __future__ import annotations

import re

import pytest
from clang_tree_support import problems_at_lines
from front_end_words_support import run_in

from leanc.rules.dropped_checks import DROPPED_CHECK
from leanc.toolchain.framac import find_framac

DECLARATIONS = """\
#include <assert.h>
#define LOG(text) ((void)0)
#define UNUSED(value) (void)(value)
#define TRACE 0
#define EMPTY_BLOCK ({ (void)0; })
long __builtin_expect(long value, long expected);
struct cell { int count; struct cell *next; };
extern int seen; extern int note(int n); extern struct cell *find(int n);
"""
LEFT_OUT = {
    "the condition of an empty branch": "if (9 / n > 2) LOG(\"large\");",
    "the condition of two empty branches": "if (n * n > 2) ; else do ; while (0);",
    "the condition of an empty branch in a branch": "if (p->count) if (n + 1) n;",
    "the condition of a block that does nothing": "if (9 / n > 2) EMPTY_BLOCK;",
    "the condition of a block that only declares": "if (9 / n > 2) (void)({ int unused; });",
    "the condition of a type selection": "if (9 / n > 2) _Generic(1, default: 0);",
    "the condition of a call that a constant switches off": "if (9 / n > 2) (void)(TRACE && note(n));",
    "the condition of a call behind a constant and a variable": "if (9 / n > 2) if (TRACE && n > 5) note(n);",
    "the condition of a call behind a sequence with a constant": "if (9 / n > 2) (void)((n, 0) ? note(n) : 0);",
    "the condition of a call in an arm of a constant choice": "if (9 / n > 2) n > 5 ? sizeof n < 4 && note(n) : 0;",
    "the condition of a call behind a constant hint": "if (9 / n > 2) (void)(__builtin_expect(0, 0) && note(n));",
    "the condition of a call behind a type selection": "if (9 / n > 2) (void)(_Generic(n, int: 0) && note(n));",
    "the condition of a call behind a block with a constant": "if (9 / n > 2) (void)(({ n; 0; }) && note(n));",
    "a condition behind a hint": "if (__builtin_expect(9 / n > 2, 0)) LOG(\"large\");",
    "a statement": "9 / n;",
    "a value converted to void": "UNUSED(1 << n);",
    "the left operand of a comma": "seen = (n % (n - 1), 1);",
    "an arm": "n ? 9 / n : 0;",
    "a condition before two arms that do nothing": "9 / n > 2 ? 1 : 2;",
    "an operand behind a constant": "1 && 9 / n;",
    "the step of a loop": "for (int i = 0; i < 3; n * 2) i++;",
    "the start of a loop": "for (-n; n < 3; n++) ;",
    "a body without braces": "while (n--) n * 2;",
    "the body of a do loop": "do 9 / n; while (n--);",
    "a labelled statement": "goto out; out: 9 / n;",
    "a case": "switch (n) { case 1: 9 / n; }",
    "the value of a statement expression": "({ seen = 1; 9 / n; });",
    "a conversion": "double t = n; (int)t;",
    "beside a call": "note(n) + 9 / n;",
    "the address of an element": "&table[n];",
    "a read that steps": "*table++;",
    "a read converted to void that steps": "UNUSED(table[n++]);",
    "a read behind a step": "n++, table[n];",
    "a read behind a step on the left of a comma": "seen = ((n++, (table[n])), 1);",
    "a read behind a step with __extension__": "__extension__ (n++, table[n]);",
    "a read through a call": "find(n)->count;",
    "a read of a member behind a change": "(p = p->next)->count;",
    "a read as the step of a loop": "for (; n > 0; UNUSED(table[n])) n--;",
    "a read as the start of a loop": "for (p->count; n > 0; n--) ;",
    "a compared read as the step of a loop": "for (; n > 0; table[n] == 3) n--;",
    "a read behind the step of a loop": "for (; n > 0; n--, table[n]) ;",
    "a read in a statement expression": "({ table[n++]; });",
    "a read behind a unary plus": "n++, +table[n];",
    "a read in a choice of a constant": "n++, (1 ? table[n] : 0);",
    "a read behind a constant operand in the step of a loop": "for (; n > 0; 1 && table[n]) n--;",
    "a read behind a read": "table[0], table[n];",
    "a read at a chosen place": "table[n ? 1 : 2];",
    "a read at a place that a block computes": "table[({ int at = n; at; })];",
    "a read in a block that is the condition of an empty branch": "if (({ table[n++]; })) ;",
    "a converted read in a block": "(long)({ table[n++]; });",
    "a read in a block that is an arm": "n > 5 ? ({ table[n++]; }) : 0;",
}
KEPT = {
    "a condition with a block": "if (9 / n > 2) { LOG(\"large\"); } if (n * 2 > 4) { }",
    "a condition with a branch": "if (9 / n > 2) seen = 1; if (9 / n > 2) ; else return;",
    "a condition with a call in a branch": "if (9 / n > 2) if (seen) note(n); if (9 / n > 2) do note(n); while (0); if (9 / n > 2) ({ note(n); });",
    "the condition of a loop": "while (9 / n > 2) n++; do ; while (9 / n > 2); for (; n * 2 < 9; n++) ;",
    "the value of a switch": "switch (9 / n) { default: ; }",
    "a condition without a check": "if (n > 2) LOG(\"large\"); if (p && p->count) ;",
    "an assignment": "seen = 9 / n; seen += n * 2; n > 1 && (seen = n + 1); n++; for (n = 9 / 2; n < 3; n += 1) ;",
    "an argument": "note(9 / n); (void)note(n + 1); if (note(n * 2)) ;",
    "an unused variable": "UNUSED(n); (void)p; n; p->count;",
    "a value of a statement expression": "seen = ({ int t = n; t + 1; });",
    "a condition before a call": "9 / n > 2 ? (void)0 : (void)note(n); 9 / n > 2 && note(n); n * 2 > 9 || (seen = n);",
    "an operand": "n > 1 && 9 / n; 9 / n || n;",
    "an assertion": "assert(9 / n > 2); assert(sizeof(n + 1) == 4);",
    "a size": "(void)sizeof(n + 1);",
    "a result": "return (void)note(n);",
    "a read": "table[n]; (void)table[n]; *table; p->next->count; while (n--) table[n]; for (; n > 0; n--) table[n];",
    "a read that steps in a condition": "if (table[n++]) ; while (*table++) ; do ; while (*table++); for (; *table++; ) ; switch (table[n++]) ;",
    "a read in an operand that is kept": "n++ && table[n]; table[n] || note(n); table[n] ? note(1) : note(2); for (; n > 0; table[n] && n--) ;",
    "a read in the condition of an empty branch": "if (find(n)->count) LOG(\"any\"); if (n++, table[n]) ; if (seen ? table[n] : 0) ;",
    "an arm as the step of a loop": "for (; n > 0; n ? table[n] : 0) n--;",
    "a read that is stored": "seen = table[n++]; for (seen = *table; n > 0; seen = table[n]) n--; int k = (n++, table[n]);",
    "a read before a step": "table[n], n++;",
    "a read in a block that steps": "({ n++; table[n]; });",
}

RTE_ARGV = ("-machdep", "x86_64", "-rte", "-warn-invalid-pointer", "-then", "-print")
WITH_A_GUARD = [
    "*p;", "p[n], n++;", "7 / a && n;", "if (7 / a) { }", "if (7 / a) n = 1;", "(void)({ int k = 7 / a; k; });", "(void)(n = 7 / a);", "n = ({ 7 / a; });",
    "through(7 / a);", "(void)!p[n++];", "(void)0, __extension__ ({ if (7 / a) ; else through(1); });", "do ; while (7 / a);", "for (; 7 / a; ) ;",
    "for (; n < 3; *p, n++) ;", "switch (n) { case 1 + 1: *p; }", "while (n) *p;", "7 / a ? (void)0 : (void)through(1);",
]
WITH_A_GUARD_BUT_REPORTED = ["(void)p[n - 1];", "(void)(p[n] / a);", "7 / a ? n : *p;"]
WITHOUT_ITS_GUARD = [
    "7 / a;", "(void)(7 / a);", "n = (7 / a, 1);", "n ? 7 / a : 0;", "(void)(n ? 1 : 7 / a);", "({ 7 / a; });", "if (7 / a) ;", "if (7 / a) n;", "(void)!(7 / a);",
    "(void)(double)(7 / a);", "through(1) + 7 / a;", "for (; n < 3; n++, *p) ;", "for (*p; n < 3; n++) ;", "for (; n < 3; 7 / a, n++) ;", "while (n) 7 / a;",
    "do 7 / a; while (n);", "L: 7 / a;", "switch (n) { default: 7 / a; }", "p[n++];", "(void)*p++;", "int k = ({ 7 / a; n; }); (void)k;", "(void)&p[n];",
    "(void)!({ 7 / a; });", "(void)(7 / a ? 1 : 2);", "__extension__ (7 / a);",
]
NOTHING_TO_GUARD = [
    "(void)a;", "a, n;", "(void)(a < n);", "n++;", "through(a);", "(void)sizeof(7 / a);", "(void)&*p;", "(void)~a;", "a ? (void)0 : (void)through(1);",
    "through(({ n; }));",
]
GUARDS = ("division_by_zero:", "valid_read(")


def _function(statements: str) -> str:
    return f"{DECLARATIONS}void f(int n, struct cell *p, const int *table) {{ {statements} }}\n"


@pytest.mark.parametrize("statements", LEFT_OUT.values(), ids=LEFT_OUT)
def test_an_expression_that_frama_c_leaves_out_with_its_check_is_reported(tmp_path, needs_clang, statements):
    assert problems_at_lines(tmp_path, _function(statements)) == [(DECLARATIONS.count("\n") + 1, DROPPED_CHECK)]


@pytest.mark.parametrize("statements", KEPT.values(), ids=KEPT)
def test_an_expression_that_frama_c_keeps_or_that_holds_no_check_is_not_reported(tmp_path, needs_clang, statements):
    assert problems_at_lines(tmp_path, _function(statements)) == []


@pytest.mark.usefixtures("needs_framac", "needs_clang")
def test_the_rule_reports_every_expression_that_frama_c_leaves_without_a_guard(tmp_path):
    codes = [*WITH_A_GUARD, *WITH_A_GUARD_BUT_REPORTED, *WITHOUT_ITS_GUARD, *NOTHING_TO_GUARD]
    functions = [f"void f_{index}(int a, int n, int *p) {{ {code} }}" for index, code in enumerate(codes)]
    text = "\n".join(["int through(int a);", *functions, ""])
    reported = {codes[line - 2] for line, problem in problems_at_lines(tmp_path, text) if problem == DROPPED_CHECK}
    assert reported == {*WITHOUT_ITS_GUARD, *WITH_A_GUARD_BUT_REPORTED}
    printed = run_in(tmp_path, [str(find_framac().frama_c), "unit.c", *RTE_ARGV]).stdout
    bodies = dict(re.findall(r"\bf_(\d+)\([^)]*\)\n\{(.*?)\n\}", printed, re.DOTALL))
    guarded = {codes[int(index)] for index, body in bodies.items() if any(guard in body for guard in GUARDS)}
    assert guarded == {*WITH_A_GUARD, *WITH_A_GUARD_BUT_REPORTED}
