from __future__ import annotations

import pytest
from clang_tree_support import UNIT, syntax_tree
from known_object_support import DECLARATIONS, both_runs, cbmc, failed, program, read_unit

from leanc.backends.cbmc.execution import ToolProblem
from leanc.foundation.status import Outcome
from leanc.rules.clang_nodes import Unit
from leanc.rules.inserted_checks import CUT_POINTER, KNOWN_OBJECT
from leanc.rules.pointer_bytes import copied_pointers

FROM = "int *from = &first[1];"
COPIES = {
    "assignment": f"{FROM} int *to = from;",
    "bytes": f"{FROM} int *to = 0; for (int i = 0; i < 8; i++) ((char *)&to)[i] = ((char *)&from)[i];",
    "converted bytes": f"{FROM} int *to = first; for (int i = 0; i < 8; i++) {{ int b = ((unsigned char *)&from)[i]; ((char *)&to)[i] = (char)b; }}",
    "exchanged bytes": f"{FROM} int *to = first; unsigned char *a = (unsigned char *)&to, *b = (unsigned char *)&from;"
    " for (int i = 0; i < 8; i++) { a[i] ^= b[i]; b[i] ^= a[i]; a[i] ^= b[i]; }",
    "single bits": f"{FROM} int *to = 0; unsigned char *a = (unsigned char *)&to, *b = (unsigned char *)&from;"
    " for (int i = 0; i < 8; i++) for (int j = 0; j < 8; j++) if (b[i] >> j & 1) a[i] |= (unsigned char)(1u << j);",
    "a number": f"{FROM} int *to = first; *(unsigned long *)&to = (unsigned long)*(long *)&from;",
    "a struct of bytes": f"struct bytes {{ char b[8]; }}; {FROM} int *to = first; *(struct bytes *)&to = *(struct bytes *)&from;",
    "a double of a union": "union word a, b; a.p = &first[1]; b.p = first; b.d = a.d; int *to = b.p;",
    "a number of a union": "union word a, b; a.p = &first[1]; b.p = first; b.n = a.n; int *to = b.p;",
    "bytes of a union": "union word a, b; a.p = &first[1]; b.p = first; for (int i = 0; i < 8; i++) b.bytes[i] = a.bytes[i]; int *to = b.p;",
    "a tagged number": f"{FROM} unsigned long n; memcpy(&n, &from, sizeof n); n |= 1; int *to = (int *)(n & ~1ul);",
    "a number that moved": "unsigned long n; int *from = first, *to = second; memcpy(&n, &from, sizeof n); n += 4; memcpy(&to, &n, sizeof to);",
    "a view with a pointer before the number": "struct view { int *p; unsigned long n; }; int *to, *row[2] = {first, first}; struct view v;"
    " memcpy(&v, row, sizeof v); v.n += 4; memcpy(row, &v, sizeof v); to = row[1];",
    "one of two numbers": f"{FROM} unsigned long n; memcpy(&n, &from, sizeof n); int *to = nondet_bool() ? (int *)n : &first[1];",
}
ONE_OF_TWO = "int *at[2] = {first, to}, *p = at[nondet_bool()]; *p = 9;"
RIGHT = '__CPROVER_assert(first[0] + first[1] == 9 && *p == 9 && second[0] == 0 && second[1] == 0, "right");'
WRONG = '__CPROVER_assert(first[1] == 0, "wrong");'
HALVES = f"{FROM} int *to = first; for (int i = 0; i < 2; i++) ((unsigned *)&to)[i] = ((unsigned *)&from)[i];"
BY_BYTES = "for (int i = 0; i < 8; i++) ((char *)&to)[i] = ((char *)&from)[i];"
LEFT_AT = {
    "a text": f'const char *text = "aab", *from = text, *to = text + 1; {BY_BYTES} __CPROVER_assert(to[1] == 97, "right"); __CPROVER_assert(to[1] == 98, "wrong");',
    "a number": "int *from = &first[1]; unsigned long n; memcpy(&n, &from, sizeof n); *(int *)n = 9;"
    ' __CPROVER_assert(first[1] == 9 && first[0] == 0, "right"); __CPROVER_assert(first[1] == 0, "wrong");',
    "the end of an array": f"int *from = first + 2, *to = first; {BY_BYTES} to[-1] = 9;"
    ' __CPROVER_assert(first[1] == 9 && first[0] == 0, "right"); __CPROVER_assert(first[1] == 0, "wrong");',
}
PUT_TOGETHER = """struct node *from = &two, *to = &one; const unsigned char *in = (const unsigned char *)&from; unsigned char *out = (unsigned char *)&to;
for (int i = 0; i < 8; i++) { unsigned byte = 0; for (int k = 0; k < 8; k++) byte |= in[i] >> k & 1u ? 1u << k : 0u; out[i] = (unsigned char)byte; }
struct node *at[2] = {&one, to}; at[nondet_bool()]->key = 5; __CPROVER_assert(two.key == 0, "the store is lost"); """
TOLD_APART = f"""{DECLARATIONS}
static _Bool moved(int *p, int k) {{ if (p != first) return 1; return k > 3; }}
static _Bool moved_or_many(int *p, const int *k) {{ return p != first || *k > 3; }}
"""
WITH_NULL, IN_HALVES = "int *p = nondet_bool() ? first : rebuilt(&first[1]);", f"{HALVES} int k = nondet_int(), *many = &k, *p = nondet_bool() ? first : to;"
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
TYPED = """void bzero(void *, unsigned long); struct held { int used; int *cell; struct { unsigned char kind; int *names[1]; } in; }; union either { int *p; int n; };
static void copy(void *to, const void *from, unsigned long n) { if (n != 0) memcpy(to, from, n); }
static void clear(void *place, unsigned long n) { memset((char *)place, 0, n); }
static void add(char *place, unsigned long n) { place += 0; n++; memset(place, 0, n); }
"""
PLACES = "struct held held = {1, first, {2, {first}}}, kept = held, rows[2] = {held, held}; struct { int a, b; } numbers; union either either; int *from = &first[1], *to = first, *one[1] = {first}, *other[1] = {second}, *places[3] = {first, first, first}, *others[3] = {second, second, second}; unsigned low; int k = nondet_int();"
SHORT = "struct held { int used, more, part; }"
KEPT = "typedef struct { char *text; int size; } entry; entry all[2] = {{0}}, *own = all;"
TABLE = "struct entry { int size; char *text; } all[2] = {{0}}, some[2] = {{0}}, (*own)[2] = &all;"
NAMED_AGAIN = (
    f"(void)({SHORT} *)0; memset(&held, 0, sizeof(struct held));",
    f"(void)sizeof({SHORT}); memcpy(&held, &kept, (sizeof(struct held)) * 1);",
    f"(void)_Alignof({SHORT}); struct held part = {{0}}; memcpy(&held, &part, sizeof part);",
    f"(void)({SHORT} *)0; memcpy(rows, &rows[1], sizeof(struct held[1]));",
)
COPIED_LENGTHS = {
    f"{{ {SHORT}; memset(&held, 0, sizeof(struct held)); }}": True,
    f"{{ {SHORT} part = {{0}}; memcpy(&held, &part, sizeof part); }}": True,
    f"{{ {SHORT}; copy(&held, &kept, sizeof(struct held)); }}": True,
    f"__typeof__(({SHORT} *)0) part = (void *)&held; memset(&held, 0, sizeof *part); memset(part, 0, sizeof *part);": True,
    f"memcpy(&held, &kept, sizeof(({{ {SHORT} part = {{0}}; part; }})));": True,
    f"{{ {SHORT} own = {{1, 2, 3}}, other = own; memcpy(&own, &other, sizeof(struct held)); memset(&own, 0, sizeof own); }}": False,
    "{ struct held { int used, *cell; } own = {1, first}, other = own; memcpy(&own, &other, sizeof own); memset(&own, 0, sizeof(struct held)); }": False,
    f"memset(rows, 0, sizeof rows); memset(&held, 0, sizeof(struct held)); {{ {SHORT}; memset(rows, 0, sizeof rows); }}": False,
    "typedef struct held entry; entry own = {0}; { typedef enum { NONE, SOME } entry; memset(&own, 0, sizeof(entry)); }": True,
    f"{KEPT} {{ typedef enum {{ NONE, SOME }} entry; memset(own, 0, sizeof(entry)); }}": True,
    f"{KEPT} {{ typedef enum {{ NONE, SOME }} entry; entry none = NONE; memcpy(own, &none, sizeof none); }}": True,
    f"{KEPT} {{ typedef struct held entry; entry *other = &held; memset(own, 0, 4); memset(other, 0, sizeof(entry)); }}": True,
    f"{KEPT} {{ typedef enum {{ NONE, SOME }} entry; entry kind = SOME; memset(&kind, 0, sizeof(entry)); }} memset(own, 0, sizeof *own); memset(own, 0, 16);": False,
    f"{KEPT} {{ typedef struct {{ int part; }} entry; entry one = {{1}}; (void)one; }} memset(own, 0, 4);": True,
    f"{KEPT} {{ typedef struct {{ int part; }} entry; entry one = {{1}}; (void)one; }} struct box {{ long id; entry in; }} box = {{1, *own}}; memset(&box, 0, 12);": True,
    f"{KEPT} {{ typedef struct {{ int part; }} entry; entry one = {{1}}; (void)one; }} struct box {{ long id; entry in; int more : 4; }} box = {{1, *own}}; memset(&box, 0, 8); memset(&box, 0, 24);": False,
    f"{KEPT} {{ typedef struct {{ int part; }} entry; entry one = {{1}}; (void)one; }} memset(own, 0, sizeof own->text); memset(own, 0, 24);": False,
    f"{KEPT.replace('{ char *text;', '__attribute__((packed)) { int id; char *text;')} {{ typedef struct {{ int part; }} entry; entry one = {{1}}; (void)one; }} memset(own, 0, 8);": True,
    f"typedef char *near __attribute__((aligned(4))); {KEPT.replace('char *text;', 'int id; near text;')} {{ typedef struct {{ int part; }} entry; entry one = {{1}}; (void)one; }} memset(own, 0, 8);": True,
    f"{KEPT} {{ typedef int entry; entry none = 0; memcpy(own, &none, sizeof none); }}": True,
    f"{KEPT} {{ typedef enum {{ NONE, SOME }} entry; entry kind = SOME; memcpy(&kind, own, sizeof kind); }}": False,
    "struct inner { char *text; }; struct entry { int id; struct inner in; } own = {0}; { struct entry { int part; } part = {1}; (void)part; } memset(&own, 0, 12);": True,
    f"{KEPT} {{ typedef int entry; entry none[2] = {{0}}; memcpy(&held, none, 4); memcpy(&held, none, sizeof none); }}": False,
    f"{KEPT} {{ typedef int entry; entry none[3] = {{0}}; memcpy(&held, none, 12); }}": True,
    "typedef enum { OFF, ON } mode; { typedef int mode; mode one = 1; (void)one; } struct box { char *text; mode mode : 4; } box = {0}; memset(&box, 0, 8);": False,
    "typedef enum { OFF, ON } mode; { typedef int mode; mode one = 1; (void)one; } struct box { char *text; mode mode : 4; } box = {0}; memset(&box, 0, 4);": True,
    f"{KEPT} {{ typedef struct {{ int part; }} entry; entry one = {{1}}; (void)one; }} typedef int near __attribute__((aligned(4))); struct box {{ long id; entry in[2]; }} box = {{1}}; near none = 0; memset(&box, none, 24);": False,
    f"{KEPT} {{ typedef struct {{ int part; }} entry; entry one = {{1}}; (void)one; }} typedef int near __attribute__((aligned(4))); struct box {{ long id; entry in[2]; }} box = {{1}}; near none = 0; memset(&box, none, 16);": True,
    f"\n#pragma pack(push, 4)\n{KEPT.replace('char *text;', 'int id; char *text;')}\n#pragma pack(pop)\n{{ typedef struct {{ int part; }} entry; entry one = {{1}}; (void)one; }} memset(own, 0, 8);": True,
    f"{KEPT} memcpy(own, (char *)&all[1] + 4, 4);": True,
    f"{KEPT} memcpy(own, (char *)&all[1] + 8, 8); memcpy(own, (char *)all + 16, sizeof *own); memcpy((char *)own + 8, &all[1], 4);": False,
    f"{TABLE} memset(&all, 0, 12);": True,
    f"{TABLE} memset(own, 0, sizeof *some + 12);": True,
    f"{TABLE} memcpy(own, &some, 12);": True,
    f"{TABLE} memset((struct entry *)own + 1, 0, 12);": True,
    f"{TABLE} memset(own, 0, sizeof *own); memset(own, 0, sizeof **own); memset(own, 0, 24); memset((struct entry *)own + 1, 0, 8); memcpy(own, some, 8); memcpy(own, &some, sizeof some);": False,
    f"{TABLE} struct entry (*both)[1][2] = &((struct entry [1][2]){{{{{{0}}}}}}); memset(both, 0, 28);": True,
    f"{KEPT} entry (*both)[2] = &all; {{ typedef enum {{ NONE, SOME }} entry; memset(both, 0, sizeof(entry[2])); memset(both, 0, sizeof(entry[3])); }}": True,
    f"{KEPT} entry (*both)[2] = &all; {{ typedef enum {{ NONE, SOME }} entry; memset(both, 0, sizeof(entry)); }}": True,
    f"{KEPT.replace('{ char *text;', '__attribute__((packed)) { int id; char *text;')} static entry grid[1][2]; entry (*both)[1][2] = &grid; {{ typedef enum {{ NONE }} entry; memset(both, NONE, 8); }}": True,
    "static struct { int used; int *cell; } own[2]; memset(&own, 0, 12);": True,
    "enum token { WORD }; typedef struct { int id; enum token token; char *text; } token; token own[2] = {{0}}; memset(own, 0, 12);": True,
    "enum token { WORD }; typedef struct { int id; enum token token; char *text; } token; token own[2] = {{0}}; memset(own, 0, 8); memset(own, 0, 24); memset(own, 0, 5);": False,
    "typedef enum { WORD } token; struct token { int id; token token; char *text; } own[2] = {{0}}; memset(own, 0, 8); memset(own, 0, 24); memset(own, 0, 5);": False,
    f"(void)({SHORT} *)0; memset(&held, 0, 12);": True,
    f"(void)({SHORT} *)0; memset(&held, 0, 8);": True,
    "static struct { int used; int *cell; } own[2]; memset(own, 0, 12);": True,
    "static struct { int used; int *cell; } own[2]; memcpy(&own[1], own, 12);": True,
    "static struct { int used; int *cell; } own[2]; memset(own, 0, 8); memset(own, 0, 16); memset(&own[1], 0, 3); memset(own, 0, sizeof own); memcpy(own, &own[1], sizeof own[1]);": False,
    "struct outer { int id; struct { int used; int *cell; }; } outer = {0}; memset(&outer, 0, 20);": True,
    "struct outer { int id; struct { int used; int *cell; }; } outer = {0}; memset(&outer, 0, 16); memset(&outer, 0, 10); memset(&outer, 0, 24);": False,
    f"{KEPT} enum entry {{ NONE, SOME }} kind = SOME; memset(&kind, 0, 2); memset(&kind, 0, sizeof(enum entry)); own->size = kind;": False,
    "struct outer { int id; struct { int used; int *cell; } in; } outer = {0}; memset(&outer, 0, 20);": True,
    "struct outer { int id; struct { int used; int *cell; } in; } outer = {0}; memset(&outer.in, 0, 12);": True,
    "struct outer { int id; struct { int used; int *cell; } in; } outer = {0}; memset(&outer.in, 0, 8); memset(&outer, 0, 8); memset(&outer.in, 0, 16);": False,
    "(void)sizeof(struct fresh { int part; }); memset(&held, 0, sizeof(struct held)); memcpy(rows, &kept, 1 * sizeof kept);": False,
    "memcpy(&to, &from, sizeof *to);": True,
    "int none = 0; memcpy(&to, &none, sizeof none);": True,
    "char raw[24] = {0}; memcpy(places + 1, raw, k == 1 ? 12 : 16);": True,
    "char raw[24] = {0}; memcpy(&held, raw, 12);": True,
    "char raw[24] = {0}; memcpy(&rows[k == 1], raw, 12);": True,
    "char raw[24] = {0}; memcpy(rows + (k == 1), raw, 12);": True,
    "char raw[24] = {0}; static union { struct held held; char all[48]; } block; struct held *made = &block.held; memcpy(made + 1, raw, 12); memcpy(&made[1], raw, 12); memcpy((char *)(made + 1), raw, 12);": False,
    f"char raw[24] = {{0}}; struct held *made = rows; {{ {SHORT}; memcpy(made + 1, raw, sizeof(struct held)); }}": True,
    "char raw[24] = {0}; memcpy(&held, raw, 8); memcpy(&held, raw + 1, 16); memcpy(&to, raw + 3, 8); memcpy(&low, raw, 3); memcpy(raw, &held, 12); memcpy(raw + 2, &to, 4);": False,
    "memmove(places, places + 1, k == 1 ? 4 : 8);": True,
    "memcpy((void *)places, (const void *)others, sizeof *places * 2 - 1);": True,
    "__builtin_memcpy(&to, &from, sizeof *to);": True,
    "memcpy(&one, &other, sizeof(int));": True,
    "memcpy((char *)&to + 4, (char *)&from + 4, 4);": True,
    "memmove((char *)places + 4, (char *)places, 8);": True,
    "memset(&to, 0, sizeof *to);": True,
    "memset(places + 1, 0, (k == 1) * sizeof *places[0]);": True,
    "__builtin_memset((char *)places + 4, 0, 8);": True,
    "bzero(&to, sizeof *to);": True,
    "bzero(&rows[1].cell, k == 1 ? 4 : 8);": True,
    "bzero(&rows[1].cell, sizeof held.cell); bzero(&to, sizeof to); bzero(&numbers, 5);": False,
    "copy(&to, &from, sizeof *to);": True,
    "copy(places, (void *)others, (k & 7ul) * 4 % 24);": True,
    "clear(&to, sizeof *to);": True,
    "memcpy(&held, &kept, sizeof held.used + sizeof *held.cell + 4);": True,
    "memset(&held, 0, k == 1 ? 28 : 24);": True,
    "memmove(rows, &rows[1], sizeof rows[0] - 1);": True,
    "memset(rows + 1, 0, k == 1 ? 28 : 32);": True,
    "copy(&rows[1].cell, &held.cell, 4);": True,
    "memset(&held, 0, (unsigned long)((k == 1 ? 0.375 : 0.0) * sizeof held));": True,
    "memset(places, 0, (_Bool)((k == 1) * sizeof places));": True,
    "memset(places, 0, (_Bool)sizeof places);": True,
    "memset(places, 0, (unsigned long)((k & 1) * 1.5f) * sizeof *places); memset(places, 0, (unsigned)sizeof places);": False,
    "memcpy(&to, &from, sizeof to);": False,
    "copy(&to, &from, sizeof to); copy(&low, &from, sizeof low); clear(&low, sizeof low); add((char *)&to, 7);": False,
    "memcpy(&held, &kept, sizeof held); memset(rows, 0, sizeof rows); memcpy(rows, &held, 20); memset(&held, 0, sizeof held.used);": False,
    "struct held { char *text; int size; } text = {0, 0}, *place = &text; memset(place, 0, 16); memset(place, 0, sizeof *place);": False,
    "struct held { char *text; int size; } text = {0, 0}, *place = &text; memset(place, 0, 2);": True,
    "memmove(&rows[0], &rows[1], sizeof rows[0]); memset(&numbers, 0, 5); memset(&either, 0, 4);": False,
    "memcpy((char *)places + 8, (char *)others + 8, 16);": False,
    "memset(places, 0, sizeof places); memset(places + 1, 0, 2 * sizeof *places); memset(&low, 0, sizeof low);": False,
    "if (0 <= k && k <= 3) memcpy(places, others, (unsigned long)k * sizeof *places);": False,
    "memcpy(&low, &from, sizeof low);": False,
    "unsigned char half[8]; memcpy(half, &from, 4); memcpy(half + 4, (char *)&from + 4, 4);": False,
}
CHOSEN = "int *p; __CPROVER_assume(p == &first[1]); *p = 9; __CPROVER_assert(first[1] == 9 && first[0] == 0, \"right\"); __CPROVER_assert(first[1] == 0, \"wrong\");"
TYPES = """typedef unsigned char uint8_t; typedef unsigned long uintptr_t; void *malloc(unsigned long); void free(void *); int printf(const char *, ...);
void *memcpy(void *, const void *, unsigned long); int memcmp(const void *, const void *, unsigned long); void *realloc(void *, unsigned long);
void *memset(void *, int, unsigned long); void *memmove(void *, const void *, unsigned long);
struct node { int key; struct node *next; }; struct base { int kind; struct node *first; }; struct derived { struct base base; char *name; };
struct point { int x, y; }; struct swapped { struct node *next; int key; }; union value { double d; char *s; struct node *n; };
typedef struct { char *text; unsigned long size; } text; struct item { int kind; union value value; }; struct pool { uint8_t bytes[64]; unsigned long used; };
struct hook { void (*call)(void *); void *with; }; union names { char *s; const char *c; }; typedef struct node *link;
struct view { struct node *first; unsigned long second; }; struct one { struct node *at[2]; unsigned long n; }; struct two { struct node *at; unsigned long n, m; };
struct shape { const char *name; int sides; }; struct square { struct shape shape; long width; char *text; };
"""
PUSH = "static void push(void *items, const void *item, unsigned long size) { memcpy(items, item, size); }\n"
READ = {
    "char": [
        "char f(struct node **a) { char *b = ({ (char *)a; }); return *b; }",
        "void f(struct node **a) { char *b = (char *)a; b[0] = b[1]; }", "char f(struct derived *d) { return *((char *)d + 8); }",
        "struct hidden; char f(struct hidden *h) { return *(char *)h; }",
        "unsigned long strlen(const char *); unsigned long f(struct node **a) { return strlen((char *)a); }",
    ],
    "uint8_t": [
        "struct node *f(struct pool *p) { return (struct node *)(p->bytes + p->used); }",
        "void f(struct pool *p, struct node *n) { memcpy(p->bytes, &n, sizeof n); }",
        "void f(struct node **a, void *b) { push(b, a, 8); uint8_t *c = b; c[0] = 1; }",
        "void f(struct node **a, void (*call)(void *)) { call(a); } int g(void *b) { return *(uint8_t *)b; }",
    ],
    "uintptr_t": [
        "uintptr_t f(struct node *n) { uintptr_t v; memcpy(&v, &n, sizeof v); return v; }",
        "uintptr_t f(struct node *n) { return *(uintptr_t *)realloc(n, 16); }", "void f(struct node **a, uintptr_t v) { memmove(a, &v, 8); }",
        "uintptr_t f(link *a) { uintptr_t v; memcpy(&v, a, sizeof v); return v; }",
    ],
    "unsigned long": ["struct node *f(uintptr_t v) { return (struct node *)v; }"],
    "double": [
        "double f(struct item *i) { return i->value.d; }", "void f(struct item *i, double d) { i->value.d = d; }",
        "double f(struct item *i) { return ((union value *)&i->value)->d; }",
    ],
    "struct point": ["int f(struct node **a, struct point *p) { void *v = p->x ? (void *)a : (void *)p; return ((struct point *)v)->x; }"],
    "unsigned char": ["int f(struct node *a, struct node *b) { return memcmp(a, b, sizeof *a); }"],
    "struct view": ["void f(struct node **a) { struct view v; memcpy(&v, a, sizeof v); }", "void f(link a[2]) { ((struct view *)a)->second += 8; }"],
    "struct one": ["void f(struct one *a) { ((struct two *)a)->n += 8; }", "void f(struct one *a) { ((struct view *)a)->second += 8; }"],
    "struct shape": ["struct shape all[2]; struct square *f(void) { return (struct square *)all; }", "struct square *f(struct shape *s) { s++; return (struct square *)s; }"],
    "struct twin": [
        "void f(void *a) { struct twin { long n; } t; memcpy(&t, a, 8); } void g(struct node *n) { struct twin { struct node *n; } t = {n}; f(&t); }"
    ],
    "struct node": ["int f(struct node *n) { return ((struct swapped *)n)->key; }", "int f(struct node *n) { return ((struct node *)&n)->key; }"],
}
NOT_READ = [
    "typedef int lanes __attribute__((vector_size(16))); lanes f(int *p) { return *(lanes *)p + (lanes)(*(const lanes *)(p + 4)); }",
    "struct node *f(void) { struct node *n = malloc(sizeof *n); n->next = 0; free(n); return 0; }",
    "char *f(struct node *n) { char *b = malloc(4); memset(n, 0, sizeof *n); b[0] = 1; printf(\"%p\", (void *)n); return b; }",
    "void f(struct node *a, struct node *b) { memcpy(a, b, sizeof *a); *a = *b; a = realloc(a, 32); }",
    "int f(struct derived *d) { return ((struct base *)d)->kind; } struct derived *g(struct base *b) { return (struct derived *)b; }",
    "struct shape *all[4]; struct square *f(int i) { struct shape **at = all; at++; return (struct square *)(i ? all[i] : at[0]); }",
    "struct square *f(struct shape *s) { return s->sides == 4 ? (struct square *)s : 0; } struct node *g(struct node **a) { return *(struct node **)((char *)a - 8); }",
    "int f(struct node *n, void *with) { return n == with || (char *)n - (char *)with > 0 || !(void *)n; }",
    "char *f(struct item *i) { return i->value.s; } int g(struct item *i) { return i->kind; } char *h(union names *n) { return n->s; }",
    "struct node *f(struct hook *h, struct node *n) { h->with = n; h->call(n); return h->with; }",
    "int f(struct point *p, struct point *q) { uint8_t *b = (uint8_t *)p; memcpy(b, q, sizeof *q); push(p, q, 8); return memcmp(p, q, 8); }",
    "void f(text *t, struct node **all) { push(all, &t, sizeof t); t->text[0] = 'a'; char **names = (char **)all; names[0] = t->text; }",
    "struct node *f(void) { struct node *n = (void *)0; return n ? n : (struct node *)16; }",
]

PARTS = {
    "double f(struct item *i) { return i->value.d; }": (False, False),
    "void f(struct node **a, uintptr_t v) { memcpy(a, &v, 8); }": (False, False),
    "void f(struct node **a, uint8_t *b) { memcpy(a, b, 8); }": (True, False),
    "void f(struct node **a, uintptr_t v, void *b) { memcpy(a, &v, 8); memset(b, 0, 8); }": (True, False),
    "void f(struct node **a) { *(unsigned *)a = 0; }": (False, True),
    "short f(void *a) { return ((short *)a)[1]; } short g(struct node *n) { return f(&n); }": (False, True),
    "union halves { struct node *n; unsigned h[2]; }; void f(union halves *u, uint8_t *b) { u->h[0] = 0; memcpy(&u->n, b, 8); }": (True, True),
}
SOMEWHERE = {
    "void f(struct node *a, struct node *b) { memcpy(a, b, sizeof *a); }": ("struct node",),
    "void f(link *a, struct derived *d, struct base *b) { memmove(a, a + 1, 8); memcpy(&d->base, b, sizeof d->base); }": ("link", "struct base"),
    "void f(struct node *b) { struct node a[2]; memcpy(a, b, sizeof *a); }": ("struct node",),
    "void f(struct node *b) { struct node a[2]; memcpy(&a[1], b, sizeof a[1]); }": ("struct node",),
    "void f(struct node *b, int n) { struct node a[n]; memcpy(a, b, sizeof a); }": ("struct node",),
    "void f(struct node *b, unsigned long n) { struct node a; memcpy(&a, b, n * sizeof a); }": ("struct node",),
    "void f(struct base *b) { struct derived d; memcpy(&d.base, b, sizeof(struct base)); }": ("struct base",),
    "void f(struct node **a, struct node **b) { push(a, b, sizeof *a); }": ("struct node *",),
    "void f(struct node **slot, struct node *b) { memcpy(slot, &b, sizeof slot); }": ("struct node *",),
    "void f(struct node **slot, struct node *b) { memmove((void *)(slot), &b, sizeof(slot)); }": ("struct node *",),
    "typedef void *copier(void *, const void *, unsigned long); copier *f(struct hook *h, struct node *n) { h->with = n; return memcpy; }": ("struct node",),
    "void f(struct node *b, link *c) { struct node a, d[2]; struct { link at; } e; memcpy(&a, b, sizeof(struct node)); memcpy((d), b, sizeof(d));"
    " memcpy((void *)&e.at, c, sizeof e.at); }": (),
    "void f(struct point *a, struct point *b) { memcpy(a, b, sizeof *a); push(a, b, sizeof *a); }": (),
}


def seen(tmp_path, code: str) -> tuple[str, ...]:
    return copied_pointers([Unit(UNIT, syntax_tree(tmp_path, TYPES + PUSH + code))]).names


@pytest.mark.usefixtures("needs_clang")
@pytest.mark.parametrize("name, code", [(name, code) for name, programs in READ.items() for code in programs])
def test_a_program_that_reads_the_bytes_of_a_pointer_as_something_else_is_found(tmp_path, name, code):
    assert seen(tmp_path, code) == (name,)


@pytest.mark.usefixtures("needs_clang")
@pytest.mark.parametrize("code", NOT_READ)
def test_a_program_that_moves_pointers_as_pointers_is_left_alone(tmp_path, code):
    assert seen(tmp_path, code) == ()


@pytest.mark.usefixtures("needs_clang")
@pytest.mark.parametrize("code", SOMEWHERE)
def test_a_copy_that_fills_a_variable_is_told_from_one_to_any_other_place(tmp_path, code):
    helper = PUSH if "push(" in code else ""
    copied = copied_pointers([Unit(UNIT, syntax_tree(tmp_path, TYPES + helper + code))])
    assert copied.somewhere == SOMEWHERE[code] and copied.names == ()


@pytest.mark.usefixtures("needs_clang")
def test_two_structs_without_a_name_are_told_apart(tmp_path):
    [name] = seen(tmp_path, "void f(void *a) { struct { long n; } t; memcpy(&t, a, 8); }\nvoid g(struct node *n) { struct { struct node *n; } t = {n}; f(&t); }")
    assert name.startswith("struct (unnamed")


@pytest.mark.usefixtures("needs_clang")
@pytest.mark.parametrize("code", PARTS)
def test_a_part_of_a_pointer_is_told_from_a_whole_one(tmp_path, code):
    copied = copied_pointers([Unit(UNIT, syntax_tree(tmp_path, TYPES + code))])
    assert (copied.in_bytes, copied.in_parts) == PARTS[code] and copied.names


@pytest.mark.usefixtures("needs_clang")
def test_a_view_that_two_units_share_is_found(tmp_path):
    ends = ["void f(struct node **a) { g(a); }", "void g(void *a) { char *b = a; b[0] = b[1]; }"]
    units = [Unit(f"{index}.c", syntax_tree(tmp_path, f"{TYPES}void g(void *a);{code}", f"{index}.c")) for index, code in enumerate(ends)]
    assert [copied_pointers([unit]).names for unit in units] == [(), ()] and copied_pointers(units).names == ("char",)


@pytest.mark.usefixtures("needs_clang", "needs_cbmc")
@pytest.mark.parametrize("name", COPIES)
def test_a_copied_pointer_reaches_the_element_that_it_names(tmp_path, name):
    _, _, checked, unproved = both_runs(tmp_path, program(f"{COPIES[name]} {ONE_OF_TWO} {RIGHT} {WRONG}"))
    assert checked == {"wrong"} and unproved == []


@pytest.mark.usefixtures("needs_clang", "needs_cbmc")
def test_a_pointer_copied_in_halves_is_not_proved(tmp_path):
    _, _, checked, _ = both_runs(tmp_path, program(f"{HALVES} {ONE_OF_TWO} {RIGHT}"))
    assert KNOWN_OBJECT in checked


@pytest.mark.usefixtures("needs_clang", "needs_cbmc")
def test_a_store_to_an_object_that_the_copy_lost_is_not_proved(tmp_path):
    plain, _, checked, _ = both_runs(tmp_path, program(PUT_TOGETHER))
    assert plain == set() and KNOWN_OBJECT in checked


@pytest.mark.usefixtures("needs_clang", "needs_cbmc")
@pytest.mark.parametrize("place", LEFT_AT)
def test_a_copied_pointer_names_its_place_everywhere(tmp_path, place):
    _, _, checked, unproved = both_runs(tmp_path, program(LEFT_AT[place]))
    assert checked == {"wrong"} and unproved == []


@pytest.mark.usefixtures("needs_clang", "needs_cbmc")
@pytest.mark.parametrize("name", LOOKED_AT)
def test_a_copied_pointer_is_compared_by_its_own_value(tmp_path, name):
    _, _, checked, unproved = both_runs(tmp_path, program(LOOKED_AT[name], TOLD_APART))
    assert checked == {"wrong"} and unproved == []


@pytest.mark.usefixtures("needs_clang", "needs_cbmc")
def test_an_assumption_still_chooses_a_pointer_beside_copied_ones(tmp_path):
    _, _, checked, unproved = both_runs(tmp_path, program(f"{COPIES['a number of a union']} {CHOSEN}"))
    assert checked == {"wrong"} and unproved == []


@pytest.mark.usefixtures("needs_clang", "needs_cbmc")
@pytest.mark.parametrize("copy", COPIED_LENGTHS)
def test_a_copy_that_ends_inside_a_pointer_is_reported(tmp_path, copy):
    checks = ("--pointer-check", "--unsigned-overflow-check")
    plain = failed(cbmc(tmp_path, read_unit(tmp_path, program(f"{PLACES} {copy}", DECLARATIONS + TYPED)).text, checks=checks))
    assert plain == ({CUT_POINTER} if COPIED_LENGTHS[copy] else set())


@pytest.mark.usefixtures("needs_clang")
@pytest.mark.parametrize("copy", NAMED_AGAIN)
def test_a_length_that_names_a_type_of_an_expression_again_is_refused(tmp_path, copy):
    problem = read_unit(tmp_path, program(f"{PLACES} {copy}", DECLARATIONS + TYPED)).text
    assert isinstance(problem, ToolProblem) and problem.outcome is Outcome.INCONCLUSIVE and "the type `held` is defined in" in problem.summary


@pytest.mark.usefixtures("needs_clang")
def test_a_copy_of_numbers_gets_no_check_beside_a_type_that_the_tree_does_not_show(tmp_path):
    text = read_unit(tmp_path, program(f"{PLACES} (void)({SHORT} *)0; memcpy(first, second, 8); memset((char *)first + 4, 0, 4);", DECLARATIONS + TYPED)).text
    assert "memcpy(first, second, 8); memset((char *)first + 4, 0, 4);" in text
