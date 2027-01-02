from __future__ import annotations

from itertools import permutations

import pytest
from check_agreement_support import BOUNDS, ZERO, Shape, checked_text, model_errors, native_errors
from inductive_outcome_support import inductive_outcome
from record_layout_support import HARNESS, layout_project, tally_source

from leanc.backends.cbmc import run_cbmc
from leanc.backends.cbmc.unknown_pointers import COMPUTED, TWO_NAMES, pointers_with_two_names
from leanc.foundation.status import Outcome

pytestmark = pytest.mark.usefixtures("needs_clang")

DECLARATIONS = """struct rec { int id; int more[2]; }; union word { int whole; int half[2]; };
static struct rec list[3] = {{100, {101, 102}}, {103, {104, 105}}, {106, {107, 108}}}, (*whole)[3] = &list;
static struct { void *all; int *first; } kept = {&list, (int *)&(list)};
static struct rec (*of_a_literal)[2] = &((struct rec[2]){{103}, {106}});
extern struct rec open[]; struct rec open[2] = {{100, {101, 102}}, {103, {104, 105}}};
static int *cell(void *all, int at) { return (int *)all + at; }
"""
AT_FILE_SCOPE = (
    ("(int *)&list", 100), ("(int *)((char *)&list + 4)", 101), ("&list[1].id", 103), ("list[2].more", 107), ("&(*&list)[1].more[1]", 105), ("(int *)whole", 100),
    ("&(*whole)[2].id", 106), ("kept.first", 100), ("cell(kept.all, 0)", 100), ("cell(&(list), 4)", 104), ("(int *)(&list + 1) - 1", 108),
)
WAYS = (
    ("", (("(int *)&open", 100), ("&open[1].id", 103), ("open[0].more", 101))),
    ("struct rec own[3] = {{100, {101, 102}}, {103, {104, 105}}}; ", (("(int *)&own", 100), ("cell(&__extension__(own), 0)", 100), ("&own[1].id", 103), ("own[0].more + 1", 102), ("(int *)((char *)&own + 4)", 101))),
    ("int own[6] = {100, 101, 102, 103, 104, 105}; ", (("(int *)((char *)&own + 4)", 101), ("own + 3", 103), ("&own[5]", 105), ("*&own", 100))),
    ("union word own[2] = {{.half = {100, 101}}, {.half = {102, 103}}}; ", (("(int *)&own", 100), ("&own[1].whole", 102), ("&own[1].half[1]", 103))),
    ("struct rec (*all)[2] = &(struct rec[2]){{100, {101, 102}}, {103, {104, 105}}}, *one = *all; ", (("(int *)all", 100), ("&one[1].id", 103), ("one->more", 101), ("&(*all)[1].more[1]", 105))),
    ("struct { int only; } own[3] = {{100}, {101}, {102}}; ", (("(int *)&own", 100), ("&own[1].only", 101), ("(int *)(own + 2)", 102))),
)
OF_A_TEXT = (
    'int first = a >> 9; const char *at = first ? (const char *)&"abcdef" : &"abcdef"[3]; (void)(1 / (*at == (first ? 97 : 100)));',
    'int first = a >> 9; const char *text = "abcdef", *at = first ? text + 2 : (const char *)(&"abcdef" + 1) - 3; (void)(1 / (*at == (first ? 99 : 101)));',
)
SAME_MEANING = (
    "int own[4] = {1, 2, 3, 4}; __typeof__(&own) at = &own; int size = sizeof(&own) == 8 && sizeof *&own == 16 && (char *)(&own + 1) - (char *)&own == 16; (void)(1 / (size && (*at)[a] == a + 1));",
    "int own[2][3] = {{1, 2, 3}, {4, 5, 6}}; int (*all)[2][3] = &own, (*row)[3] = &own[1]; (void)(1 / ((*all)[1][a] == (*row)[a]));",
    'const char own[] = "abc"; const char (*all)[4] = &own; (void)(1 / ((*all)[a] == \'a\' + a));',
    "int (*own[2])(int) = {0, 0}, (*(*all)[2])(int) = &own; (void)(1 / ((*all)[a & 1] == 0));",
    "struct { int only; } own[2] = {{1}, {2}}; void *all = &own; (void)(1 / (*(int *)all == 1));",
    "volatile int own[3] = {1, 2, 3}; volatile int *at = (volatile int *)&own; at[a] = 9; (void)(1 / (own[a] == 9));",
    "__builtin_va_list own; __builtin_va_list *at = &own; (void)(1 / (at != 0));",
    "int own[3] = {1, 2, 3}; int at = 0; (void)(1 / ((*(at++, &own))[a] == a + 1 && at == 1));",
    'const char (*all)[4] = &"abc", *text = *all; (void)(1 / (text[a] == \'a\' + a && (*of_a_literal)[a >> 1].id == 103 + (a >> 1) * 3));',
    "int own[3] = {1, 2, 3}, (*all)[3] = a ? &own : 0; if (all) (void)(1 / ((*all)[a] == a + 1));",
)
OUTSIDE = "int own[2] = {0}; int *at = (int *)&own; at[a] = 1;"
A_VARIABLE, A_LITERAL = "struct rec two[2] = {{1, {2, 3}}, {4, {5, 6}}}, (*all)[2] = &two;", "struct rec (*all)[2] = &(struct rec[2]){{1, {2, 3}}, {4, {5, 6}}};"
A_LITERAL_WITHOUT_A_TYPE_NAME = A_LITERAL.replace("&(struct rec[2])", "&(__typeof__(struct rec)[2])")
CHOSEN = """struct rec {{ int id; int more[2]; }};
static unsigned w_first(unsigned n)
{{
    {all}
    struct rec *one = *all;
    int *at = n & 1 ? (int *)all : &one[1].id;
    return *at == (n & 1 ? 1 : 4);
}}
"""
LOOP = """#include "tally.h"
struct rec {{ int id; int more[2]; }};
int tally_below(const int *a, int n, int x)
{{
    int c = 0;
    for (int i = 0; i < n; i++) {{
        c += a[i] < x;
    }}
    {all}
    struct rec *one = *all;
    int *at = &one[1].id;
    if (c == 1) {{
        at = (int *)all;
    }}
    return c + *at - @;
}}
"""
CONTRACT = {"file": "src/tally.c", "line": 6, "invariant": ["0 <= i", "i <= n", "0 <= c", "c <= i"], "assigns": ["i", "c"], "decreases": "n - i"}
AS_A_WHOLE, FIRST_ELEMENT = "object_descriptor(f::1::list!0@1, {})", "object_descriptor(f::1::list!0@1[0], {})"


def _chosen(start: str, ways: tuple[tuple[str, int], ...], *, is_stored: bool) -> list[Shape]:
    stored = "*at = 7; (void)(1 / (*({0}) == (first ? 7 : {1})));" if is_stored else ""
    return [
        Shape(f"{start}int first = a >> 9, *at = first ? {one} : {other}; (void)(1 / (*at == (first ? {value} : {second}))); {stored.format(one, value)}", ("int",))
        for (one, value), (other, second) in permutations(ways, 2)
        if value != second
    ]


@pytest.mark.usefixtures("needs_cbmc")
def test_a_pointer_to_a_whole_array_and_one_to_an_element_use_their_own_element(tmp_path):
    shapes = _chosen("", AT_FILE_SCOPE, is_stored=False) + [shape for start, ways in WAYS for shape in _chosen(start, ways, is_stored=bool(start))]
    shapes += [Shape(code, ("int",)) for code in OF_A_TEXT]
    cases = [(shape, (a,)) for shape in shapes for a in (300, 600)]
    assert native_errors(tmp_path, cases, DECLARATIONS) == [set()] * len(cases)
    as_written = model_errors(tmp_path, cases, DECLARATIONS, as_written=True)
    assert any(ZERO in errors for errors in as_written)
    assert [case for case, errors in zip(cases, model_errors(tmp_path, cases, DECLARATIONS)) if errors] == []


@pytest.mark.usefixtures("needs_cbmc")
def test_the_address_of_an_array_keeps_its_type_its_size_and_its_step(tmp_path):
    cases = [(Shape(code, ("int",)), (a,)) for code in SAME_MEANING for a in (0, 2)]
    assert native_errors(tmp_path, cases, DECLARATIONS) == [set()] * len(cases)
    outside = [(Shape(OUTSIDE, ("int",)), (a,)) for a in (1, 2)]
    assert model_errors(tmp_path, cases + outside, DECLARATIONS) == [set()] * (len(cases) + 1) + [{BOUNDS}]


@pytest.mark.parametrize("code", ["return sizeof(&own);", "va_list more; return (int)sizeof(&more) + take(&more);", "return *&own[1];", "return (int)sizeof *&s->own;"])
def test_only_the_address_of_an_array_variable_that_the_program_uses_is_written_another_way(tmp_path, code):
    text = f"typedef __builtin_va_list va_list; struct s {{ int own[2]; }}; int take(va_list *more); int f(struct s *s) {{ int own[2] = {{0}}; {code} }}\n"
    assert "__typeof__" not in checked_text(tmp_path, text, ()).text


@pytest.mark.parametrize(
    "offsets, is_found",
    [(("0", "4"), True), (("4", "0"), True), (("-4", "unknown"), True), (("0", "0"), False), (("0", "unknown"), False), (("unknown", "unknown"), False)],
)
def test_two_names_of_one_array_are_found_beside_a_known_step(offsets, is_found):
    targets = [AS_A_WHOLE.format(offsets[0]), FIRST_ELEMENT.format(offsets[1]), "unknown"]
    message = {"Pointer": "f::1::at!0@1", "PointsToSet": targets}
    assert pointers_with_two_names([message, {"messageText": "x"}], []) == (["at in f()"] if is_found else [])
    assert pointers_with_two_names([{**message, "Pointer": "{ f::1::at!0@1 }[0]"}], []) == ([f"{COMPUTED} in f()"] if is_found else [])
    assert pointers_with_two_names([{**message, "PointsToSet": [targets[0].replace("list", '"li"'), targets[1].replace("list", '"li["')]}], []) == []


@pytest.mark.usefixtures("needs_cbmc", "needs_layout_tools")
@pytest.mark.parametrize("all_of_it, outcome", [(A_VARIABLE, Outcome.PASS), (A_LITERAL, Outcome.PASS), (A_LITERAL_WITHOUT_A_TYPE_NAME, Outcome.INCONCLUSIVE)])
def test_the_bounded_gate_refuses_what_it_cannot_write_another_way(tmp_path, all_of_it, outcome):
    result = run_cbmc(layout_project(tmp_path, source=tally_source(CHOSEN.format(all=all_of_it), "w_first(count) * 0"), harness=HARNESS))
    assert result.outcome is outcome, result.summary
    assert (TWO_NAMES.format(pointers="at in w_first()") in result.summary) == (outcome is not Outcome.PASS)
    assert ("pointer-of-two-names" in {found.rule_id for found in result.diagnostics}) == (outcome is not Outcome.PASS)


@pytest.mark.usefixtures("needs_toolchain")
@pytest.mark.parametrize("all_of_it, value, outcome", [(A_VARIABLE, "(c == 1 ? 1 : 4)", Outcome.PASS), (A_VARIABLE, "4", Outcome.INCONCLUSIVE), (A_LITERAL_WITHOUT_A_TYPE_NAME, "4", Outcome.INCONCLUSIVE)])
def test_the_inductive_gate_reads_the_element_of_each_name(tmp_path, all_of_it, value, outcome):
    result = inductive_outcome(tmp_path, LOOP.format(all=all_of_it).replace("@", value), CONTRACT)
    assert result.outcome is outcome, result.summary
    assert ("by two names" in result.summary) == (all_of_it is A_LITERAL_WITHOUT_A_TYPE_NAME), result.summary
