from __future__ import annotations

import pytest
from check_agreement_support import checked_text, whole_program
from inductive_outcome_support import inductive_outcome
from library_model_support import symbol_table
from union_support import check_the_claims_natively, claims, converted, judged, program

from leanc.backends.cbmc.operand_conversions import WholeProgram
from leanc.backends.cbmc.symbol_records import misread_unions
from leanc.backends.inductive.harness_operands import POINTERS_NOT_TOLD
from leanc.foundation.status import Outcome
from leanc.rules.union_arrays import ADDED_MEMBER, START_OF_A_STRUCT

TYPES = """# 1 "src/impl.c"
typedef unsigned char byte; typedef unsigned word; typedef unsigned long size_t;
void *malloc(size_t); void free(void *); void *memcpy(void *, const void *, size_t);
struct item { int number; struct item *next; };
union slot { struct item *one; struct { struct item *first, *second; } both; long number; };
struct value { int kind; union { long number; const char *text; struct item *item; struct { size_t count; int *cells; } list; int (*made)(int); } as; };
struct node { int kind; union { long number; const char *name; struct node *operand; struct { struct node *left, *right; } pair; } as; };
struct term { int kind; union { char name[8]; const char *text; struct { short depth; struct term *left; int *cell; } in; byte raw[24]; } as; };
static struct value kept;
static int number_of(const struct item *item) { return item->number; }
static int cell_of(const int *cells, size_t at) { return cells[at]; }
static byte letter_of(const char *text) { return text[0]; }
static int doubled(int x) { return 2 * x; }
static void advance(struct item **slots, int at) { slots[at] = slots[at]->next; }
static long value_of(const struct node *node)
{
    if (node->kind == 0) { return node->as.number; }
    if (node->kind == 1) { return -value_of(node->as.operand); }
    if (node->kind == 2) { return letter_of(node->as.name); }
    long left = value_of(node->as.pair.left);
    return left + value_of(node->as.pair.right);
}
static struct value given(struct value v, struct item *item) { v.kind = 2; v.as.item = item; return v; }
"""
CASES = {
    "pointers that functions read": (
        'int cells[2] = {(int)v, 3}; struct item item = {4, 0}; struct value a, b, c; a.as.list.count = 2; a.as.list.cells = cells; b.as.text = "xy"; c.as.item = &item; const struct value *p = &a, *q = &b, *r = &c;',
        "cell_of(p->as.list.cells, 0) == (int)v && letter_of(q->as.text) == 'x' && number_of(r->as.item) == 4", "cell_of(p->as.list.cells, 0) == 3",
    ),
    "the first pointer in place": ('struct value a, *p = &a; a.as.text = v % 2 ? "ab" : "cb"; p->as.text++;', "p->as.text[0] == 98 && *a.as.text == 98", "p->as.text[0] == 97"),
    "a tree on the heap": (
        "struct node *a = malloc(sizeof *a), *b = malloc(sizeof *b), *c = malloc(sizeof *c), *d = malloc(sizeof *d); a->kind = 0; a->as.number = v; b->kind = 2; b->as.name = \"x\"; "
        "c->kind = 3; c->as.pair.left = a; c->as.pair.right = b; d->kind = 1; d->as.operand = c; long value = value_of(d); free(a); free(b); free(c); free(d);",
        "value == -((long)v + 120)", "value == -(long)v",
    ),
    "a pointer that is moved at an index": (
        "struct item two = {(int)v, 0}, one = {1, &two}; union slot s; s.both.first = &one; s.both.second = &one; int at = 0; advance(&s.one, at); for (int i = 0; i < 1; i++) advance(&s.both.second, i);",
        "s.one == &two && s.both.first == &two && s.both.second == &two && number_of(s.one) == (int)v", "s.one == &one",
    ),
    "pointers that change places": (
        "struct item two = {(int)v, 0}, one = {1, 0}; union slot s, t; s.both.first = &one; s.both.second = &two; struct item *was = s.one; s.one = s.both.second; s.both.second = was; t = s;",
        "number_of(t.both.first) == (int)v && number_of(t.both.second) == 1", "number_of(t.both.first) == 1",
    ),
    "values that are copied": (
        "struct item item = {(int)v, 0}; struct value a = given(kept, &item), list[2]; int i = v % 2; list[i] = a; list[1 - i].kind = 7; struct value b = list[i], c; memcpy(&c, &b, sizeof c);",
        "number_of(c.as.item) == (int)v && list[1 - i].kind == 7 && c.kind == 2", "number_of(c.as.item) == 0",
    ),
    "a pointer over a number": (
        "int cell = 5; struct value a = {.kind = 1}; a.as.number = v; long before = a.as.number; a.as.list.count = v; a.as.list.cells = &cell;",
        "before == v && a.as.list.count == v && cell_of(a.as.list.cells, 0) == 5", "before == 5",
    ),
    "a function": ("struct value a; a.as.made = doubled; kept = a; int seen = kept.as.made(4);", "seen == 8", "seen == 4"),
    "arrays beside pointers": (
        "int cell = 5; struct term t, u; t.as.in.left = &u; t.as.in.cell = &cell; t.as.in.depth = 9; u.as.name[0] = v; for (int i = 0; i < 1; i++) u.as.raw[i] ^= 3; const struct term *p = &t;",
        "cell_of(p->as.in.cell, 0) == 5 && p->as.in.left == &u && t.as.in.depth == 9 && u.as.raw[0] == (byte)(v ^ 3)", "u.as.name[0] == (char)v",
    ),
}


def test_pointers_that_keep_their_names_are_read_as_the_compiled_program_does(tmp_path):
    check_the_claims_natively(tmp_path, TYPES, CASES)
    as_written = program(TYPES, CASES, claims(CASES))
    tells = checked_text(tmp_path, as_written, ()).tells
    assert {shown for shown in tells.pointers_in_unions if not tells.pointer_reads.leave_the_names_of(frozenset(shown.split(" | ")))} == set()
    found = judged(tmp_path, CASES, converted(tmp_path, as_written), "--unwind", "5", "--unwinding-assertions", "--object-bits", "10", "--pointer-check", "--bounds-check")
    assert set(found.values()) == {(True, False)}, found


NODES = """# 1 "src/impl.c"
void *malloc(unsigned long); void *calloc(unsigned long, unsigned long); void free(void *);
typedef struct node Node;
struct node { int kind; union { long number; UNION_MEMBERS } as; };
"""
OPERANDS, NAMED = "Node *operand; struct { struct node *left; const Node *right; } pair;", "Node *operand; char name[8]; struct { enum { PLUS } op; short depth; Node *left; } term;"
TWO_TYPES = "const char *text; Node *operand; struct { long count; const char *name; } pair;"
MEMBERS = {
    OPERANDS: ({"operand", "pair"}, set()), NAMED: ({"operand", "name", "term"}, {"name", "term"}), TWO_TYPES: ({"text", "operand", "pair"}, set()),
}
MALLOC = "Node *made(void) { return malloc(sizeof(Node)); }"
IN_USE = {
    "a block with any content": (MALLOC, True),
    "a cleared block": ("Node *f(void) { return calloc(1, sizeof(Node)); }", False),
    "a variable without a value": ("int f(void) { Node n; n.kind = 1; return n.kind; }", True),
    "a variable whose start leaves the union out": ("int f(void) { Node n = {.kind = 1}; return n.kind; }", True),
    "a variable whose union has a value": ("int f(void) { Node n = {.as.number = 1}, m = {1, {2}}; return n.kind + m.kind; }", False),
    "a variable whose union gets a short pointer": ("int f(void) { Node n = {.as.number = 1}, m = {1, {.operand = &n}}; return n.kind + m.kind; }", True),
    "a variable that is cleared": ("int f(void) { Node n = {0}, m = {{0}}; static Node k; return n.kind + k.kind; }", False),
    "a place of any pointer from a cast": (f"{MALLOC} void put(void **p) {{ *p = 0; }} void g(Node *n) {{ put((void **)&n->as.operand); }}", False),
    "a place that a function gets": (f"{MALLOC} void put(void *place, void *n) {{ *(void **)place = n; }}", False),
    "a node seen as another struct": (f"{MALLOC} struct text {{ long n; char *at; }}; char f(Node *n) {{ return *((struct text *)n)->at; }}", False),
    "a cast to the same pointers": (f"{MALLOC} Node *f(void *p) {{ Node *n = p; return n; }}", True),
    "a function that compares other structs": (f"{MALLOC} struct text {{ char *at; }}; int f(const void *p, const void *q) {{ const struct text *t = p, *u = q; return *t->at - *u->at; }}", True),
    "a block of texts": (f"{MALLOC} char **f(void) {{ char **all = malloc(8 * sizeof *all); return all; }}", True),
    "a null pointer": (f"{MALLOC} int f(Node *n) {{ return n == (void *)0; }}", True),
    "memory that is given back": (f"{MALLOC} void f(Node *n) {{ free(n); }}", True),
    "any memory seen as bytes": (f"{MALLOC} unsigned f(const void *p, unsigned long n) {{ const unsigned char *b = p; unsigned h = 0; while (n--) h = h * 31 + *b++; return h; }}", True),
    "a function that calls itself with pointers": (f"{MALLOC} int f(Node *n) {{ Node *next = n; return n->kind ? f(next) : 0; }}", True),
    "a function that calls itself and holds a node": ("int f(int d) { Node n; n.kind = d; return d ? f(d - 1) : n.kind; }", False),
    "a node beside a function that calls itself": ("int f(int d) { return d ? f(d - 1) : 0; } int g(int d) { Node n; n.kind = f(d); return n.kind; }", True),
    "two functions that call each other": ("int f(int d); int g(int d) { return d ? f(d - 1) : 0; } int f(int d) { Node n; n.kind = g(d); return n.kind; }", False),
    "a parameter": (f"{MALLOC} int f(Node n) {{ return n.kind ? f(n) : 0; }}", False),
    "an unnamed object": (f"{MALLOC} int f(int d) {{ const Node *n = &(Node){{0}}; return d ? f(d - 1) : n->kind; }}", False),
    "a result": (f"{MALLOC} Node one(void); int f(int d) {{ return d ? f(d - 1) : one().kind; }}", False),
    "a type that is named by an object": (f"{MALLOC} int f(int d, Node *n) {{ __typeof__(*n) own = {{0}}; return d ? f(d - 1, &own) : own.kind; }}", False),
    "a static object": (f"{MALLOC} int f(int d) {{ static Node n; n.kind = d; return d ? f(d - 1) : n.kind; }}", True),
    "a function that others call through a pointer": (
        "int each(int (*visit)(int), int d) { return visit(d); } int f(int d) { Node n; n.kind = d ? each(f, d - 1) : 0; return n.kind; }", False,
    ),
    "a function that a table names": ("int f(int); int (*const ways[])(int) = {f}; int f(int d) { Node n; n.kind = d ? ways[0](d - 1) : 0; return n.kind; }", False),
}


def _set_apart(text: str) -> set[str]:
    return {member for member in ("operand", "pair", "name", "term", "text") if f"{ADDED_MEMBER}mark_{member};" in text}


@pytest.mark.parametrize("members", MEMBERS)
@pytest.mark.parametrize("name", sorted(IN_USE))
def test_pointers_keep_their_names_where_that_is_safe_and_pays(tmp_path, name, members):
    code, keeps_names = IN_USE[name]
    read = checked_text(tmp_path, f"{NODES.replace('UNION_MEMBERS', members)}{code}\n", ())
    text = whole_program(read)
    assert _set_apart(text) == MEMBERS[members][keeps_names], text
    assert (f"{START_OF_A_STRUCT}term;" in text) is (members == NAMED and keeps_names)
    (tmp_path / "unit.i").write_text(text)
    table = symbol_table(tmp_path, "unit.i")
    assert misread_unions(table, may_name_pointers=read.tells.pointer_reads.may_leave_names) == []
    assert bool(misread_unions(table, may_name_pointers=False)) is keeps_names


READ = {
    "the first pointer": ("char f(Node *n) { return n->as.text[0]; }", True),
    "the second pointer": ("int f(Node *n) { return n->as.operand->kind; }", False),
    "the second pointer behind a cast": ("long f(Node *n) { return *(const long *)n->as.operand; }", False),
    "the second pointer at an index": ("Node f(Node *n, int i) { return n->as.operand[i]; }", False),
    "one of two pointers": ("int f(Node *n, Node *m) { return (m ? m : n->as.operand)->kind; }", False),
    "a pointer at a place of its own": ("char f(Node *n) { return *n->as.pair.name; }", True),
    "the address of an element": ("Node *f(Node *n, int i) { return &n->as.operand[i]; }", True),
    "the address of a member": ("int *f(Node *n) { return &n->as.operand->kind; }", True),
    "the argument of a call": ("int kind(const Node *n) { return n->kind; } int f(Node *n) { return kind(n->as.operand); }", True),
    "a copy of the pointer": ("int f(Node *n) { const Node *m = n->as.operand; return m->kind; }", True),
}


@pytest.mark.parametrize("name", sorted(READ))
def test_a_second_pointer_that_is_followed_in_place_sets_the_union_apart(tmp_path, name):
    code, keeps_names = READ[name]
    text = converted(tmp_path, f"{NODES.replace('UNION_MEMBERS', TWO_TYPES)}{MALLOC} {code}\n")
    assert _set_apart(text) == (set() if keeps_names else {"text", "operand", "pair"}), text


OPEN = {"unions_that_start_open": frozenset({"n"})}


@pytest.mark.parametrize("told, keeps_names", [
    ({}, False),
    (OPEN, True),
    ({**OPEN, "pointers_read_as_others": frozenset({"struct node *"})}, True),
    ({**OPEN, "pointers_read_as_others": frozenset({"void *"})}, False),
    ({**OPEN, "pointers_read_in_place": frozenset({"struct node *"})}, False),
    ({**OPEN, "pointers_read_in_place": frozenset({"char * | struct node *"})}, True),
    ({**OPEN, "owners_of_unions": frozenset({"f"}), "function_calls": frozenset({"f calls g", "g calls h"})}, True),
    ({**OPEN, "owners_of_unions": frozenset({"f"}), "function_calls": frozenset({"f calls g", "g calls f"})}, False),
    ({**OPEN, "owners_of_unions": frozenset({"g"}), "function_calls": frozenset({"f calls f", "f calls g"})}, True),
    ({**OPEN, "owners_of_unions": frozenset({"f"}), "function_calls": frozenset({"f calls g", " calls h", "h calls f"})}, False),
])
def test_one_unit_decides_for_all(tmp_path, told, keeps_names):
    unit = checked_text(tmp_path, f"{NODES.replace('UNION_MEMBERS', OPERANDS)}void put(Node *n) {{ n->as.number = 0; }}\n", ())
    assert unit.tells.pointers_in_unions == {"struct node *"}
    assert (ADDED_MEMBER in unit.text_beside(WholeProgram(**told))) is not keeps_names


def test_a_function_of_another_unit_can_call_the_owner_again(tmp_path):
    shared = NODES.replace("UNION_MEMBERS", OPERANDS)
    units = f"{shared}int g(int); int f(int d) {{ Node n; n.kind = g(d); return n.kind; }}\n", f"{shared}int f(int); int g(int d) {{ return d ? f(d - 1) : 0; }}\n"
    first, second = (checked_text(tmp_path / str(number), unit, ()).tells for number, unit in enumerate(units))
    assert first.pointer_reads.may_leave_names and not (first | second).pointer_reads.may_leave_names


POINTED = """#include "tally.h"
union place { int number; const int *cell; };
int tally_below(const int *a, int n, int x)
{
    union place place;
    int left = n;
    place.cell = &x;
    while (left > 0) { left--; }
    return a && *place.cell != x ? -1 : 0;
}
"""
COUNTDOWN = {"file": "src/tally.c", "line": 8, "invariant": ["left <= n", "0 <= left || left == n"], "assigns": ["left"], "decreases": "left"}
HOLDING = "static int held(int n) {{ {own}.number = n; return n > 0 ? held(n - 1) : own.number; }}\n"
HARNESSES = {
    "a union with a pointer": (HOLDING.format(own="union { int number; const int *cell; } own; own"), Outcome.ERROR),
    "a struct of numbers": (HOLDING.format(own="struct { int number; } own; own"), Outcome.PASS),
}


@pytest.mark.usefixtures("needs_toolchain")
@pytest.mark.parametrize("held", sorted(HARNESSES))
def test_only_the_inductive_harness_calls_itself(tmp_path, held):
    helper, outcome = HARNESSES[held]
    result = inductive_outcome(tmp_path, POINTED, COUNTDOWN, before_the_harness=helper, in_the_harness="(void)held(1);\n")
    assert result.outcome is outcome and (outcome is Outcome.PASS or POINTERS_NOT_TOLD in result.summary), result.summary
