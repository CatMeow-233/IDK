from __future__ import annotations

import pytest

from leanc.rules.mutants import MutationOperator, source_mutants

SOURCE = '''#include "clamp.h"
#define LIMIT (1 + 2)

static int table[3] = {1, 2, 3};

int clamp(int x, const int *lo, char sep)
{
    /* x < 5 && y */
    const char *text = "a < b + 1";
    if (x < *lo || sep == '\\0') { /* why */
        return -1;
    }
    for (int i = 0; i < x; i++)
        table[i] += x
            + g(i);
    done(text);
    return 0;
}

static void reset(void)
{
    table[0] = 0;
}
'''


def _changes(operator: MutationOperator) -> set[tuple[int, str, str]]:
    return {(m.line, m.before, m.after) for m in source_mutants("a.c", SOURCE) if m.operator is operator}


def test_operators_constants_and_results_are_changed_inside_function_bodies_only():
    assert _changes(MutationOperator.COMPARISON) == {(10, "<", "<="), (10, "==", "!="), (13, "<", "<=")}
    assert _changes(MutationOperator.LOGICAL) == {(10, "||", "&&")}
    assert {(14, "+=", "-="), (15, "+", "-"), (11, "-", "+")} <= _changes(MutationOperator.ARITHMETIC)
    assert _changes(MutationOperator.CONSTANT) == {
        (11, "1", "(1 + 1)"), (13, "0", "(0 + 1)"), (17, "0", "(0 + 1)"), (22, "0", "(0 + 1)"),
    }
    assert _changes(MutationOperator.ZERO_RESULT) == {(11, "-1", "0")}
    assert {m.line for m in source_mutants("a.c", SOURCE)} == {7, 9, 10, 11, 13, 14, 15, 16, 17, 21, 22}


def test_a_fixed_branch_keeps_the_literals_of_its_condition():
    condition = "x < *lo || sep == '\\0'"
    assert _changes(MutationOperator.DROPPED_BRANCH) == {(10, condition, f"0 && ({condition})")}
    assert _changes(MutationOperator.FORCED_BRANCH) == {(10, condition, f"1 || ({condition})")}


def test_control_and_bidirectional_characters_are_shown_escaped():
    raw = 'int f(int a)\n{\n    if (a == "\x1b[2J\b\u202e"[0]) {\n        a = 1;\n    }\n    return a;\n}\n'
    (dropped,) = [m for m in source_mutants("a.c", raw) if m.operator is MutationOperator.DROPPED_BRANCH]
    assert dropped.before == 'a == "\\u001b[2J\\u0008\\u202e"[0]' and dropped.after == f"0 && ({dropped.before})"
    assert "\x1b[2J\b\u202e" in dropped.text


def test_two_changes_on_one_line_have_different_columns():
    assert [m.column for m in source_mutants("a.c", SOURCE) if m.line == 17] == [12]
    assert len({m.column for m in source_mutants("a.c", SOURCE) if m.line == 10 and m.operator is MutationOperator.COMPARISON}) == 2


def test_whole_statements_are_dropped():
    dropped = _changes(MutationOperator.DROPPED_CODE)
    assert {(14, "table[i] += x + g(i)", ""), (16, "done(text)", ""), (22, "table[0] = 0", "")} <= dropped


@pytest.mark.parametrize(("function", "result"), [("clamp", "return 0;"), ("reset", "return;")])
def test_one_change_makes_every_later_call_return_at_once(function, result):
    (after,) = [m.after for m in source_mutants("a.c", SOURCE) if m.operator is MutationOperator.LATER_CALL and m.function == function]
    assert f"if (mutant_called_before) {{ {result} }}" in after


CONTINUED = """#define NEXT(x) \\
    ((x) + 1)
int f(int a, int b)
{
    if (a < 3 && \\
        b > 2) {
        a = \\
            b;
    }
    return NEXT(a);
}
"""


@pytest.mark.parametrize("raw", [SOURCE, CONTINUED])
def test_every_mutant_differs_and_keeps_every_line_number(raw):
    original = raw.split("\n")
    for mutant in source_mutants("a.c", raw):
        changed = mutant.text.split("\n")
        assert mutant.text != raw and len(changed) == len(original)
        touched = [number for number, (new, old) in enumerate(zip(changed, original, strict=True), start=1) if new != old]
        assert touched[0] == mutant.line and touched[-1] <= mutant.line + 1


def test_a_continued_line_keeps_its_place_in_the_file():
    changes = [(m.line, m.column, m.before) for m in source_mutants("a.c", CONTINUED) if m.operator is MutationOperator.COMPARISON]
    assert changes == [(5, 11, "<"), (6, 11, ">")]
