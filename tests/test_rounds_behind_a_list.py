from __future__ import annotations

import pytest
from enum_operand_support import SOURCE
from known_object_support import both_runs, program, read_unit

from leanc.backends.cbmc.insertions import PointerChecks
from leanc.backends.cbmc.known_objects import SecondRun
from leanc.backends.cbmc.unknown_pointers import Proof
from leanc.rules.cut_pointers import may_cut_a_pointer
from leanc.rules.inserted_checks import OUTSIDE_THE_NAMED_ARRAY
from leanc.rules.pointer_bytes import CopiedPointers

pytestmark = pytest.mark.usefixtures("needs_clang", "needs_cbmc")

DECLARATIONS = f"""# 1 "{SOURCE}"
typedef unsigned size; unsigned long nondet_ulong(void); int nondet_int(void); _Bool nondet_bool(void); char nondet_char(void); void __CPROVER_assume(_Bool);
void *memcpy(void *, const void *, unsigned long); void *memset(void *, int, unsigned long); int strcmp(const char *, const char *);
void *malloc(unsigned long); void free(void *);
int printf(const char *, ...); int snprintf(char *, unsigned long, const char *, ...);
struct node {{ size level; char name[4]; struct node *next; }}; struct row {{ struct row *next; int cells[3]; }}; struct cursor {{ char *at; }};
struct pair {{ short a, b; }}; struct group {{ struct pair pairs[2]; char name[4]; struct group *next; }}; struct walk {{ struct pair *at; }};
struct leaf {{ char name[4]; struct leaf *left, *right; }};
static struct node last = {{2, "b", 0}}; static struct row end = {{0, {{7, 7, 7}}}}; static struct group tail = {{{{{{1, 1}}, {{2, 2}}}}, "b", 0}}; static const int numbers[3] = {{1, 2, 3}};
static int count(const struct node *n, const char *name) {{ int c = 0; for (; n; n = n->next) c += strcmp(n->name, name) == 0; return c; }}
static int groups(const struct group *g, const char *name) {{ int c = 0; for (; g; g = g->next) c += strcmp(g->name, name) == 0; return c; }}
static int printed(const struct node *n) {{ int c = 0; for (; n; n = n->next, c++) printf("%s", n->name); return c; }}
static int sevens(const struct row *r) {{ int c = 0; for (; r; r = r->next) c += r->cells[0] == 7; return c; }}
static void set(size *at) {{ if (at) *at = 5; }}
static struct leaf *put(struct leaf **root, struct leaf *leaf) {{ while (*root) {{ int o = strcmp(leaf->name, (*root)->name); if (o == 0) return *root; root = o < 0 ? &(*root)->left : &(*root)->right; }} *root = leaf; return leaf; }}
"""
RECORDS = """struct two { size a, b; }; struct texts { struct two *first; }; struct flag { char flag, mark; struct node *next; }; static const struct two none;
union either { char *text; struct two *two; size *sizes; }; struct octets { unsigned char a, b, c, d, e, f, g, h; }; union seen { struct node *node; struct two *two; };
union counted { struct node *node; unsigned long number; }; union spread { unsigned long number; struct two *two; };
struct other { struct node *first; size a, b; }; struct based { struct two two; struct node *link; }; struct slot { size kind, more; union { struct node *link; unsigned long number; } as; };
struct table { size count, more; struct { struct node *link; } rows[2]; };
"""
WRITERS = f"""{RECORDS}static void wipe(void *place, unsigned long length) {{ memset(place, 0, length); }}
static void clear(void *place) {{ struct two *two = place; two->a = two->b = 0; }}
static void give(void **to, void *from) {{ *to = from; }}
static _Bool zeroed(char *at) {{ *at = 0; return 1; }}
"""
KEEPERS = """union counted { struct node *node; unsigned long number; }; union idle { char *text; size *sizes; }; static void forget(void **link) { *link = 0; }
static _Bool filled(size *at) { *at = 1; return 1; }
"""
PACKED = """struct __attribute__((packed)) pack { struct pack *other; char name[4]; struct pack *next; }; static struct pack end_of_packs = {0, "b", 0};
static int packs(const struct pack *p, const char *name) { int c = 0; for (; p; p = p->next) c += strcmp(p->name, name) == 0; return c; }
"""
TAGS = "struct tag { char marks[2], text[8]; }; struct item { struct tag tag; struct item *next; };"
AS_LINK, READ = "struct link { struct node *next; };", (
    "__builtin_va_list list; __builtin_va_start(list, count); {0} read = __builtin_va_arg(list, {0}); __builtin_va_end(list); return read;"
)
BESIDE_EVERY_INSERTION = """union bits { char text[8]; long number; float level; }; static const float most = (__builtin_inff ()); char *strncat(char *, const char *, unsigned long);
static int sum(int count, ...) { __builtin_va_list list; __builtin_va_start(list, count); int number = __builtin_va_arg(list, int) + (int)__builtin_va_arg(list, double);
    __builtin_va_end(list); return number; }
static int depth(struct node own, int n) { int r = 0; if (n < 1) goto end; struct node *at = &own; at->name[0]++; r = depth(own, n - 1); r += depth(own, 0); end: return r + own.name[0]; }
static int every(const char *name, _Bool c) {
    union bits u = {{0}}; char text[4] = "a", line[8] = ""; signed char low = 126; float shares[2] = {1.0f, 2.0f}; u.number = 5; u.text[1] = 1; low++;
    strcpy(line, c ? text : 0); strncat(line, name, 3); (c ? shares : 0)[1] /= 3.0f; (c ? text : 0)[(line + 1) - line] = 'b';
    return sum(1, low, shares[1]) + depth((struct node){1, "a", 0}, 1) + (shares[0] < most) + (int)u.level + text[1]; }
"""
DEFINED_IN_AN_EXPRESSION = {
    "a struct that a cast defines": "(void)(struct hidden { int part; } *)0;",
    "a struct that a size defines": "(void)sizeof(struct hidden { int part; });",
    "a struct with an attribute that a size defines": "(void)sizeof(struct __attribute__((packed)) hidden { int part; });",
}
HELPERS = {
    **{
        name: f"static void clear(struct texts *all) {{ {definition} all->first = 0; }} " for name, definition in DEFINED_IN_AN_EXPRESSION.items()
    },
    "a memset behind void": "static void blank(void *place) { memset(place, 0, 12); } ",
    "a variable argument": "static void blank(int count, ...) { __builtin_va_list list; __builtin_va_start(list, count); char *at = __builtin_va_arg(list, char *);"
    " while (count > 0) at[--count] = 0; __builtin_va_end(list); } ",
    "a variable argument that is a number": "static int first(int count, ...) { __builtin_va_list list; __builtin_va_start(list, count); int number = __builtin_va_arg(list, int);"
    " __builtin_va_end(list); return number; } ",
    "a record with a link behind the list": f"{AS_LINK} static struct link as_link(int count, ...) {{ {READ.format('struct link')} }} ",
    "a record of numbers behind the list": f"static struct pair as_pair(int count, ...) {{ {READ.format('struct pair')} }} ",
    "the last array of a member": f"{TAGS} static void mark(struct tag *tag, int at) {{ tag->text[at] = 0; }} ",
    "the last array of a member behind a star": f"{TAGS} static void mark(struct tag *tag, int at) {{ (*tag).text[at] = 0; }} ",
    "an open array in a member": "struct open { int size; char text[]; }; struct around { struct open open; struct node *next; }; ",
    "another array of a member": f"{TAGS} static void mark(struct tag *tag, int at) {{ tag->marks[at] = 0; }} ",
    "the last array of a struct": "struct alone { int size; char text[8]; }; static void mark(struct alone *alone, int at) { alone->text[at] = 0; } ",
    "an element of a vector": "struct wave { int lanes __attribute__((vector_size(8))); struct node *next; }; ",
    "a compound literal as an argument": "static struct node *picked(struct node *n, const struct pair *p) { return p->a ? n : 0; } ",
    "a packed member": "struct tight { size level; struct node *next __attribute__((packed)); }; ",
    "a pointer type of four bytes": "typedef struct node *loose __attribute__((aligned(4))); struct tight { size level; loose next; }; ",
    "a record under a pragma": "\n#pragma pack(push, 4)\nstruct tight { size level; struct node *next; };\n#pragma pack(pop)\n",
    "one type behind void": "static void lend(void *place) { size *at = place; *at = 1; } ",
    "bytes behind void": "static void drop(void *block) { free(block); } ",
}
ONE = "struct node one = {1, \"a\", &last}; unsigned long n = nondet_ulong(); __CPROVER_assume(n <= 3); "
NAMED = f"{ONE} last.level |= n & 1; memcpy(one.name, \"xyz\", n);"
RIGHT = {
    "strcmp": f"{NAMED} __CPROVER_assert(count(&one, \"b\") == 1, CLAIM);",
    "set to zero": f"{ONE} memset(one.name, 0, n); __CPROVER_assert(count(&one, \"b\") == 1, CLAIM);",
    "a text that snprintf writes": f"{ONE} char any[4] = {{nondet_char(), nondet_char()}}; snprintf(one.name, sizeof one.name, \"%s\", any); __CPROVER_assert(count(&one, any) >= 1, CLAIM);",
    "printf": f"{NAMED} __CPROVER_assert(printed(&one) == 2, CLAIM);",
    "numbers": "struct row one = {&end, {0}}; unsigned long n = nondet_ulong(); __CPROVER_assume(n <= 3); memcpy(one.cells, numbers, n * sizeof(int)); __CPROVER_assert(sevens(&one) == 1, CLAIM);",
    "a single member in its place": f"{NAMED} set(&one.level); size *at = &one.level; ++*at; __CPROVER_assert(one.level == 6 && count(&one, \"b\") == 1, CLAIM);",
    "a tree": "static struct leaf m = {\"m\", 0, 0}, any; struct leaf *root = 0; any.name[0] = nondet_char(); put(&root, &m); struct leaf *at = put(&root, &any);"
    " __CPROVER_assert(root == &m && (at == &any || at == &m), CLAIM);",
    "beside every other insertion": f"{NAMED} __CPROVER_assert(every(one.name, 1) == 127 + 3 * 98 + 1 + 98, CLAIM); __CPROVER_assert(count(&one, \"b\") == 1, CLAIM);",
    "beside an assumption about pointers": f"{NAMED} const struct node *start = nondet_bool() ? &one : &last; __CPROVER_assume(start != &last); __CPROVER_assert(count(start, \"b\") == 1, CLAIM);",
}
ROOM, SOME = "(nondet_bool() ? 8 : 4)", "if (nondet_bool())"
BY_A_BUILT_IN = f"{NAMED} for (int i = 0; i < {ROOM}; i++) __builtin_add_overflow(0, 0, one.name + i);"
CURSOR = f"{NAMED} struct cursor c = {{one.name}};"
CUT = {
    "characters behind a cursor": f"{CURSOR} for (int i = 0; i < {ROOM}; i++) c.at[i] = 0;",
    "a kept pointer that walks": f"{NAMED} char *at = one.name, **kept = &at; for (int i = {ROOM}; i > 0; i--) *(*kept)++ = 0;",
    "a cursor that steps by one": f"{CURSOR} for (int i = {ROOM}; i > 0; i--) {{ *c.at = 0; c.at += 1; }}",
    "a cursor behind a cast": f"{CURSOR} for (int i = 0; i < {ROOM}; i++) *(unsigned char *)(c.at + i) = 0;",
    "a cursor of another type": f"{CURSOR} {SOME} *(unsigned long *)c.at = 0;",
    "an array and an assumption": f"{NAMED} __CPROVER_assume(zeroed(one.name + (nondet_bool() ? 6 : 0)));",
    "a single member": f"{NAMED} size *at = &one.level; for (int i = 1; i < (nondet_bool() ? 3 : 1); i++) at[i] = 0;",
    "a single member under another name of its type": f"{NAMED} unsigned *at = &one.level; {SOME} *(at + 2) = 0;",
    "a single member seen as bytes": f"{NAMED} unsigned char *at = (unsigned char *)&one.level; for (int i = 4; i < (nondet_bool() ? 12 : 8); i++) at[i] = 0;",
    "a single member and a library function": f"{NAMED} memset(&one.level, 0, nondet_bool() ? 12 : 4);",
    "a single member and a function of the program": f"{NAMED} wipe(&one.level, nondet_bool() ? 12 : 4);",
    "a single member and a text": f"{ONE} memset(one.name, 0, n); struct flag f = {{1, 1, &last}}; strcpy(&f.flag, nondet_bool() ? \"\" : \"a\"); one.next = f.next;",
    "a single member of a wider type": f"{NAMED} struct flag f = {{1, 1, &last}}; {SOME} *(short *)&f.mark = 0; one.next = f.next;",
    "a struct laid over a text": f"{NAMED} {SOME} *(struct two *)one.name = none;",
    "a struct behind void": f"{NAMED} {SOME} clear(one.name);",
    "a struct behind a pointer to void": f"{NAMED} struct two *two; give((void **)&two, one.name); {SOME} two->b = 0;",
    "a struct through a union": f"{NAMED} union either either = {{one.name}}; {SOME} either.two->b = 0;",
    "a struct through the bytes of a pointer": f"{NAMED} char *at = one.name; struct two *two; memcpy(&two, &at, sizeof two); {SOME} two->b = 0;",
    "a struct through a struct of pointers": f"{CURSOR} {SOME} ((struct texts *)&c)->first->b = 0;",
    "the first part of a record": f"{NAMED} struct based based = {{none, one.next}}; struct two *two = (struct two *)&based; memset(two, 0, 4 + {ROOM}); one.next = based.link;",
    "one block as two records": f"{NAMED} void *block = malloc(sizeof one); if (!block) return 0; struct node *copy = block; *copy = one; struct other *other = block; {SOME} other->a = 0;"
    " one.next = copy->next;",
    "a pointer to another type from a number": f"{NAMED} union counted counted = {{&one}}; struct two *two = (struct two *)counted.number; {SOME} two[1].a = 0;",
    "a table that ends in a record": f"{NAMED} struct table table = {{1, 2, {{{{one.next}}, {{0}}}}}}; memset(&table, 0, 4 + {ROOM}); one.next = table.rows[0].link;",
    "a record that ends in a union": f"{NAMED} struct slot slot = {{1, 2, {{one.next}}}}; memset(&slot, 0, 4 + {ROOM}); one.next = slot.as.link;",
    "a link over two numbers": f"{NAMED} struct other other = {{0, 1, 2}}; struct node **at = &other.first; at[1] = one.next; {SOME} other.a = 0; one.next = at[1];",
}
WALK = "count(&one, \"b\") == 1"
LEAVES_ITS_PLACE = {
    **dict.fromkeys(DEFINED_IN_AN_EXPRESSION, "struct texts all = {0}; clear(&all);"),
    "a step": "size *at = &one.level; ++at;",
    "a sum in place": "size *at = &one.level; at += 1;",
    "an index": "size *at = &one.level; at[0] = 0;",
    "a cast": "char *at = (char *)&one.level; *at = 0;",
    "a memcpy of the pointer": "size *at = &one.level; char *text; memcpy(&text, &at, sizeof text); text[4] = 0;",
    "a union of pointers": "union either either; either.sizes = &one.level; either.text[4] = 0;",
    "the struct around the pointer": "struct lent { size *at; } lent = {&one.level}; ((struct cursor *)&lent)->at[4] = 0;",
    "the real part": "struct wave { _Complex float z; struct node *next; } wave = {0}; float *at = &__real__ wave.z; at[2] = 0;",
    "a memset behind void": "blank(&one.level);",
    "a variable argument": "blank(12, &one.level);",
    "a record with a link behind the list": "one.next = as_link(1, last).next;",
    "an open array in a member": "struct around around = {0}; around.open.text[4] = 0;",
    "a result": "__builtin_add_overflow(0, 0, one.name + 1);",
    "a struct of bytes": "((struct octets *)one.name)->g = 0;",
    "another member of a union that is only filled": "union either either = {.sizes = &one.level}; either.text[4] = 0;",
    "a record and numbers in a union of pointers": "union seen seen = {&one}; seen.two->b = 0;",
    "a record and numbers through a memcpy of the pointer": "struct node *at = &one; struct two *two; memcpy(&two, &at, sizeof two); two->b = 0;",
    "a record and numbers through the address of the pointer": "struct node *at = &one; (*(struct two **)&at)->b = 0;",
    "a record and numbers through a number": "union counted counted = {&one}; union spread spread = {counted.number}; spread.two->b = 0;",
    "a record and numbers in two structs of pointers": "struct lent { struct node *at; int size; } lent = {&one, 1}; struct lost { struct two *at; long size; }; ((struct lost *)&lent)->at->b = 0;",
    "a link and the record behind it": "union level { struct node **link; struct node *node; } level = {&one.next}; level.node->level = 0;",
    "bit-fields and numbers": "struct { size low : 16, high : 16; } fields[1]; ((struct two *)fields)->b = 0;",
    "the struct behind another one with the same members": "struct { size low, high; } halves[1]; ((struct two *)halves)[1].a = 0;",
    "a step beside a compound literal": "char *at = one.name; *(at + (int[2]){0, 1}[1]) = 0;",
    "an arm beside a compound literal": "(one.level ? one.name : (char[8]){0})[1] = 0;",
    "a packed member": "",
    "a pointer type of four bytes": "",
    "a record under a pragma": "",
    "a table of structs as bytes": "struct group group = {0}; char *at = (char *)group.pairs; at[8] = 0;",
    "a row of a table as bytes": "struct group group = {0}; char *at = (char *)&group.pairs[1]; at[4] = 0;",
    "a string function": "struct flag flag = {0}; strcpy(&flag.flag, one.name);",
    "a memset in an assumption": "__CPROVER_assume(memset(one.name, 0, 8) != 0);",
}
KEEPS_ITS_PLACE = {
    "a struct without a name in a size": "one.level = (size)sizeof(struct { int part; }) + (size)sizeof(enum { ONE }); (void)\"(struct node { int part; } *)\";",
    "no address": "one.name[0] = 0;",
    "a parameter": "set(&one.level);",
    "a difference": "size *at = &one.level; if (at - at == 0) *at = 1;",
    "a pointer that is copied as a whole": "size *at = &one.level, *other; memcpy(&other, &at, sizeof other); *other = 1;",
    "a pointer that is forgotten": "struct node *other = &last; forget((void **)&other); set(&one.level);",
    "another array of its type": "size sizes[2] = {0}; sizes[1] = 0; set(&one.level);",
    "another array seen as bytes": "size sizes[2] = {0}; char *text = (char *)sizes; text[1] = 0; set(&one.level);",
    "one type behind void": "size sizes[2] = {0}; lend(sizes); memcpy(one.name, \"abc\", 4);",
    "bytes behind void": "drop(one.name); size *sizes = malloc(8); if (sizes) *sizes = 1;",
    "a variable argument that is a number": "one.level = first(1, 2);",
    "a record of numbers behind the list": "struct pair both = {1, 2}; one.level = as_pair(1, both).a;",
    "another array of a member": "struct item item = {0}; mark(&item.tag, 1); item.tag.text[7] = 0; struct item items[2]; items[1].tag.text[7] = 0;",
    "the last array of a member": "struct item item = {0}; mark(&item.tag, 7);",
    "the last array of a member behind a star": "struct item item = {0}; mark(&item.tag, 7);",
    "an element of a vector": "struct wave wave = {{1, 2}, 0}; wave.lanes[one.level] = 0;",
    "a pointer that is kept as a number": "union counted counted = {&one}, other; other.number = counted.number; other.node->level = 1;",
    "a compound literal as an argument": "picked(&one, &(struct pair){1, 2})->level = 1;",
    "a member of a compound literal": "(&(struct pair){1, 2})->a = 3;",
    "the last array of a struct": "struct alone alone = {0}; mark(&alone, 7);",
    "a result in a variable": "size sum = 0; __builtin_add_overflow(one.level, 1u, &sum);",
    "an assumption that reads": "__CPROVER_assume(strcmp(one.name, last.name) == 0 && one.level == 1);",
    "a checked function in an assumption": "size sizes[2]; filled(sizes); __CPROVER_assume(filled(sizes));",
}
ONE_PACK = "struct pack one = {0, \"a\", &end_of_packs}; unsigned long n = nondet_ulong(); __CPROVER_assume(n <= 3); memcpy(one.name, \"xyz\", n);"
CUT_ALONE = {
    "beside a kept number": (
        "union kept { struct node *node; unsigned long number; }; ",
        f"{CURSOR} union kept k = {{&last}}; __CPROVER_assert(k.number != 0, CLAIM); for (int i = 0; i < {ROOM}; i++) c.at[i] = 0; __CPROVER_assert({WALK}, CLAIM);",
    ),
    "through a record behind the list": (
        f"struct halves {{ int low, high; }}; {HELPERS['a record with a link behind the list']}"
        f"static struct halves as_halves(int count, ...) {{ {READ.format('struct halves')} }} ",
        f"{NAMED} struct link l = {{&last}}; struct halves h = as_halves(1, l); {SOME} h.low = 0; one.next = as_link(1, h).next; __CPROVER_assert({WALK}, CLAIM);",
    ),
    "beside every other insertion": (
        BESIDE_EVERY_INSERTION,
        f"{NAMED} struct cursor c = {{nondet_bool() ? one.name : 0}}; __CPROVER_assume(c.at != 0); every(one.name, 1); for (int i = 0; i < {ROOM}; i++) c.at[i] = 0;"
        f" __CPROVER_assert({WALK}, CLAIM);",
    ),
    "in a packed struct": (
        PACKED, f"{ONE_PACK} struct pack **at = &one.other; {SOME} at[1] = 0; __CPROVER_assert(packs(&one, \"b\") == 1, CLAIM);",
    ),
}
LINKED = """struct cell { KIND union { struct cell *next; HALF half; } u; char name[4]; };
static int cells(const struct cell *c) { int k = 0; for (; c; c = c->u.next) k += c->name[0] == 0; return k; }
"""
TWO_CELLS = (
    "struct cell end = {0}, one = {0}; one.name[1] = 1; one.u.next = &end; unsigned long n = nondet_ulong(); __CPROVER_assume(n <= 3); memset(one.name, 0, n);"
    f" {SOME} {{ WRITE; }} __CPROVER_assert(cells(&one) == 2, CLAIM);"
)
HALF_OF_A_LINK = {
    "a float": ("", "float", "one.u.half = 0"),
    "truth values": ("", "struct { _Bool all[4]; }", "one.u.half.all[0] = one.u.half.all[1] = one.u.half.all[2] = one.u.half.all[3] = 0"),
    "an enumeration": ("", "enum { OFF, ON }", "one.u.half = OFF"),
    "bit-fields": ("", "struct { size low : 16, high : 16; }", "one.u.half.low = 0; one.u.half.high = 0"),
    "a number beside a truth value": ("_Bool kind;", "size", "one.u.half = 0"),
    "a number beside a float": ("float kind;", "size", "one.u.half = 0"),
    "bytes beside a truth value": ("_Bool kind;", "size", "for (int i = 0; i < 4; i++) ((char *)&one.u.next)[i] = 0"),
}
PROOFS = {
    (CopiedPointers(), False, False): Proof.OF_EVERY_POINTER,
    (CopiedPointers(), True, False): Proof.OF_EVERY_POINTER,
    (CopiedPointers(), False, True): Proof.OF_WHOLE_NUMBERS,
    (CopiedPointers(), True, True): Proof.BESIDE_A_CUT_POINTER,
    (CopiedPointers(in_bytes=True), True, False): Proof.BESIDE_A_CUT_POINTER,
    (CopiedPointers(("long",)), True, False): Proof.OF_WHOLE_NUMBERS,
    (CopiedPointers(("long",)), False, True): Proof.OF_WHOLE_NUMBERS,
    (CopiedPointers(("long",)), True, True): Proof.BESIDE_A_CUT_POINTER,
    (CopiedPointers(("char",), in_bytes=True), False, True): Proof.OF_WHOLE_NUMBERS,
    (CopiedPointers(("char",), in_bytes=True), True, False): Proof.BESIDE_A_CUT_POINTER,
    (CopiedPointers(("int",), in_parts=True), True, False): Proof.BESIDE_A_CUT_POINTER,
}


@pytest.mark.parametrize("name", RIGHT)
def test_a_walk_behind_the_last_record_is_proved_by_the_checks_alone(tmp_path, name):
    plain, unknown, checked, unproved = both_runs(tmp_path, program(RIGHT[name], DECLARATIONS + BESIDE_EVERY_INSERTION), with_own_models=True)
    assert plain == checked == set() and unknown and unproved == []


@pytest.mark.parametrize("name", CUT)
def test_the_rest_of_a_link_written_beside_an_array_is_not_proved(tmp_path, name):
    plain, unknown, checked, unproved = both_runs(tmp_path, program(f"{CUT[name]} __CPROVER_assert({WALK}, CLAIM);", DECLARATIONS + WRITERS), with_own_models=True)
    assert plain == checked == set() and unknown and unproved


def test_the_rest_of_a_link_that_a_built_in_writes_is_reported(tmp_path):
    plain = both_runs(tmp_path, program(f"{BY_A_BUILT_IN} __CPROVER_assert({WALK}, CLAIM);", DECLARATIONS + WRITERS), with_own_models=True)[0]
    assert plain == {OUTSIDE_THE_NAMED_ARRAY}


@pytest.mark.parametrize("name", HALF_OF_A_LINK)
def test_half_of_a_link_is_not_proved_whatever_type_writes_it_or_stands_beside_it(tmp_path, name):
    kind, half, write = HALF_OF_A_LINK[name]
    text = program(TWO_CELLS.replace("WRITE", write), DECLARATIONS + LINKED.replace("KIND", kind).replace("HALF", half))
    plain, unknown, checked, unproved = both_runs(tmp_path, text, with_own_models=True)
    assert plain == checked == set() and unknown and unproved


@pytest.mark.parametrize("name", CUT_ALONE)
def test_a_part_of_a_link_is_not_proved_beside_whole_numbers_or_in_a_packed_struct(tmp_path, name):
    more, statements = CUT_ALONE[name]
    plain, unknown, checked, unproved = both_runs(tmp_path, program(statements, DECLARATIONS + more), with_own_models=True)
    assert plain == checked == set() and unknown and unproved


@pytest.mark.parametrize("name", [*LEAVES_ITS_PLACE, *KEEPS_ITS_PLACE])
def test_an_address_that_can_leave_its_place_can_reach_a_part_of_a_pointer(tmp_path, name):
    code, more = (LEAVES_ITS_PLACE[name], RECORDS) if name in LEAVES_ITS_PLACE else (KEEPS_ITS_PLACE[name], KEEPERS)
    unit = read_unit(tmp_path, program(f"struct node one = {{1, \"a\", &last}}; {code}", DECLARATIONS + more + HELPERS.get(name, "")))
    assert may_cut_a_pointer([unit.tree], unit.tells.array_flows) == (name in LEAVES_ITS_PLACE)


@pytest.mark.parametrize("copied, is_refused, may_be_cut", PROOFS)
def test_the_held_checks_prove_every_pointer_only_where_no_part_of_one_can_be_written(copied, is_refused, may_be_cut):
    second = SecondRun.of(copied, is_refused=is_refused, may_be_cut=may_be_cut)
    assert second.proof is PROOFS[copied, is_refused, may_be_cut]
    assert (second.ways[0] is PointerChecks.EVERY_ACCESS) == (not copied.names)
    assert bool(second.ways_to_a_violation) == (copied.names == ("long",) and second.proof is Proof.BESIDE_A_CUT_POINTER)
    assert (second.ways == (PointerChecks.COPIED_BESIDE_AN_OPEN_POINTER,)) == (bool(copied.names) and second.proof is Proof.BESIDE_A_CUT_POINTER)
