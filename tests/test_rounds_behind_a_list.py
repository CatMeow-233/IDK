from __future__ import annotations

import pytest
from enum_operand_support import SOURCE
from known_object_support import both_runs, program

from leanc.backends.cbmc.insertions import PointerChecks
from leanc.backends.cbmc.known_objects import SecondRun
from leanc.backends.cbmc.unknown_pointers import Proof
from leanc.rules.pointer_bytes import CopiedPointers

pytestmark = pytest.mark.usefixtures("needs_clang", "needs_cbmc")

DECLARATIONS = f"""# 1 "{SOURCE}"
typedef unsigned size; unsigned long nondet_ulong(void); int nondet_int(void); _Bool nondet_bool(void); char nondet_char(void); void __CPROVER_assume(_Bool);
void *memcpy(void *, const void *, unsigned long); void *memset(void *, int, unsigned long); int strcmp(const char *, const char *);
int printf(const char *, ...); int snprintf(char *, unsigned long, const char *, ...);
struct node {{ size level; char name[4]; struct node *next; }}; struct row {{ struct row *next; int cells[3]; }}; struct cursor {{ char *at; }};
struct pair {{ short a, b; }}; struct group {{ struct pair pairs[2]; char name[4]; struct group *next; }}; struct walk {{ struct pair *at; }};
struct leaf {{ char name[4]; struct leaf *left, *right; }};
static struct node last = {{2, "b", 0}}; static struct row end = {{0, {{7, 7, 7}}}}; static struct group tail = {{{{{{1, 1}}, {{2, 2}}}}, "b", 0}}; static const int numbers[3] = {{1, 2, 3}};
static int count(const struct node *n, const char *name) {{ int c = 0; for (; n; n = n->next) c += strcmp(n->name, name) == 0; return c; }}
static int groups(const struct group *g, const char *name) {{ int c = 0; for (; g; g = g->next) c += strcmp(g->name, name) == 0; return c; }}
static int printed(const struct node *n) {{ int c = 0; for (; n; n = n->next, c++) printf("%s", n->name); return c; }}
static int sevens(const struct row *r) {{ int c = 0; for (; r; r = r->next) c += r->cells[0] == 7; return c; }}
static struct leaf *put(struct leaf **root, struct leaf *leaf) {{ while (*root) {{ int o = strcmp(leaf->name, (*root)->name); if (o == 0) return *root; root = o < 0 ? &(*root)->left : &(*root)->right; }} *root = leaf; return leaf; }}
"""
ONE = "struct node one = {1, \"a\", &last}; unsigned long n = nondet_ulong(); __CPROVER_assume(n <= 3); "
NAMED = f"{ONE} last.level |= n & 1; memcpy(one.name, \"xyz\", n);"
RIGHT = {
    "strcmp": f"{NAMED} __CPROVER_assert(count(&one, \"b\") == 1, CLAIM);",
    "set to zero": f"{ONE} memset(one.name, 0, n); __CPROVER_assert(count(&one, \"b\") == 1, CLAIM);",
    "a text that snprintf writes": f"{ONE} char any[4] = {{nondet_char(), nondet_char()}}; snprintf(one.name, sizeof one.name, \"%s\", any); __CPROVER_assert(count(&one, any) >= 1, CLAIM);",
    "printf": f"{NAMED} __CPROVER_assert(printed(&one) == 2, CLAIM);",
    "numbers": "struct row one = {&end, {0}}; unsigned long n = nondet_ulong(); __CPROVER_assume(n <= 3); memcpy(one.cells, numbers, n * sizeof(int)); __CPROVER_assert(sevens(&one) == 1, CLAIM);",
    "a tree": "static struct leaf m = {\"m\", 0, 0}, any; struct leaf *root = 0; any.name[0] = nondet_char(); put(&root, &m); struct leaf *at = put(&root, &any);"
    " __CPROVER_assert(root == &m && (at == &any || at == &m), CLAIM);",
    "beside an assumption about pointers": f"{NAMED} const struct node *start = nondet_bool() ? &one : &last; __CPROVER_assume(start != &last); __CPROVER_assert(count(start, \"b\") == 1, CLAIM);",
}
CUT = {
    "characters behind a cursor": f"{NAMED} struct cursor c = {{one.name}}; for (int i = 0; i < (nondet_bool() ? 8 : 4); i++) c.at[i] = 0;",
    "a kept pointer that walks": f"{NAMED} char *at = one.name, **kept = &at; for (int i = nondet_bool() ? 8 : 4; i > 0; i--) *(*kept)++ = 0;",
    "a single member": f"{NAMED} size *at = &one.level; for (int i = 1; i < (nondet_bool() ? 3 : 1); i++) at[i] = 0;",
    "a single member seen as bytes": f"{NAMED} unsigned char *at = (unsigned char *)&one.level; for (int i = 4; i < (nondet_bool() ? 12 : 8); i++) at[i] = 0;",
    "a single member and a library function": f"{NAMED} memset(&one.level, 0, nondet_bool() ? 12 : 4);",
}
WALK = "count(&one, \"b\") == 1"
PROOFS = {
    (CopiedPointers(), False, False): Proof.OF_EVERY_POINTER,
    (CopiedPointers(), True, False): Proof.OF_EVERY_POINTER,
    (CopiedPointers(), False, True): Proof.OF_WHOLE_NUMBERS,
    (CopiedPointers(), True, True): Proof.BESIDE_A_CUT_POINTER,
    (CopiedPointers(in_bytes=True), True, False): Proof.BESIDE_A_CUT_POINTER,
    (CopiedPointers(("long",)), True, True): Proof.OF_WHOLE_NUMBERS,
    (CopiedPointers(("char",), in_bytes=True), False, True): Proof.OF_WHOLE_NUMBERS,
    (CopiedPointers(("char",), in_bytes=True), True, False): Proof.BESIDE_A_CUT_POINTER,
    (CopiedPointers(("int",), in_parts=True), True, False): Proof.BESIDE_A_CUT_POINTER,
}


@pytest.mark.parametrize("name", RIGHT)
def test_a_walk_behind_the_last_record_is_proved_by_the_checks_alone(tmp_path, name):
    plain, unknown, checked, unproved = both_runs(tmp_path, program(RIGHT[name], DECLARATIONS), with_own_models=True)
    assert plain == checked == set() and unknown and unproved == []


@pytest.mark.parametrize("name", CUT)
def test_the_rest_of_a_link_written_beside_an_array_is_not_proved(tmp_path, name):
    plain, unknown, checked, unproved = both_runs(tmp_path, program(f"{CUT[name]} __CPROVER_assert({WALK}, CLAIM);", DECLARATIONS), with_own_models=True)
    assert plain == checked == set() and unknown and unproved


@pytest.mark.parametrize("copied, is_refused, may_be_cut", PROOFS)
def test_the_held_checks_prove_every_pointer_only_where_no_part_of_one_can_be_written(copied, is_refused, may_be_cut):
    second = SecondRun.of(copied, is_refused=is_refused, may_be_cut=may_be_cut)
    assert second.proof is PROOFS[copied, is_refused, may_be_cut]
    assert (second.ways[0] is PointerChecks.EVERY_ACCESS) == (not copied.names)
    assert (second.ways == (PointerChecks.COPIED_BESIDE_AN_OPEN_POINTER,)) == (bool(copied.names) and second.proof is Proof.BESIDE_A_CUT_POINTER)
