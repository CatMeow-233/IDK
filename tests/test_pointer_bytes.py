from __future__ import annotations

import pytest
from clang_tree_support import UNIT, syntax_tree
from known_object_support import DECLARATIONS, both_runs, program

from leanc.rules.clang_nodes import Unit
from leanc.rules.inserted_checks import CUT_POINTER
from leanc.rules.pointer_bytes import SEEN_AS, copied_pointer_bytes

FROM = "int *from = &first[1];"
COPIES = {
    "assignment": f"{FROM} int *to = from;",
    "bytes": f"{FROM} int *to = 0; for (int i = 0; i < 8; i++) ((char *)&to)[i] = ((char *)&from)[i];",
    "converted bytes": f"{FROM} int *to = first; for (int i = 0; i < 8; i++) {{ int b = ((unsigned char *)&from)[i]; ((char *)&to)[i] = (char)b; }}",
    "exchanged bytes": f"{FROM} int *to = first; unsigned char *a = (unsigned char *)&to, *b = (unsigned char *)&from;"
    " for (int i = 0; i < 8; i++) { a[i] ^= b[i]; b[i] ^= a[i]; a[i] ^= b[i]; }",
    "single bits": f"{FROM} int *to = 0; unsigned char *a = (unsigned char *)&to, *b = (unsigned char *)&from;"
    " for (int i = 0; i < 8; i++) for (int j = 0; j < 8; j++) if (b[i] >> j & 1) a[i] |= (unsigned char)(1u << j);",
    "halves": f"{FROM} int *to = first; for (int i = 0; i < 2; i++) ((unsigned *)&to)[i] = ((unsigned *)&from)[i];",
    "a number": f"{FROM} int *to = first; *(unsigned long *)&to = (unsigned long)*(long *)&from;",
    "a struct of bytes": f"struct bytes {{ char b[8]; }}; {FROM} int *to = first; *(struct bytes *)&to = *(struct bytes *)&from;",
    "a double of a union": "union word a, b; a.p = &first[1]; b.p = first; b.d = a.d; int *to = b.p;",
    "a number of a union": "union word a, b; a.p = &first[1]; b.p = first; b.n = a.n; int *to = b.p;",
    "bytes of a union": "union word a, b; a.p = &first[1]; b.p = first; for (int i = 0; i < 8; i++) b.bytes[i] = a.bytes[i]; int *to = b.p;",
    "a tagged number": f"{FROM} unsigned long n; memcpy(&n, &from, sizeof n); n |= 1; int *to = (int *)(n & ~1ul);",
    "a number that moved": "unsigned long n; int *from = first, *to = second; memcpy(&n, &from, sizeof n); n += 4; memcpy(&to, &n, sizeof to);",
    "one of two numbers": f"{FROM} unsigned long n; memcpy(&n, &from, sizeof n); int *to = nondet_bool() ? (int *)n : &first[1];",
}
ONE_OF_TWO = "int *at[2] = {first, to}, *p = at[nondet_bool()]; *p = 9;"
RIGHT = '__CPROVER_assert(first[0] + first[1] == 9 && *p == 9 && second[0] == 0 && second[1] == 0, "right");'
WRONG = '__CPROVER_assert(first[1] == 0, "wrong");'
TOLD_APART = f"""{DECLARATIONS}
static _Bool moved(int *p, int k) {{ if (p != first) return 1; return k > 3; }}
static _Bool moved_or_many(int *p, const int *k) {{ return p != first || *k > 3; }}
"""
WITH_NULL, IN_HALVES = "int *p = nondet_bool() ? first : rebuilt(&first[1]);", f"{COPIES['halves']} int k = nondet_int(), *many = &k, *p = nondet_bool() ? first : to;"
BEHIND = '__CPROVER_assert(p == &first[1], "right"); __CPROVER_assert(0, "wrong");'
OR_MANY = '__CPROVER_assert(p == &first[1] || k > 3, "right"); __CPROVER_assert(k > 3, "wrong");'
LOOKED_AT = {
    "<, then NULL": f"{WITH_NULL} if (first < p) {{ if (p == 0) return 0; {BEHIND} }}",
    ">=, then NULL": f"{WITH_NULL} if (p >= first + 1) {{ if (!p) return 0; {BEHIND} }}",
    "-, then NULL": f"{WITH_NULL} if (p - first > 0) {{ if (!p) return 0; {BEHIND} }}",
    "< of an assumption": f"{WITH_NULL} __CPROVER_assume(p > first); if (!p) return 0; {BEHIND}",
    "!= of an assumption": f"{WITH_NULL} __CPROVER_assume(p != first); if (!p) return 0; {BEHIND}",
    "moved in an assumption": f"{WITH_NULL} __CPROVER_assume(p - 1 == first); if (!p) return 0; {BEHIND}",
    "offset": f"{WITH_NULL} __CPROVER_assume(__CPROVER_POINTER_OFFSET(p) != 0); if (!p) return 0; {BEHIND}",
    "number": f"{IN_HALVES} unsigned long n; int *start = first; memcpy(&n, &start, sizeof n); if (p != (int *)n) {{ {BEHIND} }}",
    "branch of a predicate": f"{IN_HALVES} __CPROVER_assume(moved(p, k)); {OR_MANY}",
    "predicate that reads": f"{IN_HALVES} __CPROVER_assume(moved_or_many(p, many)); {OR_MANY}",
    "assumption that reads": f"{IN_HALVES} __CPROVER_assume(p != first || *many > 3); {OR_MANY}",
}
PLACES = "int *from = &first[1], *to = first, *places[3] = {first, first, first}, *others[3] = {second, second, second}; unsigned low; int k = nondet_int();"
COPIED_LENGTHS = {
    "memcpy(&to, &from, sizeof *to);": True,
    "memmove(places, places + 1, k == 1 ? 4 : 8);": True,
    "memcpy((void *)places, (const void *)others, sizeof *places * 2 - 1);": True,
    "memcpy(&to, &from, sizeof to);": False,
    "if (0 <= k && k <= 3) memcpy(places, others, (unsigned long)k * sizeof *places);": False,
    "memcpy(&low, &from, sizeof low);": False,
    "unsigned char kept[8]; memcpy(kept, &from, 4); memcpy(kept + 4, (char *)&from + 4, 4);": False,
}
CHOSEN = "int *p; __CPROVER_assume(p == &first[1]); *p = 9; __CPROVER_assert(first[1] == 9 && first[0] == 0, \"right\"); __CPROVER_assert(first[1] == 0, \"wrong\");"
TYPES = """typedef unsigned char uint8_t; typedef unsigned long uintptr_t; void *malloc(unsigned long); void free(void *); int printf(const char *, ...);
void *memcpy(void *, const void *, unsigned long); int memcmp(const void *, const void *, unsigned long); void *realloc(void *, unsigned long);
void *memset(void *, int, unsigned long);
struct node { int key; struct node *next; }; struct base { int kind; struct node *first; }; struct derived { struct base base; char *name; };
struct point { int x, y; }; struct swapped { struct node *next; int key; }; union value { double d; char *s; struct node *n; };
typedef struct { char *text; unsigned long size; } text; struct item { int kind; union value value; }; struct pool { uint8_t bytes[64]; unsigned long used; };
struct hook { void (*call)(void *); void *with; }; union names { char *s; const char *c; };
static void push(void *items, const void *item, unsigned long size) { memcpy(items, item, size); }
"""
READ = {
    "char": [
        "char f(struct node **a) { char *b = ({ (char *)a; }); return *b; }",
        "void f(struct node **a) { char *b = (char *)a; b[0] = b[1]; }", "char f(struct derived *d) { return *((char *)d + 8); }",
    ],
    "uint8_t": [
        "struct node *f(struct pool *p) { return (struct node *)(p->bytes + p->used); }",
        "void f(struct pool *p, struct node *n) { memcpy(p->bytes, &n, sizeof n); }",
        "void f(struct node **a, void *b) { push(b, a, 8); uint8_t *c = b; c[0] = 1; }",
    ],
    "uintptr_t": [
        "uintptr_t f(struct node *n) { uintptr_t v; memcpy(&v, &n, sizeof v); return v; }",
        "uintptr_t f(struct node *n) { return *(uintptr_t *)realloc(n, 16); }",
    ],
    "unsigned long": ["struct node *f(uintptr_t v) { return (struct node *)v; }"],
    "double": [
        "double f(struct item *i) { return i->value.d; }", "void f(struct item *i, double d) { i->value.d = d; }",
        "double f(struct item *i) { return ((union value *)&i->value)->d; }",
    ],
    "struct point": ["int f(struct node **a, struct point *p) { void *v = p->x ? (void *)a : (void *)p; return ((struct point *)v)->x; }"],
    "unsigned char": ["int f(struct node *a, struct node *b) { return memcmp(a, b, sizeof *a); }"],
    "struct node": ["int f(struct node *n) { return ((struct swapped *)n)->key; }"],
}
NOT_READ = [
    "typedef int lanes __attribute__((vector_size(16))); lanes f(int *p) { return *(lanes *)p + (lanes)(*(const lanes *)(p + 4)); }",
    "struct node *f(void) { struct node *n = malloc(sizeof *n); n->next = 0; free(n); return 0; }",
    "char *f(struct node *n) { char *b = malloc(4); memset(n, 0, sizeof *n); b[0] = 1; printf(\"%p\", (void *)n); return b; }",
    "void f(struct node *a, struct node *b) { memcpy(a, b, sizeof *a); *a = *b; a = realloc(a, 32); }",
    "int f(struct derived *d) { return ((struct base *)d)->kind; } struct derived *g(struct base *b) { return (struct derived *)b; }",
    "int f(struct node *n, void *with) { return n == with || (char *)n - (char *)with > 0 || !(void *)n; }",
    "char *f(struct item *i) { return i->value.s; } int g(struct item *i) { return i->kind; } char *h(union names *n) { return n->s; }",
    "struct node *f(struct hook *h, struct node *n) { h->with = n; h->call(n); return h->with; }",
    "int f(struct point *p, struct point *q) { uint8_t *b = (uint8_t *)p; memcpy(b, q, sizeof *q); push(p, q, 8); return memcmp(p, q, 8); }",
    "void f(text *t, struct node **all) { push(all, &t, sizeof t); t->text[0] = 'a'; char **names = (char **)all; names[0] = t->text; }",
    "struct node *f(void) { struct node *n = (void *)0; return n ? n : (struct node *)16; }",
]


def seen(tmp_path, code: str) -> list[str]:
    return copied_pointer_bytes([Unit(UNIT, syntax_tree(tmp_path, TYPES + code))])


@pytest.mark.usefixtures("needs_clang")
@pytest.mark.parametrize("name, code", [(name, code) for name, programs in READ.items() for code in programs])
def test_a_program_that_reads_the_bytes_of_a_pointer_as_something_else_is_found(tmp_path, name, code):
    assert seen(tmp_path, code) == [SEEN_AS.format(name=name)]


@pytest.mark.usefixtures("needs_clang")
@pytest.mark.parametrize("code", NOT_READ)
def test_a_program_that_moves_pointers_as_pointers_is_left_alone(tmp_path, code):
    assert seen(tmp_path, code) == []


@pytest.mark.usefixtures("needs_clang")
def test_a_view_that_two_units_share_is_found(tmp_path):
    ends = ["void f(struct node **a) { g(a); }", "void g(void *a) { char *b = a; b[0] = b[1]; }"]
    units = [Unit(f"{index}.c", syntax_tree(tmp_path, f"{TYPES}void g(void *a);{code}", f"{index}.c")) for index, code in enumerate(ends)]
    assert [copied_pointer_bytes([unit]) for unit in units] == [[], []] and copied_pointer_bytes(units) == [SEEN_AS.format(name="char")]


@pytest.mark.usefixtures("needs_clang", "needs_cbmc")
@pytest.mark.parametrize("name", COPIES)
def test_a_copied_pointer_reaches_the_element_that_it_names(tmp_path, name):
    _, _, checked, unproved = both_runs(tmp_path, program(f"{COPIES[name]} {ONE_OF_TWO} {RIGHT} {WRONG}"))
    assert checked == {"wrong"} and unproved == []


@pytest.mark.usefixtures("needs_clang", "needs_cbmc")
@pytest.mark.parametrize("name", LOOKED_AT)
def test_a_copied_pointer_is_compared_by_its_own_value(tmp_path, name):
    _, _, checked, unproved = both_runs(tmp_path, program(LOOKED_AT[name], TOLD_APART))
    assert checked == {"wrong"} and unproved == []


@pytest.mark.usefixtures("needs_clang", "needs_cbmc")
def test_an_assumption_still_chooses_a_pointer_beside_copied_ones(tmp_path):
    _, _, checked, unproved = both_runs(tmp_path, program(f"{COPIES['halves']} {CHOSEN}"))
    assert checked == {"wrong"} and unproved == []


@pytest.mark.usefixtures("needs_clang", "needs_cbmc")
@pytest.mark.parametrize("copy", COPIED_LENGTHS)
def test_a_copy_that_ends_inside_a_pointer_is_reported(tmp_path, copy):
    plain, *_ = both_runs(tmp_path, program(f"{PLACES} {copy}"))
    assert plain == ({CUT_POINTER} if COPIED_LENGTHS[copy] else set())
