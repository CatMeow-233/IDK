from __future__ import annotations

import pytest
from enum_operand_support import SOURCE
from known_object_support import both_runs, program, read_unit

from leanc.rules.clang_nodes import ADDRESS_OF, nodes
from leanc.rules.cut_pointers import (
    HIDDEN_TYPE, MOVED_MEMBER, PACKED_POINTER, SHARED_NAME, UNCHECKED_RESULT, WRITTEN_IN_AN_ASSUMPTION, ways_to_cut_a_pointer,
)
from leanc.rules.known_forms import Doubt
from leanc.rules.still_pointers import addresses_that_stay

pytestmark = pytest.mark.usefixtures("needs_clang", "needs_cbmc")

DECLARATIONS = f"""# 1 "{SOURCE}"
typedef unsigned size; unsigned long nondet_ulong(void); _Bool nondet_bool(void); void __CPROVER_assume(_Bool);
void *memcpy(void *, const void *, unsigned long); void *memset(void *, int, unsigned long); int memcmp(const void *, const void *, unsigned long); void bzero(void *, unsigned long);
struct pair; struct pair {{ short a, b; }}; typedef struct {{ int x, y; }} spot;
struct node {{ char name[4]; size level; struct node *next; struct pair pair; spot spot; char mark; }};
static struct node last = {{"b", 2, 0, {{0}}, {{0}}, 0}}, first = {{"a", 1, &last, {{0}}, {{0}}, 0}};
static size sum(const size *all, int n) {{ size s = 0; while (n-- > 0) s += all[n]; return s; }}
static int pairs(const struct pair *all, int n) {{ int s = 0; while (n-- > 0) s += all[n].a; return s; }}
static int spots(const spot *all, int n) {{ int s = 0; while (n-- > 0) s += all[n].x; return s; }}
static int letters(const char *all, int n) {{ int s = 0; while (n-- > 0) s += all[n]; return s; }}
static size *shared; static size *level_of(struct node *n) {{ return &n->level; }}
static int count(const struct node *n) {{ int c = 0; for (; n; n = n->next) c += n->name[0] == 'b'; return c; }}
"""
SET, CLEAR = "static void set(size *at, size v) { *at = v; }", "static void clear(size *at) { memset(at, 0, sizeof *at); }"
COPY = "static void copy(struct node *n, const struct pair *from) { memcpy(&n->pair, from, sizeof *from); }"
STAYS = {
    "a parameter": (SET, "set(&first.level, 3);"),
    "a parameter behind a null check": ("static int read(const size *at) { if (!at || at == 0) return 0; return *at > 1 && at ? 1 : at ? 2 : 3; }", "first.level = read(&first.level);"),
    "a parameter that is handed on": (f"{SET} static void both(size *at, size v) {{ while (at && *at < v) {{ set(at, v); both(at, v - 1); }} }}", "both(&first.level, 3);"),
    "a struct behind a parameter": ("static void both(struct pair *at) { at->a = 1; (*at).b = 2; *at = (struct pair){3, 4}; }", "both(&first.pair);"),
    "a single byte": ("static void mark(char *at) { *at = 'x'; }", "mark(&first.mark); char *at = &last.mark; *at = 'y';"),
    "a local variable": ("", "size *at = &first.level, *const other = at; ++*at; *other += 2;"),
    "a variable that is set later": ("", "size *at; at = &first.level; if (at) *at = 1; while (at) at = 0; for (at = &last.level; at; at = 0) *at = 1;"),
    "one of two members": ("", "size *at = nondet_bool() ? &first.level : &last.level; *at = 1; *(nondet_bool() ? at : &first.level) = 2;"),
    "a result": ("", "*level_of(&first) = 1; size *at = level_of(&last); *at = 2; level_of(&last);"),
    "an address that is only compared": ("", "size *at = &first.level; (void)at; _Bool is_set = at; if (at == &last.level || !is_set) return 1;"),
    "a clear of its own size": (CLEAR, "clear(&first.level); memset(&last.level, 0, (sizeof last.level)); bzero(&last.level, sizeof(unsigned)); memset((char *)&last.level, 0, sizeof(size));"),
    "a clear of a length in numbers": ("", "memset(&first.level, 0, 4); memcpy(&first.level, \"ab\", 2); memset(&first.level, 0, sizeof(int)); memset(&first.mark, 0, (1)); memset(&first.level, 0, sizeof(_Bool));"),
    "a copy of its own size": ("", "size v; memcpy(&v, &first.level, sizeof v); memcpy(&first.level, &v, sizeof first.level); memcmp(&v, &last.level, sizeof v);"),
    "a comparison with the size of its type": ("", "struct pair key = {1, 2}; memcmp(&first.pair, &key, sizeof key); memcmp(&first.pair, &last.pair, sizeof(struct pair)); memcmp(&first.spot, &last.spot, sizeof(spot));"),
    "a clear of a struct": ("", "memset(&first.pair, 0, sizeof first.pair); struct pair *at = &last.pair; memset(at, 0, sizeof *(at)); memcpy(&first.pair, &last.pair, sizeof(first.pair));"),
    "a clear of a struct with a typedef": ("", "memset(&first.spot, 0, sizeof(first.spot));"),
    "a copy of a struct with the size of its type": (
        COPY, "struct pair key = {1, 2}; copy(&first, &key); memcpy(&last.pair, &key, sizeof key); memcpy(&first.pair, &key, sizeof(struct pair)); memset(&first.spot, 0, sizeof(spot));",
    ),
    "a copy of a struct with the size of a second name": ("typedef struct pair both;", "both key = {1, 2}; memcpy(&first.pair, &key, sizeof key); memcpy(&last.pair, &key, sizeof(both));"),
    "a statement expression around a store": ("", "({ size *at; at = &first.level; *at = 1; });"),
}
LEAVES = {
    "a parameter that steps": ("static void set(size *at) { at++; *at = 1; }", "set(&first.level);"),
    "a single byte and a step": ("static void mark(char *at, int i) { at[i] = 0; }", "mark(&first.mark, 1);"),
    "a number as bytes": ("static void mark(char *at) { *at = 'x'; }", "mark((char *)&first.level);"),
    "a parameter with an index": ("static void set(size *at, int i) { at[i] = 1; }", "set(&first.level, 1);"),
    "a parameter that is changed through its address": ("static void set(size *at) { size **kept = &at; ++*kept; *at = 1; }", "set(&first.level);"),
    "a parameter whose place is taken again": ("static void set(size *at) { (&*at)[1] = 1; (&__extension__ *at)[1] = 1; }", "set(&first.level);"),
    "a parameter that is handed on to a step": ("static void step(size *at) { *++at = 1; } static void set(size *at) { if (at) step(at); }", "set(&first.level);"),
    "a parameter that calls itself behind its place": ("static void set(size *at, int n) { if (n) set(at + 1, n - 1); else *at = 1; }", "set(&first.level, 1);"),
    "a wider parameter without a prototype": (
        "static void old(); static void use(size *at) { old(at); } static void old(at) unsigned long *at; { *at = 1; }", "use(&first.level);",
    ),
    "a wider parameter behind a cast": ("static void wide(unsigned long *at) { *at = 1; }", "((void (*)(size *))wide)(&first.level);"),
    "a parameter that is no address": ("static unsigned long number(size *at) { return (unsigned long)at; }", "*(size *)(number(&first.level) + 4) = 1;"),
    "more arguments than parameters": ("static void set(int n, ...) { (void)n; }", "set(1, &first.level);"),
    "a function without a body": ("void outside(size *);", "outside(&first.level);"),
    "a function pointer": (f"{SET} typedef void setter(size *, size);", "setter *f = set; f(&first.level, 1);"),
    "a copy that steps": ("", "size *at = &first.level, *other = at; other += 1; *other = 1;"),
    "a static variable": ("", "static size *at; at = &first.level; ++at; *at = 1;"),
    "a variable of the file": ("static void later(void) { shared[1] = 0; }", "shared = &first.level; later();"),
    "a variable of the file that a function declares": ("static void later(void) { shared[1] = 0; }", "extern size *shared; shared = &first.level; later();"),
    "a variable in a struct": ("", "struct at { size *at; } a = {&first.level}; a.at[1] = 1;"),
    "one of two members and a step": ("", "(nondet_bool() ? &first.level : &last.level)[1] = 1;"),
    "a result and a step": ("", "level_of(&first)[1] = 1;"),
    "a result behind a star and a step": ("", "(*level_of)(&first)[1] = 1;"),
    "a result behind a function pointer": ("", "size *(*f)(struct node *) = level_of; f(&first)[1] = 1;"),
    "a result behind a cast": ("", "*((unsigned long *(*)(struct node *))level_of)(&first) = 1;"),
    "the value of a statement expression": ("", "({ size *at; at = &first.level; })[1] = 1;"),
    "the value in front of an empty statement": ("", "({ size *at = &first.level; at; ; })[1] = 1;"),
    "the value of an assignment": ("", "size *at; (at = &first.level)[1] = 1;"),
    "a clear of another size": (CLEAR, "clear(&first.level); memset(&first.level, 0, sizeof(long));"),
    "a clear of a longer length in numbers": ("", "memset(&first.level, 0, 5);"),
    "a clear of a struct of a length in numbers": ("", "struct { struct one { short only; } one; struct node *next; } x; memset(&x.one, 0, 4);"),
    "a clear of a length behind a cast": ("", "memset(&first.pair, 0, (unsigned char)sizeof first.pair);"),
    "a clear of a multiple of its size": ("", "memset(&first.level, 0, 2 * sizeof first.level);"),
    "a clear behind its place": ("", "memset(&first.level + 1, 0, sizeof first.level);"),
    "a clear with an alignment": ("", "memset(&first.pair, 0, __alignof__ first.pair);"),
    "a clear with the size of the pointer": ("static void clear(size *at) { memset(at, 0, sizeof at); }", "clear(&first.level);"),
    "a clear with the size of another struct of its name": ("", "{ struct pair { long a, b; }; memset(&first.pair, 0, sizeof(struct pair)); }"),
    "a clear with the size of another member": ("", "memset(&first.pair, 0, sizeof first.spot);"),
    "a clear with the size behind another pointer": ("", "struct pair *at = &first.pair; spot *other = &first.spot; other->x = 1; memset(at, 0, sizeof *other);"),
    "a parameter of another struct of its name": (
        "static void old(); static void use(struct pair *at) { old(at); } static void old(at) struct pair { long a, b; } *at; { at->b = 1; }", "use(&first.pair);",
    ),
    "a clear with the size of another type of its name": ("", "{ typedef struct { long x, y; } spot; memset(&first.spot, 0, sizeof(spot)); }"),
    "a clear with the size of another number of its name": ("", "{ typedef unsigned long size; memset(&first.level, 0, sizeof(size)); }"),
    "a clear that the program defines": ("void bzero(void *at, unsigned long n) { ((char *)at)[n] = 0; }", "bzero(&first.level, sizeof first.level);"),
    "a comparison of another size": ("", "memcmp(&first.level, &last.level, 8);"),
    "a comparison with the size of another type": ("", "memcmp(&first.pair, &last.pair, sizeof(spot));"),
    "a copy with the size of another struct of its name": ("", "{ struct pair { long a, b; } key = {1, 2}; memcpy(&first.pair, &key, sizeof key); }"),
    "a copy with the size of another type of its name": ("", "{ typedef struct { long x, y; } spot; spot key = {1, 2}; memcpy(&first.spot, &key, sizeof key); }"),
    "a copy with the size of a struct that is declared for it": ("", "memcpy(&first.pair, &last.pair, sizeof(({ struct pair { long a, b; } key = {1, 2}; key; })));"),
    "a copy with the size of two structs": ("", "struct pair key[2] = {{1, 2}}; memcpy(&first.pair, key, sizeof key);"),
    "a copy with the size of the pointer to its type": (f"{COPY}", "struct pair key = {1, 2}, *from = &key; copy(&last, &key); memcpy(&first.pair, from, sizeof from);"),
}
ON_ONE_LINE = {
    MOVED_MEMBER: ("", "(&first.level)[1] = 1;", "(&first.level)"),
    UNCHECKED_RESULT: ("", "__builtin_add_overflow(1u, 2u, &first.level);", "__builtin_add_overflow"),
    WRITTEN_IN_AN_ASSUMPTION: ("static _Bool is_clear(size *at) {\n*at = 0; return 1; }", "__CPROVER_assume(is_clear(&first.level));", "*at = 0;"),
    PACKED_POINTER: ("struct tight {\nstruct node *next; char mark; } __attribute__((packed));", "struct tight tight = {0}; tight.mark = 1;", "struct node *next;"),
    SHARED_NAME: ("", "{ struct pair { long a, b; };\ntypedef enum { FEW } spot; }", "typedef enum"),
}
ONE_NAME_FOR_TWO_TYPES = {
    "an enum": ("typedef enum { FEW, MANY } kind; struct box { kind kind; struct node *in; };", "struct box x = {FEW, 0}; { typedef struct { int a, b; } kind; memset(&x.kind, 0, sizeof(kind)); }"),
    "an enum with a tag": ("typedef enum kind { FEW, MANY } kind; struct box { kind kind; struct node *in; };", "struct box x = {FEW, 0}; { typedef struct { int a, b; } kind; memset(&x.kind, 0, sizeof(kind)); }"),
    "a number": ("typedef unsigned kind; struct box { kind kind; struct node *in; };", "struct box x = {1, 0}; { typedef struct { int a, b; } kind; memset(&x.kind, 0, sizeof(kind)); }"),
    "another struct": ("struct few { short only; }; typedef struct few kind; struct box { kind kind; struct node *in; };", "struct box x = {{1}, 0}; { typedef struct { long a; } kind; memset(&x.kind, 0, sizeof(kind)); }"),
    "a struct without members": ("typedef struct { } kind; struct box { long id; kind kind; struct node *in; };", "struct box x = {0}; { typedef union { int a; } kind; memset(&x.kind, 0, sizeof(kind)); }"),
    "a tag without members": ("struct kind { }; struct box { long id; struct kind kind; struct node *in; };", "struct box x = {0}; { struct kind { int a; }; memset(&x.kind, 0, sizeof(struct kind)); }"),
    "an enum beside a struct without members": ("typedef struct { } kind; struct box { long id; kind kind[1]; struct node *in; };", "struct box x = {0}; { typedef enum { FEW } kind; memset(x.kind, 0, sizeof(kind)); }"),
    "a struct that another file defines": ("struct kind; void clear(struct kind *at) { struct kind { int a, b; }; memset(at, 0, sizeof(struct kind)); }", ""),
    "a struct behind the name of an enum": ("typedef struct { int a, b; } kind;", "{ typedef enum { FEW, MANY } kind; kind few = FEW; memset(&few, 0, sizeof(kind)); }"),
}
ONE_NAME_FOR_ONE_TYPE = {
    "an enum and a number of two functions": ("static int few(void) { typedef enum { FEW } kind; return (kind)FEW; } static int many(void) { typedef unsigned kind; return (int)(kind)2; }", "few(); many();"),
    "an enum and another struct of two functions": ("static int few(void) { typedef enum { FEW } kind; return (kind)FEW; } static int many(void) { typedef struct pair kind; kind one = {1, 2}; return (int)one.a; }", "few(); many();"),
    "names in two name spaces": ("struct kind { int a; }; typedef enum { FEW, MANY } kind;", "struct kind one = {1}; kind few = FEW; (void)one; (void)few;"),
    "a pointer with the name of its struct": ("struct kind { int a; }; typedef struct kind *kind;", "struct kind one = {1}; kind at = &one; at->a = 2;"),
    "a struct that is declared again": ("struct kind; typedef struct kind kind; struct kind { int a; }; struct kind; typedef struct kind kind;", "kind one = {1}; one.a = 2;"),
    "numbers of two functions": ("static int few(void) { typedef int kind; return (kind)1; } static long many(void) { typedef long kind; return (kind)2; }", "few(); many();"),
    "enums of two functions": ("static int few(void) { typedef enum { FEW } kind; return (kind)FEW; } static int many(void) { typedef enum { MANY } kind; return (kind)MANY; }", "few(); many();"),
    "structs of two functions": ("static int few(void) { struct kind { int a; } one = {1}; return one.a; } static int many(void) { struct kind { long a, b; } one = {1}; return one.b; }", "few(); many();"),
}
USED = "size all[2] = {1, 2}; struct pair two[2] = {{1, 2}}; spot more[2] = {{1, 2}}; sum(all, 2); pairs(two, 2); spots(more, 2); letters(\"ab\", 2);"
ANY_NAME = "unsigned long n = nondet_ulong(); __CPROVER_assume(n <= 3); struct node one = {\"a\", 1, &last, {0}, {0}, 0}; memcpy(one.name, \"xyz\", n);"
TWICE = "(nondet_bool() ? 2 : 1)"
WALKS = {
    "a number that a function reads": (SET, "set(&one.level, sum(all, 2)); __CPROVER_assert(one.level == 3 && count(&one) == 1, CLAIM);", True),
    "a struct that is copied by the size of its type": (
        COPY, "struct pair key = {4, 5}; copy(&one, &key); __CPROVER_assert(one.pair.a == 4 && pairs(two, 2) == 1 && count(&one) == 1, CLAIM);", True,
    ),
    "a number that is cleared": (CLEAR, "clear(&one.level); __CPROVER_assert(one.level == sum(all, 0) && count(&one) == 1, CLAIM);", True),
    "a function that writes one number too many": (
        "static void fill(size *at, int n) { while (n-- > 0) *at++ = 0; }", f"fill(&one.level, {TWICE}); __CPROVER_assert(count(&one) == 1, CLAIM);", False,
    ),
    "a clear of one number too many": ("", f"memset(&one.level, 0, {TWICE} * sizeof one.level); __CPROVER_assert(sum(all, 2) == 3 && count(&one) == 1, CLAIM);", False),
}
ELSEWHERE = f'# 1 "{SOURCE}"\ntypedef unsigned size; '
OF_ANOTHER_FILE = {
    "a function that keeps the place": ("void set(size *);", "void set(size *at) { *at = 1; }", False),
    "a function that steps": ("void set(size *);", "void set(size *at) { at[1] = 1; }", True),
    "one of two functions of a header": ("inline void set(size *at) { *at = 1; }", "inline void set(size *at) { at[1] = 1; }", True),
    "a private function of the same name": ("static void set(size *at) { *at = 1; }", "static void set(size *at) { at[1] = 1; } void other(size *at) { set(at); }", False),
    "a private function and a library function": ("void set(size *);", "static void set(size *at) { *at = 1; } void other(size *at) { set(at); }", True),
}


def _doubts(tmp_path, helper: str, code: str, *others: str) -> list[Doubt]:
    units = []
    for number, text in enumerate((program(f"{USED} {code}", f"{DECLARATIONS}{helper}\n"), *others)):
        (tmp_path / str(number)).mkdir()
        units.append(read_unit(tmp_path / str(number), text))
    return list(ways_to_cut_a_pointer([unit.tree for unit in units], {flow for unit in units for flow in unit.tells.array_flows}))


def _ways(tmp_path, helper: str, code: str, *others: str) -> list[str]:
    return [doubt.why for doubt in _doubts(tmp_path, helper, code, *others)]


@pytest.mark.parametrize("name", STAYS)
def test_the_address_of_a_member_that_is_only_used_in_its_place_writes_no_part_of_a_pointer(tmp_path, name):
    assert _ways(tmp_path, *STAYS[name]) == []


@pytest.mark.parametrize("name", LEAVES)
def test_the_address_of_a_member_that_can_leave_its_place_may_write_a_part_of_a_pointer(tmp_path, name):
    assert MOVED_MEMBER in _ways(tmp_path, *LEAVES[name])


@pytest.mark.parametrize("why", ON_ONE_LINE)
def test_the_line_of_the_reason_is_named(tmp_path, why):
    helper, code, named = ON_ONE_LINE[why]
    text = program(f"{USED}\n{code}", f"{DECLARATIONS}{helper}\n")
    line = next(at for at, written in enumerate(text.split("\n")) if written.startswith(named))
    unit = read_unit(tmp_path, text)
    assert Doubt(why, (SOURCE, line)) in ways_to_cut_a_pointer([unit.tree], unit.tells.array_flows)


def test_a_struct_that_only_a_size_declares_leaves_no_name_to_go_by(tmp_path):
    assert _ways(tmp_path, "", "(void)sizeof(struct pair { long a, b; }); memset(&first.pair, 0, sizeof(struct pair));") == [HIDDEN_TYPE]


@pytest.mark.parametrize("name", ONE_NAME_FOR_TWO_TYPES)
def test_a_struct_and_another_type_of_one_name_leave_no_name_to_go_by(tmp_path, name):
    helper, code = ONE_NAME_FOR_TWO_TYPES[name]
    [doubt] = [doubt for doubt in _doubts(tmp_path, helper, code) if doubt.why == SHARED_NAME]
    assert doubt.place[0] == SOURCE


@pytest.mark.parametrize("name", ONE_NAME_FOR_ONE_TYPE)
def test_names_that_are_told_apart_are_left_alone(tmp_path, name):
    assert _ways(tmp_path, *ONE_NAME_FOR_ONE_TYPE[name]) == []


def test_a_shared_name_counts_in_every_file(tmp_path):
    there = "void set(void) { typedef struct { long a, b; } kind; static kind kept; kept.a = 1; { typedef enum { FEW } kind; static kind few; few = FEW; } }"
    [doubt] = _doubts(tmp_path, "void set(void);", "set();", ELSEWHERE + there)
    assert doubt.why == SHARED_NAME


def test_the_structs_are_counted_in_the_file_of_the_call(tmp_path):
    there = "void *memset(void *, int, unsigned long); struct pair { short a, b; }; void set(struct pair *at) { struct pair { long a, b; }; memset(at, 0, sizeof(struct pair)); }"
    assert MOVED_MEMBER in _ways(tmp_path, "void set(struct pair *);", "set(&first.pair);", ELSEWHERE + there)


@pytest.mark.parametrize("code, stays", [("size *at = &first.level; *at = 1;", True), ("long *at = (long *)&first.level; *at = 1;", False), ("void *at = &first.level; (void)at;", False)])
def test_an_address_is_followed_only_under_its_own_type(tmp_path, code, stays):
    tree = read_unit(tmp_path, program(code, DECLARATIONS)).tree
    [address] = (node for node in nodes(tree.functions["main"]) if node.get("opcode") == ADDRESS_OF)
    assert (addresses_that_stay([tree], {}, [address]) == {id(address)}) == stays


@pytest.mark.parametrize("name", OF_ANOTHER_FILE)
def test_the_functions_of_every_file_that_a_call_can_reach_are_read(tmp_path, name):
    here, there, may_leave = OF_ANOTHER_FILE[name]
    ways = _ways(tmp_path, here, "set(&first.level);", ELSEWHERE + there)
    assert MOVED_MEMBER in ways if may_leave else ways == []


@pytest.mark.parametrize("name", WALKS)
def test_a_walk_beside_the_address_of_a_member_is_proved_where_the_address_stays(tmp_path, name):
    helper, code, is_proved = WALKS[name]
    text = program(f"{USED} {ANY_NAME} {code}", f"{DECLARATIONS}{helper}\n")
    plain, unknown, checked, unproved = both_runs(tmp_path, text, with_own_models=True)
    assert plain == checked == set() and unknown and (unproved == []) == is_proved
