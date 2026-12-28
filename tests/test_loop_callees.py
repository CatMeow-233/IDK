from __future__ import annotations

import pytest
from clang_tree_support import syntax_tree

from leanc.rules.clang_nodes import Unit
from leanc.rules.loop_callees import functions_loops_may_run, functions_main_may_run

LOOPING = "looping.c"
OTHER = "other.c"
CALLEES = """\
int outside(int k);
static int inner(int k) { return k + 1; }
static int middle(int k) { return inner(k); }
static int unused(int k) { return k; }
static int again(int k) { return k > 0 ? again(k - 1) : 0; }
static int (*const table[1])(int) = {unused};
"""
BODIES = [
    ("while (n > 0) { n = middle(n) - 2; }", {"middle", "inner"}),
    ("for (int i = inner(0); i < n; i++) { n--; }", {"inner"}),
    ("do { n = outside(n); } while (again(n));", {"outside", "again"}),
    ("while (n > 0) { while (inner(n)) { n--; } }", {"inner"}),
    ("while (n > 0) { n -= (int)sizeof(inner(n)); }", set()),
    ("n = middle(n); while (n > 0) { n--; }", set()),
    ("while (n > 0) { n = table[0](n); }", {"unused"}),
    ("int (*f)(int) = inner; while (n > 0) { n = f(n); }", {"unused", "inner"}),
    ("while (n > 0) { n = (n > 3 ? inner : again)(n); }", {"unused", "inner", "again"}),
]


def unit(tmp_path, name: str, text: str) -> Unit:
    return Unit(name, syntax_tree(tmp_path, text, name))


@pytest.mark.parametrize(("body", "expected"), BODIES)
def test_functions_that_a_loop_may_run(tmp_path, body, expected):
    looping = unit(tmp_path, LOOPING, f"{CALLEES}int f(int n)\n{{\n{body}\nreturn n;\n}}\n")
    assert functions_loops_may_run([looping], [LOOPING]) == expected


def test_a_callee_defined_in_another_source_is_followed(tmp_path):
    looping = unit(tmp_path, LOOPING, "int step(int n);\nint f(int n) { while (n > 0) { n = step(n); } return n; }\n")
    other = unit(tmp_path, OTHER, "static int less(int n) { return n - 1; }\nint step(int n) { return less(n); }\n")
    assert functions_loops_may_run([looping, other], [LOOPING]) == {"step", "less"}


def test_loops_of_the_harness_are_not_contracted_loops(tmp_path):
    looping = unit(tmp_path, LOOPING, "int f(int n) { return n; }\n")
    harness = unit(tmp_path, OTHER, "static int input(void) { return 1; }\nint main(void) { while (input()) { } return 0; }\n")
    assert functions_loops_may_run([looping, harness], [LOOPING]) == frozenset()


def test_main_may_run_what_it_calls_and_every_function_whose_address_is_kept(tmp_path):
    called = unit(tmp_path, LOOPING, f"{CALLEES}int f(int n) {{ return middle(n); }}\nint g(int n) {{ return again(n); }}\n")
    harness = unit(tmp_path, OTHER, "int f(int n);\nint main(void) { return f(1); }\n")
    assert functions_main_may_run([called, harness]) == {"main", "f", "middle", "inner", "unused"}
