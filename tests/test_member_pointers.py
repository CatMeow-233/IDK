from __future__ import annotations

import pytest
from clang_tree_support import UNIT, problems_at_lines, syntax_tree

from leanc.rules.unmodelled_c import MEMBER_POINTER, unmodelled_code

OTHER_UNIT = "other.c"
DECLARATIONS = """\
#include <assert.h>
#include <stddef.h>
#include <string.h>
struct record { char tag[2]; short value; char *name; };
struct bytes { char c[2]; };
struct outer { struct bytes head; short value; struct bytes more[3]; char grid[2][4]; };
struct text { char head[2]; char rest; };
struct matrix { int cell[9]; }; struct links { struct pair *only; struct pair *more[2]; };
struct pair { int first; int second; };
struct ring { int *items; int data[4]; unsigned head; struct pair last[2]; };
struct reg { unsigned enable : 1; unsigned count; };
struct pool { struct outer slots[4]; };
#define ALIKE struct { char x[2]; } a; struct { short y; } b;
struct alike { ALIKE };
extern struct record table[3];
int outside(int *p);
static int step(int *p) { if (!p) return 0; (*p)++; return *p; }
static int both(struct pair *p) { step(&p->first); return step(&p->second); }
static int sum(const int *t, int n) { int s = 0; for (int i = 0; i < n; i++) s += t[i]; return s; }
static char first(struct bytes *p) { return p->c[0]; }
static char second(struct bytes *p) { char *t = p->c; return t[1]; }
static char extension(struct bytes *p) { char *t = __extension__ p->c; return t[1]; }
static char from_element(struct bytes *p) { char *t = &p->c[0]; return t[1]; }
static int seen(const int *p) { return *p; }
static int down(int *p, int n) { return n ? down(p, n - 1) : *p; }
static int along(int *p, int n) { return n ? along(p + 1, n - 1) : *p; }
static char handed_on(char *p) { char *t = ({ p; }); return t[2]; }
static char element(struct bytes *p, int i) { char *t = &p->c[i]; return *t; }
static int cell(int (*p)[4], int i) { int *t = &(*p)[i]; return *t; }
static char listed(char *p) { char *t[2] = {p}; return t[0][2]; }
"""
MAY_LEAVE_THE_MEMBER = {
    "a library function": "void f(struct record *r) { strcpy(r->tag, \"ok\"); }",
    "a function without a body": "int f(struct ring *q) { return outside(&q->data[1]); }",
    "a call through a pointer": "int f(struct ring *q, int (*g)(int *)) { return g(&q->data[0]); }",
    "a parameter that is subscripted": "int f(struct ring *q) { return sum(q->data, 9); }",
    "a parameter that is moved": "int f(struct ring *q) { return along(q->data, 9); }",
    "a parameter that is copied": "char f(struct record *r) { return handed_on(r->tag); }",
    "a parameter whose member array is moved": "char f(struct outer *o) { return second(&o->head); }",
    "a parameter whose member array is marked as an extension": "char f(struct outer *o) { return extension(&o->head); }",
    "a parameter with a moved pointer to an element": "char f(struct outer *o) { return from_element(&o->head); }",
    "a subscripted local pointer": "char f(struct record *r) { char *t = r->tag; return t[2]; }",
    "a moved local pointer": "char f(struct record *r) { char *t = r->tag; t++; return *t; }",
    "a local pointer assigned later": "char f(struct record *r) { char *t; t = r->tag; return *t; }",
    "a local pointer whose address is taken": "char f(struct record *r) { char *t = r->tag; char **u = &t; return (*u)[2]; }",
    "a scalar member": "char f(struct record r) { short *v = &r.value; v[-1] = 7; return r.tag[1]; }",
    "a nested struct": "short f(struct outer o) { struct bytes *p = &o.head; p[1].c[0] = 7; return o.value; }",
    "a row": "char f(struct outer *o) { char *t = o->grid[1]; return t[2]; }",
    "an element at an unknown index": "char f(struct record *r, int i) { char *t = &r->tag[i]; return *t; }",
    "an element at an unknown index for a function": "int f(struct ring *q, int i) { return step(&q->data[i]); }",
    "the end of an array": "char f(struct record *r) { return *&r->tag[2]; }",
    "a row past the end": "char f(struct outer *o) { char *t = &o->grid[2][0]; return *t; }",
    "a member of an element at an unknown index": "char f(struct outer *o, int i) { char *t = &o->more[i].c[0]; return *t; }",
    "a row at an unknown index": "char f(struct outer *o, int i) { char *t = o->grid[i]; return *t; }",
    "a parameter with an element at an unknown index": "char f(struct outer *o) { return element(&o->head, 2); }",
    "a pointer to an array": "int f(struct ring *q) { return cell(&q->data, 4); }",
    "a struct with a bit-field": "unsigned f(struct reg *r) { unsigned *t = &r->count; return t[-2]; }",
    "a struct of unnamed types that are printed alike": "char f(struct alike *r) { char *t = r->a.x; return t[2]; }",
    "a struct of two types with one name": "char f(void) { struct two { struct bytes a; struct bytes { short y; } b; } r; char *t = r.a.c; return t[2]; }",
    "a sum": "char f(struct record *r) { return *(r->tag + 2); }",
    "a returned pointer": "char *f(struct record *r) { return r->tag; }",
    "a stored pointer": "void f(struct ring *q) { q->items = &q->last[0].first; }",
    "a global pointer": "char *f = table[0].tag;",
    "an initializer list": "char f(struct record *r) { char *t[1] = {r->tag}; return t[0][2]; }",
    "a list with fewer values": "char f(struct record *r) { char *t[2] = {r->tag}; return t[0][2]; }",
    "a parameter in a list with fewer values": "char f(struct record *r) { return listed(r->tag); }",
    "an integer": "char f(struct record *r) { char *t = (char *)(unsigned long)r->tag; return t[2]; }",
    "a choice": "char f(struct record *r, char *o, int c) { return (c ? r->tag : o)[2]; }",
    "a statement expression": "char f(struct record *r) { return ({ r->tag; })[2]; }",
    "an extension": "char f(struct record *r) { char *t = __extension__ r->tag; return t[2]; }",
}
STAYS_IN_THE_MEMBER = {
    "direct subscripts": "int f(struct ring *q, int v) { q->data[q->head % 4] = v; q->head++; return q->last[1].first; }",
    "a parameter that is only dereferenced": "int f(struct ring *q) { return step(&q->data[1]) + 1; }",
    "a parameter whose members are passed on": "int f(struct ring *q) { return both(&q->last[1]); }",
    "a parameter whose member array is subscripted": "int f(struct outer *o) { return first(&o->head); }",
    "a parameter that adds const": "int f(struct ring *q) { return seen(&q->data[1]); }",
    "a recursive parameter": "int f(struct ring *q) { return down(&q->data[0], 3); }",
    "a local pointer to one element": "int f(struct ring *q) { struct pair *p = &q->last[0]; p->first = 1; p->second += 2; return p->second; }",
    "parentheses": "int f(struct ring *q) { int *p = (&q->data[0]); *(p) = step((p)); return (q->last[1]).first; }",
    "the last element": "int f(struct ring *q) { int *p = &q->data[3]; return *p; }",
    "the last element of the last row": "char f(struct outer *o) { char *t = &o->grid[1][3]; return *t; }",
    "an element of an array of structs": "int f(int i) { short *p = &table[i].value; return *p; }",
    "a struct with one member": "short f(struct pool *p, int i) { struct outer *o = &p->slots[i]; o++; return o->value; }",
    "a struct of pointers": "int f(struct links *l) { struct pair **p = l->more; return p[1] == l->only; }",
    "a tested pointer": "int f(struct ring *q) { int *p = &q->data[0]; (void)p; assert(p); return p && p != q->items ? *p : 0; }",
    "a struct of one array": "int f(struct matrix *m) { return sum(m->cell, 9); }",
    "an array beside a member of its element type": "void f(struct text *t) { strcpy(t->head, \"ok\"); }",
    "a struct of one type": "int f(struct pair *p) { return sum(&p->first, 2); }",
    "elements of an array of structs": "int f(struct pair *t) { struct pair *p = &t[1]; p++; return p->first; }",
    "a pointer that is a member": "int f(struct ring *q) { int *p = q->items; p++; return *p + (int)strlen(table[0].name); }",
    "a bitwise and": "int f(struct ring *q) { return q->head & (q->data[0] - 1); }",
    "a size": "int f(struct record *r) { return sizeof r->tag + sizeof(&r->tag[1]); }",
    "a local array": "char f(void) { char t[4]; strcpy(t, \"abc\"); return t[0]; }",
}


@pytest.mark.parametrize("code", MAY_LEAVE_THE_MEMBER.values(), ids=MAY_LEAVE_THE_MEMBER)
def test_a_pointer_that_may_leave_its_member_is_reported_where_it_is_formed(tmp_path, needs_clang, code):
    assert problems_at_lines(tmp_path, DECLARATIONS + code) == [(DECLARATIONS.count("\n") + 1, MEMBER_POINTER)]


@pytest.mark.parametrize(("struct", "found"), [("struct w { char a[2]; char b[2]; };", []),
                                               ("struct w { char a[2]; _Alignas(8) char b[2]; };", [(3, MEMBER_POINTER)]),
                                               ("typedef char wide __attribute__((aligned(8))); struct w { wide a, b; };",
                                                [(3, MEMBER_POINTER)])])
def test_a_struct_of_one_type_may_hold_padding_when_the_project_requests_an_alignment(tmp_path, needs_clang, struct, found):
    code = f"#include <stddef.h>\n{struct}\nchar f(struct w *w) {{ char *t = (void *)&w->a; return t[2]; }}\n"
    assert problems_at_lines(tmp_path, code) == found


@pytest.mark.parametrize("code", STAYS_IN_THE_MEMBER.values(), ids=STAYS_IN_THE_MEMBER)
def test_a_pointer_that_stays_in_its_member_is_not_reported(tmp_path, needs_clang, code):
    assert problems_at_lines(tmp_path, DECLARATIONS + code) == []


def test_a_function_of_another_editable_file_is_judged_by_its_body(tmp_path, needs_clang):
    prototypes = "struct s { int a; char b; }; void set(int *p); void clear(int *p);\n"
    caller = syntax_tree(tmp_path, prototypes + "void f(struct s *s) { set(&s->a); }\nvoid g(struct s *s) { clear(&s->a); }\n")
    callee = syntax_tree(tmp_path, "void set(int *p) { *p = 1; } void clear(int *p) { p[0] = p[1] = 0; }\n", OTHER_UNIT)
    ((file, offset, problem, rule_id),) = unmodelled_code({UNIT: caller, OTHER_UNIT: callee})
    assert (file, problem, rule_id) == (UNIT, MEMBER_POINTER, "member-pointer") and (tmp_path / UNIT).read_text()[:offset].count("\n") == 2


def test_a_function_declared_static_is_judged_by_the_body_of_its_own_unit(tmp_path, needs_clang):
    caller = syntax_tree(tmp_path, "struct s { char a[2]; int b; }; static void set(char *p);\nvoid f(struct s *s) { set(s->a); }\n"
                                   "void set(char *p) { p[2] = 1; }\n")
    callee = syntax_tree(tmp_path, "void set(char *p) { *p = 1; }\n", OTHER_UNIT)
    assert [(item.file, item.problem) for item in unmodelled_code({UNIT: caller, OTHER_UNIT: callee})] == [(UNIT, MEMBER_POINTER)]
