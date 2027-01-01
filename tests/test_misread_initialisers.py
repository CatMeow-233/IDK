from __future__ import annotations

import pytest
from enum_operand_support import converted, enum_context
from front_end_words_support import cbmc_agrees, cbmc_disagrees
from record_layout_support import layout_project, tally_source, without_the_operand_conversions
from union_support import leave_unions_as_written

from leanc.backends.cbmc import run_cbmc
from leanc.backends.cbmc.execution import ToolProblem
from leanc.backends.cbmc.gate import OPERAND_AGREEMENT
from leanc.foundation.status import Outcome
from leanc.rules.initialisers import BEHIND_AN_UNNAMED_BIT_FIELD, MISPLACED, MISREAD, REPEATED, REPLACED

TYPES = """union box { unsigned char b[8]; int i; struct { int x, y; } p; };
union cell { int i; long l; char c; };
struct item { int kind; union cell u; int last; };
struct open { int kind; union { int i; char c; }; int last; };
struct inner { int kind; struct { int first; union { char b[4]; int i; }; int last; }; };
struct named { char name[4]; int n; };
typedef unsigned char byte;
struct pair { int x, y; };
struct held { struct pair p; int n; };
struct row { int a[1001]; };
struct sheet { int kind; struct row in; int last; };
struct pairs { struct pair a[1001]; };
struct page { char t[1001]; int n; };
union hole { unsigned : 8; int value; };
enum mark { UNSET, SET };
struct holes { int kind; union { unsigned : 0; int j; }; int last; };
"""
PROBE = "{types}static {declared} = {initialiser};\nstatic long probe(void)\n{{\n    return {value};\n}}\n"
MISREAD_BY_CBMC = {
    "elements_without_their_braces": ("union box v", "{1, 9}", "v.b[1]"),
    "after_the_element_a_designator_names": ("union box v", "{.b[1] = 1, 9}", "v.b[2]"),
    "after_a_union_a_designator_enters": ("struct item v", "{1, .u.i = 300, 3}", "v.last"),
    "two_members_of_one_union": ("union cell v", "{.l = -1, .c = 5}", "v.i"),
    "union_of_an_outer_list": ("struct { union box u; int last; } v", "{1, 9}", "v.u.b[1]"),
    "digraphs": ("union box v", "<% 1, 9 %>", "v.b[1]"),
    "structure_that_starts_with_an_unnamed_bit_field": ("union { struct { unsigned : 9; unsigned n; } s; long l; } v", "{.s = 45}", "v.s.n"),
    "array_of_a_union_filled_twice": ("struct { union { byte a[4], b[4]; } u; } v", "{.u.b[3] = 34, .u = 35}", "v.u.a[3]"),
    "part_of_a_string": ("char v[1][4]", '{[0] = "abc", [0] = 41, 42}', "v[0][2]"),
    "union_in_an_unnamed_structure": ("struct inner v", "{1, .b = {1, 2}, 5}", "v.last"),
    "part_of_a_string_in_braces": ("struct { byte s[4]; } v", '{.s = {"abc"}, .s = 41, 42}', "v.s[2]"),
    "part_of_a_string_of_a_braced_record": ("struct named v[1]", '{{"abc", 2}, [0] = 41}', "v[0].name[2]"),
    "part_of_a_string_in_a_record": ("struct { char name[4]; int n; } v[1]", '{{"abc", 2}, [0] = 41, 42}', "v[0].name[2]"),
}
STRING_AFTER_A_CHARACTER = {
    "in_the_next_member": ("struct { char tag[2], name[3]; } v", "{.tag[1] = 'x', \"ab\"}", "v.name[0]", '"ab"'),
    "in_the_next_element": ("byte v[2][3]", '{[0][2] = 1, ("ab")}', "v[1][0]", '("ab")'),
    "in_a_pointer": ("struct { char tag[2]; const char *name; } v", "{.tag[1] = 'x', \"ab\"}", "v.name != 0", '"ab"'),
    "after_a_string": ("struct { char tag[3], name[3]; } v", '{"ab", .tag[2] = 1, "cd"}', "v.name[0]", '"cd"'),
}
FILLED_FROM_OUTSIDE = ("union { byte a[2]; int i; } v[2]", "{[1] = {.a = {[1] = 12}}, [1] = 13}", "v[1].a[1]")
IN_A_FUNCTION = """{types}static struct pair pairs[2] = {{{{1, 2}}, {{3, 4}}}};
static struct pair made(int k) {{ struct pair r = {{k, k + 1}}; return r; }}
static union cell cells[2] = {{{{1}}, {{2}}}};
static long probe(void)
{{
    int n = 7;
    {declared} = {initialiser};
    return ({value}) + n + pairs[0].x + made(0).x + cells[0].i;
}}
"""
FIRST_VALUE_REPEATED = {
    "values_of_a_long_array": ("struct row v", "{1, 2}", "v.a[5]"),
    "a_long_array_with_a_name": ("struct row v", "{.a = 1}", "v.a[5]"),
    "a_later_element_with_a_name": ("struct row v", "{1, .a[5] = 2}", "v.a[6]"),
    "a_first_value_that_is_replaced": ("struct row v", "{1, .a[0] = 0}", "v.a[5]"),
    "a_zero_that_is_replaced": ("struct row v", "{0, .a = 5}", "v.a[6]"),
    "a_negative_zero": ("struct { double a[1001]; } v", "{-0.0}", "__builtin_signbit(v.a[5]) != 0"),
    "a_member_behind_another": ("struct sheet v", "{7, 1, 2}", "v.in.a[5]"),
    "a_member_behind_the_address_of_an_array": ("struct { struct pair (*all)[2]; int a[1001]; } v", "{&pairs, 1}", "v.a[5]"),
    "a_member_without_braces": ("struct sheet v[2]", "{[1].in.a = 1, 2}", "v[1].in.a[5]"),
    "the_second_row": ("int v[2][1001]", "{{1}, 2}", "v[1][5]"),
    "a_row_with_an_index": ("int v[2][1001]", "{[1] = 1}", "v[1][5]"),
    "structures": ("struct pairs v", "{1, 2, 3}", "v.a[5].x"),
    "characters": ("struct page v", "{'a', 'b'}", "v.t[5]"),
    "the_second_of_two_long_arrays": ("struct { int a[1001], b[1001]; } v", "{0, .b = 1}", "v.b[5]"),
    "an_enumerator": ("struct { enum mark a[1001]; } v", "{SET}", "v.a[5]"),
}
FIRST_VALUE_FROM_OUTSIDE = {
    "an_element_of_a_braced_member": ("struct sheet v", "{.in = {1}, .in.a[0] = 0}", "v.in.a[5]", "{1}"),
    "a_long_array_with_empty_braces": ("struct sheet v", "{.in.a = {}, .in.a = 4}", "v.in.a[5]", "{}"),
    "a_member_of_an_empty_element": ("struct sheet v[2]", "{[1] = {}, [1].in.a = 4}", "v[1].in.a[5]", "{}"),
}
WHOLE_VALUE_REPLACED_IN_PART = {
    "a_member_of_an_element": ("struct held v", "{.p = pairs[0], .p.y = n}", "v.p.x * 100 + v.p.y * 10", "pairs[0]"),
    "an_element_of_the_list": ("struct pair v[2]", "{pairs[0], [0].y = n}", "v[0].x * 100 + v[0].y * 10", "pairs[0]"),
    "a_member_of_a_result": ("struct held v", "{.p = made(3), .p.y = n}", "v.p.x * 100 + v.p.y * 10", "made(3)"),
    "a_member_in_a_union": ("struct { union { long l; struct pair p; } u; } v", "{.u.p = pairs[1], .u.p.y = n}", "v.u.p.x * 100 + v.u.p.y * 10", "pairs[1]"),
}
FIRST_VALUE_OF_A_HOLE = {
    "in_braces": ("union hole v", "{300}", "v.value", "{300}"),
    "in_a_structure": ("struct holes v", "{1, {300}, 2}", "v.j", "{300}"),
    "without_braces": ("struct holes v", "{1, 300, 2}", "v.j", "300"),
    "in_a_literal": ("int v", "(union hole){300}.value", "v", "{300}"),
}
SET_ELSEWHERE_BY_CBMC = {
    **{name: (case, REPEATED, case[1]) for name, case in FIRST_VALUE_REPEATED.items()},
    **{name: (tuple(case), REPEATED, given) for name, (*case, given) in FIRST_VALUE_FROM_OUTSIDE.items()},
    **{name: (tuple(case), REPLACED, whole) for name, (*case, whole) in WHOLE_VALUE_REPLACED_IN_PART.items()},
    **{f"hole_{name}": (tuple(case), BEHIND_AN_UNNAMED_BIT_FIELD, given) for name, (*case, given) in FIRST_VALUE_OF_A_HOLE.items()},
}
SHARED_BUT_READ_ALIKE = {
    "structure_without_its_braces": ("union box v", "{.p = 5}", "v.p.x * 10 + v.p.y"),
    "members_of_two_depths": ("struct { union { struct { union box u; int n; } s; int i; } o; } v", "{.o.s.u.i = 1, .o.s.n = 2}", "v.o.s.u.i * 10 + v.o.s.n"),
    "one_element_without_its_braces": ("union box v", "{7}", "v.b[0]"),
    "member_of_an_unnamed_union_then_the_next": ("struct open v", "{.c = 4, 5}", "v.c * 10 + v.last"),
}
READ_ALIKE = {
    "first_member": ("union cell v", "{5}", "v.i"),
    "other_member": ("union cell v", "{.l = 0x100000002}", "v.l + v.i"),
    "zero": ("union box v", "{0}", "v.b[7] + v.p.y"),
    "no_value": ("struct item v[2]", "{{}, {.u = {}}}", "v[1].u.i"),
    "braces_of_its_own": ("struct item v", "{1, {.c = 5}, 3,}", "v.u.c * 10 + v.last"),
    "array_with_its_braces": ("union box v", "{{1, 2, 3}}", "v.b[2] * 10 + v.b[1]"),
    "record_with_its_braces": ("union box v", "{.p = {1, 2}}", "v.p.x * 10 + v.p.y"),
    "members_a_designator_enters": ("struct { int kind; union box u; int last; } v", "{.u.p.x = 1, .u.p.y = 2, .last = 3}", "v.u.p.y * 10 + v.last"),
    "unnamed_union": ("struct open v[2]", "{[1] = {.kind = 1, .c = 5}, [0] = {1, 2, 3}}", "v[1].c * 100 + v[0].i * 10 + v[0].last"),
    "unnamed_union_in_old_syntax": ("struct open v", "{c: 4, last: 5}", "v.c * 10 + v.last"),
    "structure_in_an_unnamed_union": ("union { struct { int a, b; }; long l; } v", "{.b = 2, .a = 1}", "v.a * 10 + v.b"),
    "string_in_a_union": ("union { char s[4]; int i; } v", '{.s = "ab"}', "v.s[1] + v.s[2]"),
    "replaced_member_beside_a_string": ("struct { struct { int a, b; } p; char s[3]; } v", '{{1, 2}, {"ab"}}', "v.p.b * 1000 + v.s[1]"),
    "member_named_twice_beside_a_string": ("struct { const char *name; int n; } v", '{.name = "ab", .n = 1, .n = 3}', "v.n + v.name[1]"),
    "pointer_named_twice": ("const char *v[2]", '{[0] = "ab", [1] = "cd", [0] = "ef"}', "v[0][1] * 1000 + v[1][0]"),
    "string_named_twice": ("struct named v", '{.name = "abc", .name = "x"}', "v.name[0] + v.name[1]"),
    "character_of_a_string": ("struct named v", "{.name = \"abc\", .name[0] = 'x', 'y', .n = 7}", "v.name[0] * 1000 + v.name[1] + v.name[2]"),
    "string_replaced_in_braces": ("struct named v", "{.name = \"abc\", .name = {'x'}}", "v.name[0] + v.name[1]"),
    "string_after_a_string": ("struct { char tag[2], name[3]; } v[2]", '{[1].tag = "x", "ab", [0] = {{1, 2}, "cd"}}', "v[1].name[0] * 1000 + v[0].name[1]"),
    "each_string_once": ("char v[3][3]", '{[1] = "ab", "c", [0] = "de"}', "v[2][0] + v[2][1] + v[0][1]"),
    "long_array_with_its_braces": ("struct sheet v", "{7, {{1, 2}}, 3}", "v.in.a[1] * 100 + v.in.a[5] * 10 + v.last"),
    "long_array_of_zeros": ("struct pairs v[2]", "{0}", "v[1].a[5].x"),
    "long_array_that_starts_with_zero": ("struct row v", "{0, 1, .a[7] = 2}", "v.a[1] * 100 + v.a[5] * 10 + v.a[7]"),
    "structures_that_start_with_zero": ("struct pairs v", "{0, 2, 3}", "v.a[0].y * 100 + v.a[1].x * 10 + v.a[5].y"),
    "long_array_that_starts_with_the_character_zero": ("struct page v", r"{'\0', 'b'}", "v.t[1] * 100 + v.t[5]"),
    "long_array_that_starts_with_an_enumerator": ("struct row v", "{UNSET, SET}", "v.a[1] * 100 + v.a[5]"),
    "member_beside_a_long_array_of_zeros": ("struct { struct page p; int last; } v", "{.p = {0}, .p.n = 3, .last = 1}", "v.p.t[5] * 100 + v.p.n * 10 + v.last"),
    "elements_of_a_long_array_by_name": ("struct sheet v", "{.in.a[1] = 1, 2, .last = 3}", "v.in.a[2] * 100 + v.in.a[5] * 10 + v.last"),
    "element_of_a_row_by_index": ("int v[2][1001]", "{[1][0] = 1, 2}", "v[1][1] * 10 + v[1][5]"),
    "long_array_on_its_own": ("struct pair v[1001]", "{1, 2, 3}", "v[1].x * 100 + v[5].y"),
    "a_thousand_elements": ("struct { int a[1000]; } v", "{1, 2}", "v.a[1] * 100 + v.a[5]"),
    "string_in_a_long_array": ("struct page v", '{"ab", 3}', "v.t[1] * 100 + v.t[5] * 10 + v.n"),
    "list_replaced_in_part": ("struct held v", "{.p = {1, 2}, .p.y = 3}", "v.p.x * 10 + v.p.y"),
    "empty_element_filled_in_part": ("struct sheet v[2]", "{[1] = {}, [1].in.a[1] = 4, 5}", "v[1].in.a[2] * 10 + v[1].in.a[5]"),
    "whole_value_replaced_as_a_whole": ("struct held v", "{.p = {1, 2}, .p = {3}}", "v.p.x * 10 + v.p.y"),
    "named_member_behind_a_hole": ("struct holes v", "{1, {.j = 300}, 2}", "v.j + v.last"),
    "nothing_for_a_hole": ("union hole v", "{}", "v.value"),
    "named_member_of_an_element_behind_a_hole": ("union hole v[2]", "{[1].value = 300}", "v[1].value"),
    "named_bit_field_at_the_start": ("union { unsigned low : 4; int value; } v", "{5}", "v.low"),
}


def _program(case: tuple[str, str, str], probe: str = PROBE) -> str:
    declared, initialiser, value = case
    return probe.format(types=TYPES, declared=declared, initialiser=initialiser, value=value)


@pytest.mark.usefixtures("needs_cbmc", "needs_clang")
@pytest.mark.parametrize("name", MISREAD_BY_CBMC)
def test_an_initialiser_cbmc_reads_otherwise_is_refused(tmp_path, name):
    text = _program(MISREAD_BY_CBMC[name])
    problem, _ = converted(enum_context(tmp_path), text)
    assert isinstance(problem, ToolProblem) and problem.outcome is Outcome.ERROR
    assert MISREAD.format(code=MISREAD_BY_CBMC[name][1]) in problem.summary
    assert cbmc_disagrees(tmp_path, text)


@pytest.mark.usefixtures("needs_cbmc", "needs_clang")
@pytest.mark.parametrize("name", SET_ELSEWHERE_BY_CBMC)
def test_a_value_cbmc_stores_elsewhere_ends_the_gate(tmp_path, name):
    case, why, code = SET_ELSEWHERE_BY_CBMC[name]
    text = _program(case, IN_A_FUNCTION)
    problem, _ = converted(enum_context(tmp_path), text)
    assert isinstance(problem, ToolProblem) and problem.outcome is Outcome.INCONCLUSIVE, problem
    assert why.format(code=code) in problem.summary
    assert cbmc_disagrees(tmp_path, text)


@pytest.mark.usefixtures("needs_cbmc", "needs_clang")
def test_a_union_with_its_own_braces_that_a_later_value_enters_is_refused(tmp_path):
    text = _program(FILLED_FROM_OUTSIDE)
    problem, _ = converted(enum_context(tmp_path), text)
    assert isinstance(problem, ToolProblem) and MISREAD.format(code="{.a = {[1] = 12}}") in problem.summary
    assert cbmc_disagrees(tmp_path, text)


@pytest.mark.usefixtures("needs_cbmc", "needs_clang")
@pytest.mark.parametrize("name", STRING_AFTER_A_CHARACTER)
def test_a_string_clang_stores_after_a_designated_character_is_refused(tmp_path, name):
    *case, string = STRING_AFTER_A_CHARACTER[name]
    text = _program(tuple(case))
    problem, _ = converted(enum_context(tmp_path), text)
    assert isinstance(problem, ToolProblem) and MISPLACED.format(code=string) in problem.summary
    assert cbmc_disagrees(tmp_path, text)


@pytest.mark.usefixtures("needs_cbmc", "needs_clang")
@pytest.mark.parametrize("name", SHARED_BUT_READ_ALIKE)
def test_a_union_that_shares_its_braces_is_refused_even_where_cbmc_reads_it_alike(tmp_path, name):
    text = _program(SHARED_BUT_READ_ALIKE[name])
    problem, _ = converted(enum_context(tmp_path), text)
    assert isinstance(problem, ToolProblem)
    assert cbmc_agrees(tmp_path, text)


@pytest.mark.usefixtures("needs_cbmc", "needs_clang")
@pytest.mark.parametrize("name", READ_ALIKE)
def test_a_neighbour_cbmc_reads_as_clang_does_is_accepted(tmp_path, monkeypatch, name):
    text = _program(READ_ALIKE[name])
    with_unions_apart, _ = converted(enum_context(tmp_path / "apart"), text)
    leave_unions_as_written(monkeypatch)
    result, runs = converted(enum_context(tmp_path / "as_written"), text)
    assert result == text != with_unions_apart, result
    assert len(runs) == 1
    assert cbmc_agrees(tmp_path, text) and cbmc_agrees(tmp_path, with_unions_apart)


@pytest.mark.usefixtures("needs_cbmc", "needs_layout_tools")
@pytest.mark.parametrize("name", ["elements_without_their_braces", "part_of_a_string"])
def test_the_bounded_gate_never_passes_with_a_misread_initialiser(tmp_path, monkeypatch, name):
    declared, initialiser, value = MISREAD_BY_CBMC[name]
    wrong = {"elements_without_their_braces": 9, "part_of_a_string": 0}[name]
    source = tally_source(f"{TYPES}static const {declared} = {initialiser};", f"({value} == {wrong} ? 9 : 1)")
    res = run_cbmc(layout_project(tmp_path / "refused", source=source))
    assert res.outcome is Outcome.ERROR, res.summary
    assert MISREAD.format(code=initialiser) in res.details[OPERAND_AGREEMENT.detail_key]
    without_the_operand_conversions(monkeypatch)
    assert run_cbmc(layout_project(tmp_path / "as-written", source=source)).outcome is Outcome.PASS


@pytest.mark.usefixtures("needs_cbmc", "needs_layout_tools")
@pytest.mark.parametrize("wrong, index", [(1, 9), (0, 1)])
def test_neither_a_success_nor_a_counterexample_comes_from_a_repeated_value(tmp_path, wrong, index):
    source = tally_source(f"{TYPES}static const struct row v = {{1}};", f"(v.a[5] == {wrong} ? {index} : {10 - index})")
    result = run_cbmc(layout_project(tmp_path, source=source))
    assert result.outcome is Outcome.INCONCLUSIVE, result.summary
    assert REPEATED.format(code="{1}") in result.summary and not result.failures
