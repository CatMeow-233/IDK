from __future__ import annotations

import pytest
from check_agreement_support import checked_text, whole_program
from inductive_outcome_support import inductive_outcome
from library_model_support import symbol_table
from record_layout_support import layout_project
from union_support import check_the_claims_natively, claims, judged, program

from leanc.backends.cbmc.gate import run_cbmc
from leanc.backends.cbmc.insertions import PointerChecks, WholeProgram
from leanc.backends.cbmc.library_models import known_object_model
from leanc.backends.cbmc.symbol_records import cbmc_records, misread_unions
from leanc.backends.inductive.harness_operands import POINTERS_NOT_TOLD
from leanc.foundation.status import Outcome
from leanc.rules.record_layout import compare_layouts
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


OPTIONS = ("--unwind", "5", "--unwinding-assertions", "--object-bits", "10", "--pointer-check", "--bounds-check")


def test_pointers_that_keep_their_names_are_read_as_the_compiled_program_does(tmp_path):
    check_the_claims_natively(tmp_path, TYPES, CASES)
    as_written = program(TYPES, CASES, claims(CASES))
    read = checked_text(tmp_path, as_written, ())
    assert read.tells.names_pointers_in_unions and read.tells.unions_with_pointers == {"slot", "union"}
    found = judged(tmp_path, CASES, whole_program(read), *OPTIONS)
    assert set(found.values()) == {(True, False)}, found


IN_PLACE = {
    "the second pointer": (
        'struct item item = {(int)v, 0}; struct value a, *p = &a; a.as.item = &item; int seen = p->as.item->number; p->as.text = "xy";',
        "seen == (int)v && p->as.text[0] == 'x'", "seen == 5",
    ),
    "a store": (
        "int cells[2] = {1, 2}; struct value a, *p = &a; a.as.list.count = 2; a.as.list.cells = cells; for (size_t i = 0; i < p->as.list.count; i++) p->as.list.cells[i] += v % 9;",
        "cells[0] == 1 + v % 9 && cells[1] == 2 + v % 9", "cells[1] == 2",
    ),
    "a block of the heap": (
        "struct item item = {(int)v, 0}; struct value *p = malloc(sizeof *p); p->as.item = &item; p->as.item->number++; int seen = p->as.item->number; free(p);",
        "seen == (int)(v + 1) && item.number == seen", "item.number == (int)v",
    ),
    "a pointer that is moved at an index": (
        "struct item two = {(int)v, 0}, one = {1, &two}; struct value a; a.as.item = &one; int at = 0; advance(&a.as.item, at);",
        "a.as.item == &two && number_of(a.as.item) == (int)v", "a.as.item == &one",
    ),
    "a place of any pointer": ("int cell = 1; struct value a; a.as.list.cells = &cell; put((void **)&a.as.list.cells, &cell, v);", "cell == (int)v", "cell == 1"),
    "another struct": ("int cell = 1; struct value a, *p = &a; p->as.list.cells = &cell; add(p, v % 9);", "cell == (int)(1 + v % 9)", "cell == 1"),
}
RIGHT_WITHOUT_CHECKS = {"a store", "a place of any pointer", "another struct"}
VIEWS = """union view { const void *raw; const struct other *other; }; struct other { int kind; struct { size_t count; void *cells; } in; };
static void add(const void *thing, int x) { union view view; view.raw = thing; *(int *)view.other->in.cells += x; }
static void put(void **place, void *thing, unsigned v) { *place = thing; *(int *)*place = (int)v; }
"""


@pytest.mark.parametrize("checks", [PointerChecks.EVERY_ACCESS, PointerChecks.COPIED_POINTERS])
def test_the_run_with_pointer_checks_is_right_where_a_pointer_is_followed_in_place(tmp_path, checks):
    types = TYPES + VIEWS
    check_the_claims_natively(tmp_path, types, IN_PLACE)
    read = checked_text(tmp_path, program(types, IN_PLACE, claims(IN_PLACE)), ())
    assert read.tells.names_pointers_in_unions
    assert {name for name, held in judged(tmp_path, IN_PLACE, whole_program(read), *OPTIONS).items() if held == (True, False)} == RIGHT_WITHOUT_CHECKS
    text = whole_program(read.with_pointer_checks(checks)) + known_object_model(checks, read.tells.literals)
    assert set(judged(tmp_path, IN_PLACE, text, *OPTIONS).values()) == {(True, False)}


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
SEEN = "static int seen(const Node *n) { return n->kind; }"
MALLOC = "Node *made(void) { return malloc(sizeof(Node)); }"
IN_USE = {
    "a block with any content": (MALLOC, True),
    "a cleared block": ("Node *f(void) { return calloc(1, sizeof(Node)); }", False),
    "a variable without a value": ("int f(void) { Node n; n.kind = 1; return n.kind; }", True),
    "a variable whose start leaves the union out": ("int f(void) { Node n = {.kind = 1}; return n.kind; }", True),
    "a variable whose union has a value": ("int f(void) { Node n = {.as.number = 1}, m = {1, {2}}; return n.kind + m.kind; }", False),
    "a variable whose union gets a short pointer": ("int f(void) { Node n = {.as.number = 1}, m = {1, {.operand = &n}}; return n.kind + m.kind; }", True),
    "a variable that is cleared": ("int f(void) { Node n = {0}, m = {{0}}; static Node k; return n.kind + k.kind; }", False),
    "a function that calls itself with pointers": (f"{MALLOC} int f(Node *n) {{ Node *next = n; return n->kind ? f(next) : 0; }}", True),
    "a function that calls itself and shows a node": (f"{SEEN} int f(int d) {{ Node n; n.kind = d; return d ? f(d - 1) : seen(&n); }}", False),
    "a function that calls itself and keeps a node for itself": ("int f(int d) { Node n; n.kind = d; return d ? f(d - 1) : n.kind; }", True),
    "a node beside a function that calls itself": (f"{SEEN} int f(int d) {{ return d ? f(d - 1) : 0; }} int g(int d) {{ Node n; n.kind = f(d); return seen(&n); }}", True),
    "two functions that call each other": (f"{SEEN} int f(int d); int g(int d) {{ return d ? f(d - 1) : 0; }} int f(int d) {{ Node n; n.kind = g(d); return seen(&n); }}", False),
    "a parameter": (f"{MALLOC} int f(const Node *outer, Node n) {{ return n.kind ? f(&n, *outer) : 0; }}", False),
    "a parameter that nobody shows": (f"{MALLOC} long f(Node n) {{ return n.kind ? f(*n.as.operand) : n.as.number; }}", True),
    "an unnamed object": (f"{MALLOC} int f(int d) {{ const Node *n = &(Node){{0}}; return d ? f(d - 1) : n->kind; }}", False),
    "a part of an array in a struct": (f"{SEEN} {MALLOC} int f(int d) {{ struct {{ int n; Node all[2]; }} own = {{0}}; return d ? f(d - 1) : seen(own.all + 1); }}", False),
    "an element that is read": (f"{MALLOC} int f(int d) {{ Node all[2]; all[0].kind = d; return d ? f(d - 1) : all[0].kind; }}", True),
    "a type that is named by an object": (f"{MALLOC} int f(int d, Node *n) {{ __typeof__(*n) own = {{0}}; return d ? f(d - 1, &own) : own.kind; }}", False),
    "a static object": (f"{SEEN} {MALLOC} int f(int d) {{ static Node n; n.kind = d; return d ? f(d - 1) : seen(&n); }}", True),
    "a function that others call through a pointer": (
        f"{SEEN} int each(int (*visit)(int), int d) {{ return visit(d); }} int f(int d) {{ Node n; n.kind = d ? each(f, d - 1) : 0; return seen(&n); }}", False,
    ),
    "a function that a table names": (
        f"{SEEN} int f(int); int (*const ways[])(int) = {{f}}; int f(int d) {{ Node n; n.kind = d ? ways[0](d - 1) : 0; return seen(&n); }}", False,
    ),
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
    assert misread_unions(table, may_name_pointers=read.tells.union_owners.leave_the_names) == []
    assert bool(misread_unions(table, may_name_pointers=False)) is keeps_names


LINKS = """# 1 "src/impl.c"
struct link { int kind; union { long number; const char *text; const struct link *one; struct { const struct link *left, *right; } two; } as; };
int main(void) { struct link first = {0}, link = {1, {VALUE}}; return first.kind + link.kind; }
"""


@pytest.mark.parametrize("value, keeps_names", [(".one = &first", True), (".two = {&first, &first}", False), ('.text = "x"', False), (".number = 1", False)])
def test_a_short_pointer_to_a_struct_leaves_a_union_open(tmp_path, value, keeps_names):
    assert checked_text(tmp_path, LINKS.replace("VALUE", value), ()).tells.names_pointers_in_unions is keeps_names


SECOND_VIEW = f" {START_OF_A_STRUCT}"
ODD_MEMBERS = {
    "an array of pointers": ("Node *slots[2]; Node *operand; struct { struct node *left; long count; } pair;", {"slots", "operand", "pair"}, 0),
    "pointers and an array in one struct": ("Node *operand; struct { Node *left; char name[8]; Node *right; } pair;", {"pair"}, 1),
    "a packed struct": ("char name[8]; Node *operand; struct __attribute__((packed)) { char tag; Node *left; } pair;", {"name", "pair"}, 0),
    "a packed struct of pointers": ("char name[8]; struct __attribute__((packed)) { char tag; Node *left; short end; } pair; long count;", {"name", "pair", "count", "number"}, 0),
    "a struct of a packed region": ("char name[8]; Node *operand; struct tight pair;", {"name", "pair"}, 0),
    "an aligned pointer": ("char name[8]; Node *operand; struct { int n; Node *left __attribute__((aligned(16))); long end; } pair;", {"name", "pair"}, 0),
    "a type that typeof names": ("Node *operand; __typeof__(char [3]) name; __typeof__(Node *) other;", {"name"}, 0),
    "an array behind a bit-field": ("Node *operand; struct { unsigned kind : 5; Node *left; char name[4]; } pair;", {"pair"}, 0),
    "a number longer than the pointers": ("Node *operand; struct { long a, b; char name[4]; } pair;", {"pair"}, 0),
}
NUMBERS_APART = {"number"}
TIGHT = "#pragma pack(push, 2)\nstruct tight { char tag; Node *left; };\n#pragma pack(pop)\n"


@pytest.mark.parametrize("around", ["UNION", "\n#pragma pack(push, 2)\nUNION\n#pragma pack(pop)\n"])
@pytest.mark.parametrize("name", sorted(ODD_MEMBERS))
def test_unions_with_odd_members_keep_their_layout_and_are_accepted(tmp_path, name, around):
    members, apart, views = ODD_MEMBERS[name]
    start, _, _ = NODES.partition("struct node {")
    unit = f"{start}{TIGHT}{around.replace('UNION', f'union as {{ long number; {members} }};')}struct node {{ int kind; union as as; }}; {MALLOC}\n"
    read = checked_text(tmp_path, unit, ())
    for told, text in ((read.tells, read.text), (WholeProgram(), read.text_beside(WholeProgram()))):
        (tmp_path / "before.i").write_text(unit)
        (tmp_path / "after.i").write_text(text)
        before, after = (symbol_table(tmp_path, name) for name in ("before.i", "after.i"))
        assert misread_unions(after, may_name_pointers=told.names_pointers_in_unions) == [], text
        assert compare_layouts(*(cbmc_records(table, str(tmp_path)) for table in (after, before)), lambda record: True) == []
    marks = {member for member in ("number", "slots", "operand", "pair", "name", "other", "count") if f"{ADDED_MEMBER}mark_{member};" in read.text}
    if "pragma" not in around:
        assert marks == apart | NUMBERS_APART and read.text.count(SECOND_VIEW) == views, read.text


OPEN = {"unions_that_start_open": frozenset({"n"})}


@pytest.mark.parametrize("told, keeps_names", [
    ({}, False),
    (OPEN, True),
    ({**OPEN, "owners_of_unions": frozenset({"f"}), "function_calls": frozenset({"f calls g", "g calls h"})}, True),
    ({**OPEN, "owners_of_unions": frozenset({"f"}), "function_calls": frozenset({"f calls g", "g calls f"})}, False),
    ({**OPEN, "owners_of_unions": frozenset({"g"}), "function_calls": frozenset({"f calls f", "f calls g"})}, True),
    ({**OPEN, "owners_of_unions": frozenset({"f"}), "function_calls": frozenset({"f calls g", "g calls ", " calls h", "h calls f"})}, False),
    ({**OPEN, "owners_of_unions": frozenset({"f"}), "function_calls": frozenset({"f calls g", " calls h", "h calls f"})}, True),
])
def test_one_unit_decides_for_all(tmp_path, told, keeps_names):
    unit = checked_text(tmp_path, f"{NODES.replace('UNION_MEMBERS', OPERANDS)}void put(Node *n) {{ n->as.number = 0; }}\n", ())
    assert unit.tells.unions_with_pointers == {"union"} and not unit.tells.names_pointers_in_unions
    assert (ADDED_MEMBER in unit.text_beside(WholeProgram(**told))) is not keeps_names


def test_a_function_of_another_unit_can_call_the_owner_again(tmp_path):
    shared = NODES.replace("UNION_MEMBERS", OPERANDS)
    units = f"{shared}int g(int); int seen(Node *); int f(int d) {{ Node n; n.kind = g(d); return seen(&n); }}\n", f"{shared}int f(int); int g(int d) {{ return d ? f(d - 1) : 0; }}\n"
    first, second = (checked_text(tmp_path / str(number), unit, ()).tells for number, unit in enumerate(units))
    assert first.names_pointers_in_unions and not (first | second).names_pointers_in_unions


FOLLOWED = """#include "w.h"
#include <stdlib.h>
struct share { unsigned count; }; struct pair { unsigned low, high; };
struct node { int kind; union { const struct share *share; const struct pair *pair; } as; };
static unsigned sum_of(const struct node *node) { return node->kind ? node->as.pair->low + node->as.pair->high : node->as.share->count; }
unsigned w_tally(const unsigned char *table, size_t count)
{
    if (count != 4)
        return 0;
    const struct pair pair = {table[0], table[1]};
    struct node *node = malloc(sizeof *node);
    if (node == NULL)
        return 0;
    node->kind = 1;
    node->as.pair = &pair;
    unsigned sum = sum_of(node);
    free(node);
    return sum == (unsigned)table[0] + CLAIM ? 1 : 9999;
}
"""


@pytest.mark.usefixtures("needs_toolchain")
@pytest.mark.parametrize("claim, outcome", [("table[1]", Outcome.PASS), ("table[2]", Outcome.FAIL)])
def test_the_run_with_pointer_checks_gives_the_verdict_of_the_gate(tmp_path, claim, outcome):
    result = run_cbmc(layout_project(tmp_path, source=FOLLOWED.replace("CLAIM", claim)))
    assert result.outcome is outcome and "pointers" in result.details["argv"], result.summary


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
HOLDING = "static int held(int n) {{ {own}.number = n; void *shown = &own; return n > 0 && shown ? held(n - 1) : own.number; }}\n"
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


IN_PLACE_BEHIND_A_LOOP = POINTED.replace("union place { int number; const int *cell; };", "union place { const char *text; const int *cell; };").replace(
    "place.cell = &x;", "place.cell = &x; const union place *seen = &place;"
).replace("*place.cell != x", "*seen->cell != CLAIM")


@pytest.mark.usefixtures("needs_toolchain")
@pytest.mark.parametrize("claim, outcome", [("x", Outcome.PASS), ("(x == 7 ? 8 : x)", Outcome.INCONCLUSIVE)])
def test_the_inductive_gate_follows_a_second_pointer_in_place(tmp_path, claim, outcome):
    result = inductive_outcome(tmp_path, IN_PLACE_BEHIND_A_LOOP.replace("CLAIM", claim), COUNTDOWN)
    assert result.outcome is outcome, result.summary
