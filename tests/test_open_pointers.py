from __future__ import annotations

import pytest
from clang_tree_support import UNIT, syntax_tree

from leanc.backends.cbmc.unknown_pointers import pointers_the_harness_leaves_open
from leanc.rules.clang_nodes import Unit

DECLARATIONS = """
typedef unsigned long size_t; void *malloc(size_t); void *memcpy(void *, const void *, size_t);
void __CPROVER_assume(_Bool); _Bool __CPROVER_same_object(const void *, const void *); size_t __CPROVER_POINTER_OFFSET(const void *);
typedef struct { int *cell; int count; } view; extern view shared; void opened(view *);
int nondet_int(void); size_t nondet_size_t(void); int *nondet_pointer(void); view nondet_view(void);
static int first[2], second[2];
static _Bool is_valid(const view *v) { return v->cell == first && v->count == 2; }
static _Bool is_same(const int *p, const int *q) { return p == q; }
"""
EITHER = "__CPROVER_assume({0} == first || {0} == second);"
EITHER_P, EITHER_CELL = EITHER.format("p"), EITHER.format("v.cell")
LEFT_OPEN = {
    "without a value": (f"int *p; {EITHER_P}", ["p"]),
    "a value of the harness input": (f"const int *p = nondet_pointer(); {EITHER_P}", ["p"]),
    "assigned a value of the harness input": (f"int *p; p = nondet_pointer(); {EITHER_P}", ["p"]),
    "in a record": (f"view v; {EITHER_CELL}", ["v"]),
    "in a record of the harness input": (f"view v = nondet_view(); {EITHER_CELL}", ["v"]),
    "beside a number with a value": (f"view v; v.count = 2; {EITHER_CELL}", ["v"]),
    "in an array of records": (f"view v[2]; {EITHER.format('v[1].cell')}", ["v"]),
    "assigned on one path": (f"int *p; if (nondet_int()) p = first; {EITHER_P}", ["p"]),
    "assigned on the other path": (f"int *p; if (nondet_int()) first[0] = 1; else p = first; {EITHER_P}", ["p"]),
    "assigned to later": (f"int *p; {EITHER_P} p = first;", ["p"]),
    "at an index without a value": ("int k = nondet_int(); int *p; __CPROVER_assume(0 <= k && k < 2 && p == &first[k]);", ["p"]),
    "told only what it is not": ("int *p; __CPROVER_assume(p != first);", ["p"]),
    "in a predicate": ("int *p; __CPROVER_assume(is_same(p, first));", ["p"]),
    "in a predicate that is compared": ("int *p; __CPROVER_assume(is_same(p, first) == 1);", ["p"]),
    "in a predicate about a record": ("view v; __CPROVER_assume(is_valid(&v));", ["v"]),
    "in a question about its object": (
        "int *p; __CPROVER_assume(__CPROVER_POINTER_OFFSET(p) == 0 && __CPROVER_same_object(p, first));", ["p"],
    ),
    "beside one with a value": ("int *p, *q = first; __CPROVER_assume(p == q || p == second);", ["p"]),
    "two of them": ("int *p, *q; __CPROVER_assume(p == first || q == first);", ["p", "q"]),
    "in an integer": (
        "size_t a = nondet_size_t(); __CPROVER_assume(a == (size_t)first || a == (size_t)second); *(int *)a = 1;", ["a pointer made from an integer"],
    ),
}
WITH_A_VALUE = {
    "from its declaration": f"int *p = nondet_int() ? first : second; {EITHER_P}",
    "from an assignment": f"int *p; p = nondet_int() ? first : second; {EITHER_P}",
    "assigned on both paths": f"int *p; if (nondet_int()) p = first; else p = second; {EITHER_P}",
    "declared and assigned on one path": f"if (nondet_int()) {{ int *p; p = first; {EITHER_P} }}",
    "in a record": f"view v; v.cell = first; {EITHER_CELL}",
    "from another record": f"view v, w = {{first, 1}}; v = w; {EITHER_CELL}",
    "from a function": f"view v; opened(&v); {EITHER_CELL}",
    "through its address": f"view v, *u = &v; u->cell = first; {EITHER_CELL}",
    "copied into it": f"int *p, *q = first; memcpy(&p, &q, sizeof p); {EITHER_P}",
    "from a direct comparison": "view v = nondet_view(); __CPROVER_assume(v.count > 0 && v.cell == first);",
    "from a direct comparison with a pointer": "int *p, *q = first; __CPROVER_assume(p == q);",
    "from its storage": f"static int *p; {EITHER_P}",
    "beside a number without a value": "int *p = first; int n; __CPROVER_assume(n == 1 || p == second);",
    "beside a pointer that no assumption reads": f"int *p = first, *q; {EITHER_P} q = p;",
    "beside an object without a value": "int cell, *p = nondet_int() ? first : &cell; __CPROVER_assume(p == first || p == &cell);",
    "beside an object without a value in a predicate": "int cell, *p = first; __CPROVER_assume(!is_same(p, &cell));",
    "from an integer that no assumption reads": "int *p = (int *)nondet_size_t(); p = first; __CPROVER_assume(nondet_int() > 0);",
}
NOT_FOUND = {
    "in a block of the heap": f"view *v = malloc(sizeof *v); if (!v) return 0; {EITHER.format('v->cell')}",
    "behind a pointer": f"view w, *v = &w; {EITHER.format('v->cell')}",
    "in an object of another file": EITHER.format("shared.cell"),
}


def _left_open(tmp_path, statements: str) -> list[str]:
    text = f"{DECLARATIONS}int main(void) {{ {statements} return 0; }}\n"
    return pointers_the_harness_leaves_open(Unit(UNIT, syntax_tree(tmp_path, text)))


@pytest.mark.parametrize(("statements", "names"), LEFT_OPEN.values(), ids=LEFT_OPEN)
def test_a_pointer_that_only_an_assumption_chooses_is_left_open(tmp_path, statements, names):
    assert _left_open(tmp_path, statements) == [f"{name} in main()" for name in names]


@pytest.mark.parametrize("statements", WITH_A_VALUE.values(), ids=WITH_A_VALUE)
def test_a_pointer_with_a_value_is_not_left_open(tmp_path, statements):
    assert _left_open(tmp_path, statements) == []


@pytest.mark.parametrize("statements", NOT_FOUND.values(), ids=NOT_FOUND)
def test_a_pointer_outside_the_variables_of_the_harness_is_not_found(tmp_path, statements):
    assert _left_open(tmp_path, statements) == []
