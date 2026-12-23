from __future__ import annotations

import subprocess

import pytest

from leanc.backends.c_interface import AST_DUMP_FLAGS
from leanc.lang.clang_ast import PLACE_KEY, placed_declarations
from leanc.rules.unmodelled_c import BIT_FIELD, UNFIXED_ORDER, VOLATILE_DROPPED, unmodelled_code
from leanc.toolchain.tools import find_clang

UNIT = "unit.c"
OTHER_UNIT = "other.c"
DECLARATIONS = """\
#include <assert.h>
#include <errno.h>
#include <string.h>
static int next(int *p) { *p = *p + 1; return *p; }
static int doubled(int a) { int twice = a; twice += a; return twice; }
static int read(const int *p) { assert(p); return *p; }
static int noted(int a) { static int last; last = a; return a; }
static int through(int a) { return noted(a); }
int outside(int a);
extern int shared; extern volatile int device;
struct queue { int *items; int data[4]; int top; struct queue *rest; };
struct flags { unsigned mode : 3; int plain; };
typedef struct { unsigned low : 4; } nibble;
static int buffer[8]; static int count;
"""
EVERYTHING_COMMUTES = {
    "readers": "int f(int a) { return doubled(a) + doubled(a) * read(&a); }",
    "recursion beside an element": "int f(const int *a, int n) { return n ? a[n - 1] + f(a, n - 1) : 0; }",
    "steps of separate indices": "void f(int *d, int *s) { int i = 0, j = 0; d[i++] = s[j++]; *d++ = *s++; }",
    "a step of another member": "void f(struct queue *q, int v) { q->items[q->top++] = v; q->data[q->top++] = v; }",
    "a step of a global index": "void f(int v) { buffer[count++] = v; }",
    "one changing call": "int f(int *p, int a) { *p = outside(a); return outside(a) + a; }",
    "changing calls in a fixed order": "int f(int a) { return outside(a) && outside(a) ? outside(1) : (outside(2), outside(3)); }",
    "an added result": "int f(int a) { int sum = 0; sum += next(&sum); return sum; }",
    "library readers": "int f(const char *s, const char *t) { return (int)(strlen(s) + strlen(t)) + strcmp(s, t); }",
    "a local array": "int f(int a) { int t[3] = {a, doubled(a), 1}; return t[0] + t[1] + doubled(t[2]); }",
    "errno": "int f(int a) { errno = outside(a); return errno + a; }",
    "a size": "int f(int a) { return (int)sizeof(a++ + a++); }",
    "bit-fields nobody uses": "int f(struct flags *p) { struct queue q = {0}; return p == 0 && q.top; }",
    "a volatile pointer": "int f(int *volatile *p) { int *volatile q = *p; return *q; }",
}
PARTS_THAT_CLASH = {
    "a variable beside a call that steps it": "int f(int a) { int x = a; return x + next(&x); }",
    "two calls that step a variable": "int f(int a) { return doubled(a) + 10 * next(&a) + next(&a); }",
    "arguments": "int f(int (*g)(int, int), int a) { return g(next(&a), next(&a)); }",
    "an index and a value": "void f(int a) { buffer[next(&a)] = next(&a); }",
    "initializers": "int f(int a) { int t[2] = {next(&a), next(&a)}; return t[0]; }",
    "calls through a pointer": "int f(int (*g)(int)) { return g(1) + g(2); }",
    "calls of a function without a body": "int f(int a) { return outside(a) - outside(a); }",
    "a global beside a call without a body": "int f(int a) { return shared + outside(a); }",
    "calls that change a static variable": "int f(int a) { return through(a) - through(a + 1); }",
    "steps of one variable": "int f(int a) { return a++ + a++; }",
    "a step of the assigned variable": "int f(int a) { a = a++ + 1; return a; }",
    "a step beside a read through a pointer": "int f(int *p) { return *p + (*p)++; }",
    "a member and its step": "int f(struct queue *q) { return q->top++ + q->top; }",
    "an assignment beside a reader": "int f(int *p) { return read(p) + (*p = 3); }",
}
USED_BIT_FIELDS = {
    "a member access": ("int f(struct flags *p) { return p->mode; }", "mode"),
    "a positional initializer": ("int f(int a) { struct flags x = {a, 1}; return x.plain; }", "mode"),
    "a designated initializer": ("int f(int a) { struct flags t[1] = {{.mode = a}}; return t[0].plain; }", "mode"),
    "an unnamed record": ("int f(int a) { nibble x = {a}; return sizeof x; }", "low"),
}


def _syntax_tree(tmp_path, text: str, name: str = UNIT) -> list[dict]:
    (tmp_path / name).write_text(text)
    proc = subprocess.run([find_clang(), "-w", "-std=c17", *AST_DUMP_FLAGS, name], cwd=tmp_path, capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr
    return [node for node in placed_declarations(proc.stdout) if node[PLACE_KEY][0] == name]


def _found(tmp_path, code: str) -> list[tuple[str, str]]:
    text = DECLARATIONS + code + "\n"
    found = unmodelled_code({UNIT: _syntax_tree(tmp_path, text)})
    return [(text[: item.offset].count("\n") + 1, item.problem) for item in found]


@pytest.mark.parametrize("code", EVERYTHING_COMMUTES.values(), ids=EVERYTHING_COMMUTES)
def test_code_with_one_meaning_is_not_reported(tmp_path, needs_clang, code):
    assert _found(tmp_path, code) == []


@pytest.mark.parametrize("code", PARTS_THAT_CLASH.values(), ids=PARTS_THAT_CLASH)
def test_parts_whose_order_matters_are_reported_at_their_line(tmp_path, needs_clang, code):
    last_line = DECLARATIONS.count("\n") + 1
    assert set(_found(tmp_path, code)) == {(last_line, UNFIXED_ORDER)}


@pytest.mark.parametrize(("code", "member"), USED_BIT_FIELDS.values(), ids=USED_BIT_FIELDS)
def test_a_used_bit_field_is_reported_where_it_is_declared(tmp_path, needs_clang, code, member):
    ((line, problem),) = _found(tmp_path, code)
    assert f"{member} : " in DECLARATIONS.splitlines()[line - 1] and problem == f"bit-field '{member}': {BIT_FIELD}"


@pytest.mark.parametrize("code", ["int f(void) { int *p = (int *)&device; return *p - *p; }", "int *const seen = (int *)&device;"])
def test_a_pointer_that_loses_volatile_is_reported(tmp_path, needs_clang, code):
    ((_, problem),) = _found(tmp_path, code)
    assert problem == VOLATILE_DROPPED


def test_a_function_of_another_editable_file_is_judged_by_its_body(tmp_path, needs_clang):
    caller = _syntax_tree(tmp_path, "int g(int a); int h(int a); int f(int a) { return g(a) + g(a); }\n"
                                    "int k(int a) { return h(a) + h(a); }\n")
    callee = _syntax_tree(tmp_path, "int seen; int g(int a) { return a; } int h(int a) { seen = a; return a; }\n", OTHER_UNIT)
    ((file, _, problem),) = unmodelled_code({UNIT: caller, OTHER_UNIT: callee})
    assert file == UNIT and problem == UNFIXED_ORDER
