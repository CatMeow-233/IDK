from __future__ import annotations

import re

import pytest
from array_length_support import RIGHT, START, STOPS, bounds_that_fail, cbmc_output, converted, is_misread_at, judged, program
from check_agreement_support import checked_text
from inductive_outcome_support import inductive_outcome
from record_layout_support import HARNESS, layout_project

from leanc.backends.cbmc import run_cbmc
from leanc.backends.cbmc.operand_conversions import open_array_problem
from leanc.foundation.status import Outcome
from leanc.rules.array_lengths import (
    CHANGED_BY_A_LENGTH, NO_LENGTH, TWO_LENGTHS, UNKNOWN_LENGTH_BEHIND_A_POINTER, UNWRITTEN_LENGTH, lengths_by_name, refuse_another_program,
)
from leanc.rules.clang_tree import MisreadCode
from leanc.rules.inserted_checks import OUTSIDE_THE_ARRAY

OPEN_RE = re.compile(r"\[\s*\]")
pytestmark = pytest.mark.usefixtures("needs_cbmc", "needs_clang")

PUT = "static void put(unsigned i, int x) { t[i] = x; } static int get(unsigned i) { return t[i]; } "
CHANGED, KEPT = "t[at] == v", "t[1] == 0"
LOST = ("FAILURE", "SUCCESS")
NODE = "struct node { int n; struct node *next; }; "
LIST = "{{1, &t[1]}, {2, &t[2]}, {3, 0}}"
SHAPES = {
    "a header above the definition": (f"extern int t[]; {PUT} int t[4];", "put(at, v);", CHANGED, KEPT, LOST, 1),
    "a read above the definition": (f"extern int t[]; {PUT} int t[4];", "put(at, v);", "get(at) == v", "get(1) == 0", STOPS, 1),
    "64 elements": (f"extern int t[]; {PUT} int t[64];", "put(at, v);", CHANGED, KEPT, LOST, 1),
    "65 elements": (f"extern int t[]; {PUT} int t[65];", "put(at, v);", CHANGED, KEPT, STOPS, 1),
    "a tentative definition": (f"static int t[]; {PUT} static int t[4];", "put(at, v);", CHANGED, KEPT, LOST, 1),
    "a declaration in a function": ("static void put(unsigned i, int x) { extern int t[]; t[i] = x; } int t[4];", "put(at, v);", CHANGED, KEPT, LOST, 1),
    "several declarations": (f"extern int t[]; {PUT} extern int t [ ]; extern int t[4]; int t[];", "put(at, v);", CHANGED, KEPT, LOST, 3),
    "several arrays in one declaration": (
        f"extern int t[], u[], (*(calls[]))(int); {PUT} static int called(int i, int x) {{ return calls[i](x); }} static int same(int x) {{ return x; }}"
        "int u[3], t[4], (*calls[2])(int) = {same, same};", "put(at, v);", "called(1, t[at]) == v && u[2] == 0", KEPT, STOPS, 2,
    ),
    "rows": ("extern int t[][3]; static void put(unsigned i, int x) { t[i][i % 3] = x; } int t[4][3];", "put(at, v);", "t[at][at % 3] == v", "t[1][1] == 0", STOPS, 1),
    "records": (f"{NODE}extern struct node t[]; static void put(unsigned i, int x) {{ t[i].n = x; }} struct node t[4];", "put(at, v);", "t[at].n == v", "t[1].n == 0", STOPS, 1),
    "a table of texts": (
        'extern const char *const t[]; static const char *name(unsigned i) { return t[i]; } const char *const t[] = {"a", "bc", "def", "g"};', "",
        "strlen(name(at)) == (at < 3 ? at + 1 : 1)", "strlen(name(at)) < 3", STOPS, 2,
    ),
    "a list that points into itself": (
        f"{NODE}static struct node t[] = {LIST}; static int sum(void) {{ int s = 0; for (struct node *p = t; p; p = p->next) s += p->n; return s; }}",
        "t[at % 3].n = 7;", "sum() == 13 - (int)(at % 3 + 1)", "sum() == 6", STOPS, 1,
    ),
    "a local list that points into itself": (
        NODE, f"struct node t[] = {LIST}; t[at % 3].n = 7; int s = 0; for (struct node *p = t; p; p = p->next) s += p->n;", "s == 13 - (int)(at % 3 + 1)", "s == 6", STOPS, 1,
    ),
    "a pointer set before the definition": ("extern int t[]; static int *const second = &t[1]; int t[4];", "*second = v;", "t[1] == v", KEPT, RIGHT, 1),
}
RAW_IS_RIGHT = {
    "a definition above the use": f"int t[4]; {PUT}",
    "a length in the header": f"extern int t[4]; {PUT} int t[4];",
    "a declaration below": f"int t[4]; {PUT} extern int t[];",
    "a list whose length nobody reads early": f"static int t[] = {{1, 2, 3, 4}}; {PUT}",
    "an address that is only compared": f"extern int u[]; static _Bool is_first(int *p) {{ return p == u; }} int t[4]; {PUT}",
}


@pytest.mark.parametrize("name", sorted(SHAPES))
def test_every_element_is_stored_and_read(tmp_path, name):
    declarations, body, right, wrong, as_written, written = SHAPES[name]
    text = program(declarations, body, right, wrong)
    assert judged(tmp_path, text) == as_written
    checked = converted(tmp_path, text)
    assert judged(tmp_path, checked) == RIGHT and len(OPEN_RE.findall(text)) - len(OPEN_RE.findall(checked)) == written


@pytest.mark.parametrize("length, as_written", [(4, []), (65, [])])
@pytest.mark.parametrize("access", ["t[i] = 1;", "return t[i];"])
def test_the_upper_bound_is_checked(tmp_path, length, as_written, access):
    declarations = f"extern int t[]; static int use(unsigned i) {{ if (i == {length}u + 1u) return 0; {access} return 0; }} int t[{length}];"
    text = program(declarations, "unsigned any = nondet_uint(); use(any);")
    assert bounds_that_fail(tmp_path, text) == as_written
    assert bounds_that_fail(tmp_path, converted(tmp_path, text)) == ["array 't' upper bound in t[(signed long int)i]"]


def test_the_index_check_of_lean_c_uses_the_length(tmp_path):
    text = f"{START}extern int t[]; static int get(size_t i) {{ return t[i]; }} int t[4]; int main(void) {{ return get(nondet_uint()); }}\n"
    assert re.search(rf'< 4, "{re.escape(OUTSIDE_THE_ARRAY)}"', converted(tmp_path, text))


def test_a_function_may_fill_a_table_that_is_defined_below(tmp_path):
    fill = "static void fill(int *p, int n, int x) { for (int i = 0; i < n; i++) p[i] = x; }"
    text = program(f"{fill} extern int t[]; static void start(int x) {{ fill(t, 4, x); }} int t[4];", "start(v);")
    outputs = [cbmc_output(tmp_path, read) for read in (text, converted(tmp_path, text))]
    assert ["pointer outside object bounds in p[(signed long int)i]: FAILURE" in output for output in outputs] == [True, False]


@pytest.mark.parametrize("name", sorted(RAW_IS_RIGHT))
def test_a_text_that_cbmc_reads_right_is_left_alone(tmp_path, name):
    text = program(RAW_IS_RIGHT[name], "put(at, v);", CHANGED, KEPT if "1, 2" not in RAW_IS_RIGHT[name] else "t[1] == 2")
    assert converted(tmp_path, text) == text and judged(tmp_path, text) == RIGHT


NOT_WRITTEN = {
    "a type name": ("typedef int table[]; extern table t; int f(int i) { return t[i]; } table t = {1, 2};", UNWRITTEN_LENGTH.format(name="t")),
    "a type name with the text of the type": ("typedef int table[]; int f(int i) { extern table t; return t[i]; } int t[3];", UNWRITTEN_LENGTH.format(name="t")),
    "a typeof of the array": ("extern int t[]; __typeof__(t) u = {1, 2, 3}; int f(int i) { return t[i] + u[0]; } int t[4];", CHANGED_BY_A_LENGTH),
    "a pointer to an array without a length": ("int f(int (*p)[], int i) { return (*p)[i]; }", UNKNOWN_LENGTH_BEHIND_A_POINTER),
}


@pytest.mark.parametrize("name", sorted(NOT_WRITTEN))
def test_a_length_that_cannot_be_written_is_asked_for(tmp_path, name):
    declarations, why = NOT_WRITTEN[name]
    assert is_misread_at(checked_text(tmp_path, f"{START}{declarations}\n", ()).text, 3, why)


def test_two_programs_that_differ_in_more_than_a_length_are_told_apart():
    def tree(*types: str) -> dict:
        return {"kind": "TranslationUnitDecl", "inner": [{"kind": "VarDecl", "name": "t", "type": {"qualType": spelled}} for spelled in types]}

    refuse_another_program(tree("int[]", "int (*)[]"), tree("int[4]", "int (*)[4]"))
    for other in (("int[4]",), ("long[4]", "int (*)[4]"), ("int[4]", "int (*)[4]", "int")):
        with pytest.raises(MisreadCode, match="typeof"):
            refuse_another_program(tree("int[]", "int (*)[]"), tree(*other))


OPEN = {
    "a read": ("int f(int i) { return t[i]; }", True),
    "a read behind a length that the editable file declares": ("extern int t[4]; int f(int i) { return t[i & 3]; }", True),
    "a read of an array that the file defines": ("int t[4]; int f(int i) { return t[i & 3]; }", False),
    "a store at a known place": ("void f(int i) { t[2] = i; }", True),
    "a pointer to it": ("int *f(int i) { return t + i; }", True),
    "an argument": ("int g(int *); int f(int i) { return g(t); }", True),
    "a pointer variable outside the functions": ("static int *first = t; int f(int i) { return i; }", True),
    "a function that a table names": ("static int g(int i) { return t[i]; } static int (*calls[1])(int) = {g}; int f(int i) { return calls[0](i); }", True),
    "a function that nothing calls": ("static inline int g(int i) { return t[i]; } int f(int i) { return i; }", False),
    "addresses that are compared": ("extern int u[]; int f(int i) { return &t[1] == u + i || !t; }", False),
}


@pytest.mark.parametrize("name", sorted(OPEN))
def test_an_array_that_nobody_gives_a_length_is_refused_where_its_elements_are_used(tmp_path, name):
    declarations, is_used = OPEN[name]
    read = checked_text(tmp_path, f"{START}extern int t[]; {declarations}\nint main(void) {{ f(1); return 0; }}\n", ())
    problem = open_array_problem([read.tree], lengths_by_name(read.tells.array_lengths))
    assert isinstance(read.text, str) and (is_misread_at(problem, 3, NO_LENGTH.format(name="t")) if is_used else problem is None), problem


def test_cbmc_lets_one_path_speak_for_all_in_an_array_that_nobody_gives_a_length(tmp_path):
    text = program("extern int t[], u[4];", "if (v > 7) t[2] = 7; if (v > 7) u[2] = 7;", "u[3] == u[3]", "t[2] == 7").replace("[4]", "[]")
    assert judged(tmp_path, text) == ("SUCCESS", "SUCCESS")
    assert "FAILURE" not in cbmc_output(tmp_path, program("extern int t[];", "t[2000] = 1;", "1", "1"))


def test_the_lengths_of_every_file_are_joined(tmp_path):
    listed = checked_text(tmp_path, f"{START}int t[4], (*calls[2])(int); static int own[3]; extern int u[]; int f(int n) {{ int local[5] = {{n}}; return local[0]; }}\n", ()).tells
    assert listed.array_lengths == {"t=4", "calls=2"}
    assert lengths_by_name([*listed.array_lengths, "t=8"]) == {"t": {"4", "8"}, "calls": {"2"}}


HEADER = """#ifndef W_H
#define W_H
#include <stddef.h>
extern unsigned slots[];
static inline void put_slot(size_t at, unsigned value) { if (at <= LAST) slots[at] = value; }
unsigned w_tally(const unsigned char *table, size_t count);
#endif
"""
SOURCE = '#include "w.h"\nDEFINITION\nunsigned w_tally(const unsigned char *table, size_t count)\n{\n    put_slot(count, table[0]);\n    return CLAIM ? 1 : 9999;\n}\n'
TABLE, OTHER_FILE = "unsigned slots[4];", '#include "w.h"\nunsigned slots[4];\n'
STORED, UNTOUCHED = "count > 3 || slots[count] == table[0]", "slots[2] == 0"
IN_THE_HARNESS = HARNESS.replace("int main(void)", "unsigned slots[4];\nint main(void)")
WHERE_THE_TABLE_IS = {
    "in the same file": (SOURCE.replace("DEFINITION", TABLE), {}),
    "in another file": (SOURCE.replace("DEFINITION\n", ""), {"more_sources": (("src/slots.c", OTHER_FILE),)}),
    "in the harness": (SOURCE.replace("DEFINITION\n", ""), {"harness": IN_THE_HARNESS}),
    "in the driver only": (SOURCE.replace("DEFINITION\n", ""), {}),
    "in the driver only, with a length in the editable file": (SOURCE.replace("DEFINITION", "extern unsigned slots[8];"), {}),
}
CLAIMS = {"right": ("3", STORED, Outcome.PASS), "lost store": ("3", UNTOUCHED, Outcome.FAIL), "out of bounds": ("4", "1", Outcome.FAIL)}


@pytest.mark.usefixtures("needs_layout_tools")
@pytest.mark.parametrize("claim", sorted(CLAIMS))
@pytest.mark.parametrize("place", sorted(WHERE_THE_TABLE_IS))
def test_the_gate_checks_a_table_whose_header_has_no_length(tmp_path, place, claim):
    (source, files), (last, holds, outcome) = WHERE_THE_TABLE_IS[place], CLAIMS[claim]
    result = run_cbmc(layout_project(tmp_path, source=source.replace("CLAIM", holds), header=HEADER.replace("LAST", last), **files))
    if place.startswith("in the driver only"):
        assert result.outcome is Outcome.INCONCLUSIVE and NO_LENGTH.format(name="slots") in result.summary, result.summary
        assert result.details["argv"] == {} and result.failures == []
    else:
        assert result.outcome is outcome, result.summary


@pytest.mark.usefixtures("needs_layout_tools")
def test_a_length_in_a_header_counts_for_a_table_that_only_the_driver_defines(tmp_path):
    more = 'extern unsigned slots[4];\nunsigned w_tally'
    source, header = SOURCE.replace("DEFINITION\n", "").replace("CLAIM", STORED), HEADER.replace("LAST", "3").replace("unsigned w_tally", more)
    result = run_cbmc(layout_project(tmp_path, source=source, header=header))
    assert result.outcome is Outcome.PASS, result.summary


@pytest.mark.usefixtures("needs_layout_tools")
def test_the_gate_refuses_two_lengths_of_one_table(tmp_path):
    source = SOURCE.replace("DEFINITION\n", "").replace("CLAIM", "1")
    wrong = "static int g(void) { extern unsigned slots[5]; return slots[0]; }\nint main(void)\n{\n    g();"
    harness = HARNESS.replace("int main(void)\n{", wrong)
    result = run_cbmc(layout_project(tmp_path, source=source, header=HEADER.replace("LAST", "3"), harness=harness, more_sources=(("src/slots.c", OTHER_FILE),)))
    assert result.outcome is Outcome.INCONCLUSIVE and TWO_LENGTHS.format(name="slots", lengths="4 and 5") in result.summary, result.summary


COUNTED = """#include "tally.h"
extern int marks[];
static void mark(int i) { marks[i] = 1; }
MARKS
int tally_below(const int *a, int n, int x)
{
    int left = n;
    while (left > 0) { left--; }
    int was = marks[2];
    mark(x == 1234567 ? LAST : 0);
    return CLAIM ? 0 : -1;
}
"""
COUNTDOWN = {"file": "src/tally.c", "line": 8, "invariant": ["left <= n", "0 <= left || left == n"], "assigns": ["left"], "decreases": "left"}


@pytest.mark.usefixtures("needs_toolchain")
@pytest.mark.parametrize(
    "marks, last, claim, outcome",
    [
        ("int marks[3];", "2", "marks[2] == was || (a && x == 1234567)", Outcome.PASS), ("int marks[3];", "2", "marks[2] == was", Outcome.INCONCLUSIVE),
        ("int marks[3];", "3", "1", Outcome.INCONCLUSIVE), ("", "2", "1", Outcome.INCONCLUSIVE),
    ],
)
def test_the_inductive_gate_reads_a_table_with_its_length(tmp_path, marks, last, claim, outcome):
    source = COUNTED.replace("MARKS", marks).replace("LAST", last).replace("CLAIM", claim)
    result = inductive_outcome(tmp_path, source, COUNTDOWN)
    assert result.outcome is outcome and (NO_LENGTH.format(name="marks") in result.summary) is (not marks), result.summary
