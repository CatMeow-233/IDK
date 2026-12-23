from __future__ import annotations

import pytest
from clang_tree_support import syntax_tree

from leanc.rules.clang_nodes import Unit
from leanc.rules.evaluation_order import expressions_without_a_fixed_order

FIRST_UNIT = "first.c"
SECOND_UNIT = "second.c"
DECLARATIONS = """\
#include <arpa/inet.h>
#include <ctype.h>
#include <math.h>
#include <stdarg.h>
#include <stdlib.h>
#include <string.h>
struct inner { unsigned len; unsigned cap; };
struct sink { char *data; unsigned len; unsigned total; struct inner in; struct sink *next; };
union word { unsigned whole; unsigned char byte[4]; struct { unsigned low; } a; struct { unsigned high; } b; };
struct packet { union word body; union { unsigned id; float weight; }; unsigned size; };
typedef unsigned four __attribute__((vector_size(16)));
unsigned nondet_unsigned(void); int outside(int a);
extern unsigned count, total; extern struct sink first, second; extern struct packet frame; extern unsigned table[4];
static const char digits[] = "0123456789abcdef";
static unsigned next(unsigned *p) { *p += 1; return *p; }
static unsigned grow(struct sink *s) { s->len += 1; return s->len; }
static unsigned counted(void) { count += 1; return count; }
static unsigned twice(void) { return counted() * 2; }
static unsigned drop(struct sink *s) { free(s->data); return 0; }
"""
ORDER_DOES_NOT_MATTER = {
    "inputs of a harness": "unsigned f(void) { unsigned v[2] = {nondet_unsigned(), nondet_unsigned()}; return v[0]; }",
    "library functions of their arguments": "int f(const char *s) { return tolower(s[0]) - tolower(s[1]) + (fabs(1.0) > fabs(s[2])); }",
    "a quotient beside a global variable": "int f(int a) { return (int)count + div(a, 2).quot; }",
    "macros of the math header": "int f(double *p) { return (p[0] < INFINITY) + !isnan(p[1]) + (p[2] == HUGE_VAL) + (p[3] > (double)NAN); }",
    "bytes in network order": "unsigned f(struct sink *s) { return htonl(s->len) + ntohl(s->total); }",
    "separate members of one local struct": "void f(char *d, char v) { struct sink s = {d, 0, 0, {0, 0}, 0}; s.data[s.len++] = v; }",
    "separate members behind one pointer": "unsigned f(struct sink *s) { return s->in.len++ + s->in.cap + s->total; }",
    "separate members behind one const pointer": "unsigned f(struct sink *const s) { return ((const struct sink *)s)->total + s->len++; }",
    "separate members of the elements of one array": "unsigned f(struct sink *s) { return s[0].total + s[1].len++; }",
    "a chain of one value": "void f(struct sink *s, struct sink *t) { s->len = t->len = 0; table[0] = table[1] = (table[2] = 1); }",
    "a counter of another array": "void f(unsigned *rank, unsigned *seen, int v) { rank[0] = seen[v]++; }",
    "separate global variables": "unsigned f(void) { return total + twice() + first.len + second.len++; }",
    "a digit table": 'void f(char *d, unsigned v) { *d++ = digits[v & 15]; *d++ = "0123"[v & 3]; }',
    "a call that finishes before the assignment": "void f(void) { count = counted(); first.len = grow(&first); }",
    "steps in a fixed order": "unsigned f(unsigned a) { a = (a++, a + 1); return a++ && a-- ? a : (a = 2, a); }",
    "a compound assignment, read after the right side by every compiler measured": "void f(void) { count += counted(); }",
}
ORDER_MATTERS = {
    "two reads of a sink": "unsigned f(struct sink *s) { return grow(s) - grow(s); }",
    "a called function that calls": "unsigned f(void) { return count + twice(); }",
    "one member behind two pointers": "unsigned f(struct sink *s, struct sink *t) { return s->len + t->len++; }",
    "two members behind two pointers": "unsigned f(struct sink *s, struct sink *t) { return s->len + (t->total = 1); }",
    "a member behind a moved pointer": "unsigned f(struct sink *s) { return s->total + (s++)->len; }",
    "a struct that starts at another member": "unsigned f(struct inner *p) { return p->cap + (((struct inner *)&p->cap)->len = 1); }",
    "a struct and its member": "unsigned f(unsigned (*g)(struct inner, unsigned)) { return g(first.in, first.in.len++); }",
    "a struct behind a pointer and its member": "unsigned f(struct sink *s, unsigned (*g)(struct inner, unsigned)) { return g(s->in, s->in.len++); }",
    "a variable whose address is taken": "unsigned f(void) { unsigned a = 1; unsigned *p = &a; return a + (*p = 2); }",
    "a global variable and a pointer": "unsigned f(unsigned *p) { return count + (*p = 2); }",
    "a source beside a counter it may point to": "void f(struct sink *s, const char *d) { s->data[s->len++] = *d; }",
    "members of one union": "unsigned f(struct packet *p) { return p->body.whole + (p->body.byte[0] = 1); }",
    "members of an unnamed union": "unsigned f(struct packet *p) { return p->id + (p->weight = 1.0f, 1); }",
    "members of a union that clang's tree does not show": "unsigned f(void *p) { (void)(union hidden { unsigned a; unsigned char b; } *)p; union hidden *q = p; return q->a + (q->b = 1); }",
    "structs inside one union": "unsigned f(void) { return frame.body.a.low + (frame.body.b.high = 1); }",
    "a union of a local variable": "unsigned f(void) { union word w = {1}; return w.whole + (w.byte[0] = 2); }",
    "one element of a vector": "unsigned f(four v, four w) { return v[1] + (v = w)[2]; }",
    "an element of an array of arrays": "unsigned f(unsigned (*m)[4], unsigned i) { return m[1][i] + (m[i][0] = 1); }",
    "variable arguments": "int f(int n, ...) { va_list a; va_start(a, n); int r = va_arg(a, int) - va_arg(a, int); va_end(a); return r; }",
    "a release beside a read": "unsigned f(struct sink *s) { return s->total + drop(s); }",
    "two steps behind one pointer": "void f(unsigned *p) { *p = (*p)++; }",
    "two steps of one member": "void f(struct sink *s) { s->len = s->len++ + 1; }",
    "two writes of a variable": "unsigned f(unsigned a) { a = (a = 3) + a++; return a; }",
    "the index of an assigned element": "void f(void) { table[count] = counted(); }",
    "initializers of a longer array": "unsigned f(unsigned a) { unsigned t[4] = {a, next(&a)}; return t[0]; }",
    "initializers without inner braces": "unsigned f(unsigned a) { struct sink s = {0, a, 1, next(&a)}; return s.len; }",
    "a generic selection": "unsigned f(unsigned a) { return a + _Generic(a, unsigned: next(&a), default: 0); }",
    "two pointer variables of one name": "unsigned f(struct sink *s) { return s->len + ({ struct sink *t = s; struct sink *s = t; s->total = 1; }); }",
    "a sum in a statement expression": "unsigned f(unsigned a) { return a + ({ a = 2; a; }); }",
}


def _lines(tmp_path, code: str) -> set[int]:
    text = DECLARATIONS + code + "\n"
    units = [Unit(FIRST_UNIT, syntax_tree(tmp_path, text, FIRST_UNIT))]
    return {text.count("\n", 0, offset) + 1 for _, offset in expressions_without_a_fixed_order(units)}


@pytest.mark.parametrize("code", ORDER_DOES_NOT_MATTER.values(), ids=ORDER_DOES_NOT_MATTER)
def test_an_expression_with_one_result_is_not_reported(tmp_path, needs_clang, code):
    assert _lines(tmp_path, code) == set()


@pytest.mark.parametrize("code", ORDER_MATTERS.values(), ids=ORDER_MATTERS)
def test_an_expression_whose_result_depends_on_the_order_is_reported(tmp_path, needs_clang, code):
    assert _lines(tmp_path, code) == {DECLARATIONS.count("\n") + 1}


def test_the_effects_of_every_body_of_a_function_count(tmp_path, needs_clang):
    declared = "extern int seen; int shared(int a);\n"
    first = syntax_tree(tmp_path, declared + "int shared(int a) { return a; }\nint f(int a) { return seen + shared(a); }\n", FIRST_UNIT)
    second = syntax_tree(tmp_path, declared + "int shared(int a) { seen = a; return a; }\n", SECOND_UNIT)
    assert expressions_without_a_fixed_order([Unit(FIRST_UNIT, first)]) == []
    ((file, _),) = expressions_without_a_fixed_order([Unit(FIRST_UNIT, first), Unit(SECOND_UNIT, second)])
    assert file == FIRST_UNIT
