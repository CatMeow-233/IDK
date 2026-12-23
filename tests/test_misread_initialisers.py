from __future__ import annotations

import time

import pytest
from enum_operand_support import converted, enum_context
from front_end_words_support import cbmc_agrees, cbmc_disagrees
from record_layout_support import layout_project, tally_source, without_the_operand_conversions

from leanc.backends.cbmc import run_cbmc
from leanc.backends.cbmc.execution import ToolProblem
from leanc.backends.cbmc.gate import OPERAND_AGREEMENT
from leanc.backends.cbmc.operand_conversions import may_compute_differently
from leanc.foundation.status import Outcome
from leanc.rules.initialisers import MISPLACED, MISREAD

TYPES = """union box { unsigned char b[8]; int i; struct { int x, y; } p; };
union cell { int i; long l; char c; };
struct item { int kind; union cell u; int last; };
struct open { int kind; union { int i; char c; }; int last; };
struct inner { int kind; struct { int first; union { char b[4]; int i; }; int last; }; };
struct named { char name[4]; int n; };
typedef unsigned char byte;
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
}
INITIALISERS = [
    "union u { int a[2]; };\nint f(void) { return ((union u){{1, 2}}).a[1]; }", "union u { int a[2]; } v = <%1, 2%>;",
    "union u { int a[2]; };\nint f(void) { union u v; v = (union u){({ int n = 1; n; }), 2}; return v.a[1]; }",
    "union u { int a[2]; };\nint f(void) { return ((union u){1, sizeof(struct q { int z; })}).a[1]; }",
    "union u { int a[2]; };\nint f(void) { return ((union u)<%1, sizeof(struct __attribute__((packed)) <% int z; %>)%>).a[1]; }",
    'struct s { char n[3]; } v[] = {[0] = {"ab"}};', "struct s { int a, b; } v =\n# 4 \"w.h\"\n{.b = 1};",
]
MANY = 200_000
SCAN_BUDGET_S = 20
LONG_TEXTS = [f"union u {part * MANY}" for part in ("){", "= ", "{[0]", ", .a", "a : ", "({ ", "? ", "struct ", "){struct ")]
OTHER_CODE = [
    "union cell { int i; long l; };\nint f(union cell *c) { if (c) { return c->i; } return 0; }",
    'int f(int a) { int b[] = {a, 2}; const char *s = "{ .a = union"; return b[1] + s[0]; }',
    "union u { int a; };\nint f(struct s *p) { if (p) { struct s *q = p; if (q) { return 1; } } return 0; }",
    "union u { int a; };\nvoid f(int a) { a++; ((void) sizeof ((a) ? 1 : 0), __extension__ ({ if (a) ; else g(a); })); }",
]


def _program(case: tuple[str, str, str]) -> str:
    declared, initialiser, value = case
    return PROBE.format(types=TYPES, declared=declared, initialiser=initialiser, value=value)


@pytest.mark.usefixtures("needs_cbmc", "needs_clang")
@pytest.mark.parametrize("name", MISREAD_BY_CBMC)
def test_an_initialiser_cbmc_reads_otherwise_is_refused(tmp_path, name):
    text = _program(MISREAD_BY_CBMC[name])
    assert may_compute_differently(text)
    problem, _ = converted(enum_context(tmp_path), text)
    assert isinstance(problem, ToolProblem) and problem.outcome is Outcome.ERROR
    assert MISREAD.format(code=MISREAD_BY_CBMC[name][1]) in problem.summary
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
def test_a_neighbour_cbmc_reads_as_clang_does_is_accepted(tmp_path, name):
    text = _program(READ_ALIKE[name])
    result, runs = converted(enum_context(tmp_path), text)
    assert result == text, result
    assert len(runs) == 1
    assert cbmc_agrees(tmp_path, text)


@pytest.mark.parametrize("text", INITIALISERS)
def test_a_text_with_such_an_initialiser_is_recognised(text):
    assert may_compute_differently(text)


@pytest.mark.parametrize("text", OTHER_CODE)
def test_a_text_without_such_an_initialiser_starts_no_compiler(text):
    assert not may_compute_differently(text)


@pytest.mark.parametrize("text", LONG_TEXTS)
def test_a_long_line_is_judged_within_the_budget(text):
    started = time.perf_counter()
    may_compute_differently(text)
    assert time.perf_counter() - started < SCAN_BUDGET_S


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
