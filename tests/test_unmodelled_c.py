from __future__ import annotations

import pytest
from clang_tree_support import UNIT, problems_at_lines, syntax_tree

from leanc.rules.evaluation_order import UNFIXED_ORDER
from leanc.rules.unmodelled_c import BIT_FIELD, CONST_DROPPED, HIDDEN_TYPE, VOLATILE_DROPPED, unmodelled_code

OTHER_UNIT = "other.c"
DECLARATIONS = """\
#include <assert.h>
#include <ctype.h>
#include <errno.h>
#include <stdint.h>
#include <string.h>
static int next(int *p) { *p = *p + 1; return *p; }
static int doubled(int a) { int twice = a; twice += a; return twice; }
static int read(const int *p) { assert(p); return *p; }
static int noted(int a) { static int last; last = a; return a; }
static int through(int a) { int seen; seen = noted(a); return seen; }
int outside(int a);
extern int shared; extern volatile int device;
static int added(int a) { shared += a; return a; }
static int listed(int a) { int t[2] = {shared = a}; return t[0]; }
struct queue { int *items; int data[4]; int top; struct queue *rest; };
struct flags { unsigned mode : 3; int plain; };
typedef struct { unsigned low : 4; } nibble;
enum level { LOW, HIGH }; struct log { long line[4]; unsigned used; enum level level; signed char last; };
static int buffer[8]; static int count; extern struct queue whole;
typedef volatile uint32_t reg; typedef struct { reg control; reg status; } port; extern port usart; extern reg clock;
typedef volatile int *address; typedef int *volatile cursor; typedef volatile struct queue shared_queue;
extern shared_queue ring; extern volatile int inputs[4];
struct twin { int top; }; typedef volatile struct twin twin; extern twin both;
static inline int pulse(void) { __asm__ volatile("incl %0" : "+m"(shared)); return 0; }
"""
EVERYTHING_COMMUTES = {
    "readers": "int f(int a) { return doubled(a) + doubled(a) * read(&a); }",
    "recursion beside an element": "int f(const int *a, int n) { return n ? a[n - 1] + f(a, n - 1) : 0; }",
    "steps of separate indices": "void f(int *d, int *s) { int i = 0, j = 0; d[i++] = s[j++]; *d++ = *s++; }",
    "a step of another member": "void f(struct queue *q, int v) { q->items[q->top++] = v; q->data[q->top++] = v; }",
    "a step beside a read of another type": "void f(struct log *g, const long *p) { g->line[g->used++] = *p; }",
    "a step of a global beside a read of another type": "int f(const char *p) { return *p + shared++; }",
    "a step of a global index": "void f(int v) { buffer[count++] = v; }",
    "one changing call": "int f(int *p, int a) { *p = outside(a); return outside(a) + a; }",
    "changing calls in a fixed order": "int f(int a) { return outside(a) && outside(a) ? outside(1) : (outside(2), outside(3)); }",
    "an added result": "int f(int a) { int sum = 0; sum += next(&sum); return sum; }",
    "library readers": "int f(const char *s, const char *t) { return (int)(strlen(s) + strlen(t)) + strcmp(s, t); }",
    "a local array": "int f(int a) { int t[3] = {a, doubled(a), 1}; return t[0] + t[1] + doubled(t[2]); }",
    "a character class": "int f(const char *s) { return isdigit((unsigned char)s[0]) && isdigit((unsigned char)s[1]); }",
    "an assembly statement": "int f(int a) { __asm__ volatile(\"nop\" : : \"r\"(1)); return a + a; }",
    "a condition that steps": "int f(int a) { return (a++ ?: a) + 1; }",
    "errno": "int f(int a) { errno = outside(a); return errno + a; }",
    "a bitwise and": "int f(int a) { return (a & 1) + outside(2); }",
    "a size": "int f(int a) { return (int)sizeof(a++ + a++); }",
    "bit-fields nobody uses": "int f(struct flags *p) { struct queue q = {0}; return p == 0 && q.top; }",
    "a pointer beside a call that changes what it points to": "int f(struct queue *q) { return next(&q->top) + (q != 0); }",
    "a volatile pointer": "int f(int *volatile *p) { int *volatile q = *p; return *q; }",
}
PARTS_THAT_CLASH = {
    "an arm of a type selection": "int f(int a) { int x = a; return _Generic(a, int: x + next(&x)); }",
    "an element of a partly filled array": "int f(int a) { int x = a, t[4] = { x + next(&x) }; return t[0]; }",
    "a variable marked as an extension": "int f(int a) { int x = a; return x + next(&__extension__ x); }",
    "a read marked as an extension": "int f(int a) { return __extension__ a + a++; }",
    "an array beside a call that steps it": "int f(int a) { int t[2] = {a, 1}; return t[0] + next(t); }",
    "an element beside a call that steps it": "int f(int a) { int t[2] = {a, 1}; return t[1] + next(&t[1]); }",
    "a member beside a call that steps it": "int f(void) { struct queue q = {0}; return q.top + next(&q.top); }",
    "a member array beside a call that steps it": "int f(void) { struct queue q = {0}; return q.data[0] + next(q.data); }",
    "an index of a changed element": "void f(int a) { buffer[a] += next(&a); }",
    "a subscripted assignment": "int f(int *p, int *q) { return (p = q)[*p]; }",
    "a struct beside a change of its member": "int f(int (*g)(struct queue, int)) { return g(whole, whole.top = 1); }",
    "a library function that writes": "int f(char *d, const char *s) { return (int)strlen(d) + (memcpy(d, s, 1) == d); }",
    "an inline function with assembly": "int f(void) { return shared + pulse(); }",
    "an assembly operand": "int f(int x) { return x + ({ __asm__(\"\" : \"+r\"(x)); 0; }); }",
    "an atomic step": "int f(void) { return shared + __atomic_fetch_add(&shared, 1, __ATOMIC_SEQ_CST); }",
    "a variable beside a call that steps it": "int f(int a) { int x = a; return x + next(&x); }",
    "two calls that step a variable": "int f(int a) { return doubled(a) + 10 * next(&a) + next(&a); }",
    "arguments": "int f(int (*g)(int, int), int a) { return g(next(&a), next(&a)); }",
    "an index and a value": "void f(int a) { buffer[next(&a)] = next(&a); }",
    "initializers": "int f(int a) { int t[2] = {next(&a), next(&a)}; return t[0]; }",
    "initializers of the first elements": "int f(int a) { int t[4] = {next(&a), [2] = next(&a)}; return t[0]; }",
    "a variable whose address is in a list": "int f(int a) { int *t[2] = {&a}; return a + next(t[0]); }",
    "calls that change a global in a list": "int f(int a) { return listed(a) - listed(a + 1); }",
    "calls through a pointer": "int f(int (*g)(int)) { return g(1) + g(2); }",
    "calls of a function without a body": "int f(int a) { return outside(a) - outside(a); }",
    "a chosen global beside a call without a body": "int f(int a) { return __builtin_choose_expr(1, shared, a) + outside(a); }",
    "a global beside a call without a body": "int f(int a) { return shared + outside(a); }",
    "calls that change a static variable": "int f(int a) { return through(a) - through(a + 1); }",
    "calls that add to a global": "int f(int a) { return added(a) - added(a + 1); }",
    "steps of one variable": "int f(int a) { return a++ + a++; }",
    "steps down": "int f(int a) { return a-- + a--; }",
    "an argument that steps": "int f(int a) { return doubled(a++) + a; }",
    "the first and the last argument": "int f(int (*g)(int, int, int), int a) { return g(next(&a), 1, next(&a)); }",
    "a step of the assigned variable": "int f(int a) { a = a++ + 1; return a; }",
    "a step beside a read of the same type": "void f(struct log *g, const unsigned *p) { g->line[g->used++] = *p; }",
    "a step of a long beside a read of a long long": "long f(struct log *g, const long long *p) { return g->line[0]++ + *p; }",
    "a step of a signed char beside a read of a char": "int f(struct log *g, const char *p) { return g->last++ + *p; }",
    "a step of an enum beside a read of its integer type": "unsigned f(struct log *g, unsigned *p) { return g->level++ + *p; }",
    "a step of a pointer beside a read of another pointer": "int f(struct queue *q, char **p) { return *q->items++ + (*p != 0); }",
    "a step beside a function without a body": "void f(struct log *g) { g->line[g->used++] = outside(1); }",
    "a step beside a read through a pointer": "int f(int *p) { return *p + (*p)++; }",
    "a member and its step": "int f(struct queue *q) { return q->top++ + q->top; }",
    "a member behind a moved pointer": "int f(struct queue *p, struct queue *q) { return q->top++ + (p++)->top; }",
    "an assignment beside a reader": "int f(int *p) { return read(p) + (*p = 3); }",
}
USED_BIT_FIELDS = {
    "a member access": ("int f(struct flags *p) { return p->mode; }", "mode"),
    "a positional initializer": ("int f(int a) { struct flags x = {a, 1}; return x.plain; }", "mode"),
    "a designated initializer": ("int f(int a) { struct flags t[1] = {{.mode = a}}; return t[0].plain; }", "mode"),
    "a list with fewer values": ("int f(int a) { struct flags t[2] = {{a}}; return t[0].plain; }", "mode"),
    "an unnamed record": ("int f(int a) { nibble x = {a}; return sizeof x; }", "low"),
}


def _found(tmp_path, code: str) -> list[tuple[int, str]]:
    return problems_at_lines(tmp_path, DECLARATIONS + code + "\n")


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


@pytest.mark.parametrize("record", ["struct { unsigned odd : 3; }", "struct holder { struct { unsigned odd : 3; }; }"])
def test_a_used_bit_field_of_a_record_without_any_name_is_reported(tmp_path, needs_clang, record):
    found = _found(tmp_path, f"int f(int a) {{ {record} x = {{a}}; return sizeof x; }}")
    assert (DECLARATIONS.count("\n") + 1, f"bit-field 'odd': {BIT_FIELD}") in found


MEMBERS_OF_TYPES_CLANG_DOES_NOT_SHOW = {
    "a compound literal": "unsigned f(unsigned a) { return ((struct odd { unsigned bit : 3; }){a}).bit; }",
    "a cast": "int f(void *p) { return ((struct odd { int bit : 3; } *)p)->bit; }",
    "a size": "int f(int a) { (void)sizeof(struct odd { int bit : 3; }); struct odd x; x.bit = a; return 0; }",
}
MEMBERS_OF_TYPES_CLANG_SHOWS = {
    "an unnamed member": "struct shown { struct { int inside; }; union { int one; }; };\nint f(struct shown *p) { return p->inside + p->one; }",
    "a system type": "#include <stdlib.h>\nint f(int a) { return div(a, 2).quot; }",
    "a type of a parameter": "struct shown { int value; };\nint f(struct shown *p) { return ((struct shown){p->value}).value; }",
}


@pytest.mark.parametrize("code", MEMBERS_OF_TYPES_CLANG_DOES_NOT_SHOW.values(), ids=MEMBERS_OF_TYPES_CLANG_DOES_NOT_SHOW)
def test_a_member_of_a_type_the_tree_does_not_show_is_reported(tmp_path, needs_clang, code):
    assert _found(tmp_path, code) == [(DECLARATIONS.count("\n") + 1, HIDDEN_TYPE)]


@pytest.mark.parametrize("code", MEMBERS_OF_TYPES_CLANG_SHOWS.values(), ids=MEMBERS_OF_TYPES_CLANG_SHOWS)
def test_a_member_of_a_type_the_tree_shows_is_not_reported(tmp_path, needs_clang, code):
    assert _found(tmp_path, code) == []


DROPPED_VOLATILE = {
    "a local pointer": "int f(void) { int *p = (int *)&device; return *p - *p; }",
    "a global pointer": "int *const seen = (int *)&device;",
    "another type": "char f(void) { char *p = (char *)&device; return *p; }",
    "a typedef": "uint32_t f(void) { uint32_t *p = (uint32_t *)&clock; return *p; }",
    "a member of a typedef": "uint32_t f(void) { return read((int *)&usart.status); }",
    "a struct typedef": "int f(void) { struct queue *q = (struct queue *)&ring; return q->top; }",
    "a tag named like its typedef": "int f(void) { struct twin *t = (struct twin *)&both; return t->top; }",
    "an array": "int f(void) { int *p = (int *)inputs; return *p; }",
    "a list with fewer values": "int f(void) { int *t[2] = {(int *)&device}; return *t[0]; }",
    "an integer": "int f(void) { int *p = (int *)(uintptr_t)&device; return *p; }",
    "typeof": "int f(void) { __typeof__(device) *q = &device; int *p = (int *)q; return *p; }",
    "another level": "int f(address *a) { cursor *c = (cursor *)a; return **c; }",
    "a qualified pointer typedef": "int f(void) { typedef int *place; volatile place *a = 0; volatile int **b = (volatile int **)a; return **b; }",
    "a typedef name with two meanings": "int f(void) { typedef int reg; int *p = (int *)(reg *)inputs; return *p; }",
}
KEPT_VOLATILE = {
    "a typedef of a typedef": "uint32_t f(void) { typedef reg again; again *p = (again *)&clock; return *p; }",
    "a typedef": "uint32_t f(volatile unsigned *p) { return *(reg *)p; }",
    "an added const": "int f(void) { const volatile int *p = &device; return *p; }",
    "an address": "uint32_t f(void) { return *(reg *)(uintptr_t)0x40u; }",
    "a comparison": "int f(void) { return &device != 0; }",
    "a value": "uint32_t f(void) { uint32_t seen = clock; uint32_t *p = &seen; return (uint32_t)*(int *)p; }",
}


@pytest.mark.parametrize("code", DROPPED_VOLATILE.values(), ids=DROPPED_VOLATILE)
def test_a_pointer_that_loses_volatile_is_reported(tmp_path, needs_clang, code):
    assert {problem for _, problem in _found(tmp_path, code)} == {VOLATILE_DROPPED}


@pytest.mark.parametrize("code", KEPT_VOLATILE.values(), ids=KEPT_VOLATILE)
def test_a_conversion_that_keeps_volatile_is_not_reported(tmp_path, needs_clang, code):
    assert _found(tmp_path, code) == []


PAIR = "typedef const int fixed; struct pair { const int a; int b; fixed c[2]; int *const d; const int *e; }; "
CONSTANT_MEMBERS_BEHIND_A_POINTER = {
    "a member": "int f(void) { struct pair n = {1}; return next((int *)&n.a); }",
    "a member behind a pointer": "int f(struct pair *n) { int *p = (int *)&n->a; return next(p); }",
    "an array of a typedef": "int f(struct pair *n) { const int *p = n->c; return next((int *)p); }",
    "a constant pointer": "int f(struct pair *n) { int **q = (int **)&n->d; *q = 0; return n->a; }",
    "a member of a type name with two meanings": "typedef const int word; struct held { word a; }; int g(void) { typedef int word; word n = 1; "
                                                "return n; } int f(struct held *h) { return next((int *)&h->a); }",
    "a conversion elsewhere": "int *at(const int *p) { return (int *)p; } int f(struct pair *n) { return next(at(&n->a)); }",
}
NO_CONSTANT_MEMBER = {
    "a conversion without a constant member": "char *text(const char *s) { const char t[2] = {1}; return read((int *)&t) ? (char *)(s + 1) : 0; }",
    "a constant member without a conversion": "int f(struct pair *n) { return read(&n->a) + read(n->c); }",
    "a member that is constant through its pointer": "int f(const struct pair *n) { int *p = (int *)&n->b; return *p; }",
    "a constant value": "int f(struct pair *n) { int *p = (int *)n->e; return n->a + *p + (int)n->c[1]; }",
}


@pytest.mark.parametrize("code", CONSTANT_MEMBERS_BEHIND_A_POINTER.values(), ids=CONSTANT_MEMBERS_BEHIND_A_POINTER)
def test_a_constant_member_that_may_be_written_is_reported(tmp_path, needs_clang, code):
    assert CONST_DROPPED in {problem for _, problem in _found(tmp_path, PAIR + code)}


@pytest.mark.parametrize("code", NO_CONSTANT_MEMBER.values(), ids=NO_CONSTANT_MEMBER)
def test_a_lost_const_without_a_constant_member_is_not_reported(tmp_path, needs_clang, code):
    assert CONST_DROPPED not in {problem for _, problem in _found(tmp_path, PAIR + code)}


def test_each_kind_of_gap_names_its_rule(tmp_path, needs_clang):
    code = [
        (DECLARATIONS + next(iter(USED_BIT_FIELDS.values()))[0], "wide-bit-field"),
        (DECLARATIONS + next(iter(DROPPED_VOLATILE.values())), "dropped-volatile"),
    ]
    assert [[gap.rule_id for gap in unmodelled_code({UNIT: syntax_tree(tmp_path, text)})] for text, _ in code] == [[rule] for _, rule in code]


def test_a_function_is_judged_by_the_body_that_its_unit_calls(tmp_path, needs_clang):
    caller = syntax_tree(tmp_path, "int g(int a); int h(int a); static int own(int a) { return a; }\n"
                                   "int f(int a) { return g(a) + g(a) + own(a) + own(a); }\n"
                                   "int k(int a) { return h(a) + h(a); }\n")
    callee = syntax_tree(tmp_path, "int seen; int g(int a) { return a; } int h(int a) { seen = a; return a; }\n"
                                   "static int own(int a) { seen = a; return a; }\nint m(int a) { return own(a) + own(a); }\n", OTHER_UNIT)
    found = unmodelled_code({UNIT: caller, OTHER_UNIT: callee})
    assert [(item.file, item.problem) for item in found] == [(OTHER_UNIT, UNFIXED_ORDER), (UNIT, UNFIXED_ORDER)]
