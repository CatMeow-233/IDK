from __future__ import annotations

import re
from itertools import combinations
from pathlib import Path

import pytest
from check_agreement_support import checked_text, whole_program
from inductive_outcome_support import inductive_outcome
from library_model_support import run_tool, symbol_table
from union_support import check_the_claims_natively, claims, converted, judged, program

from leanc.backends.cbmc.operand_conversions import WholeProgram
from leanc.backends.cbmc.symbol_records import TypeSizes, cbmc_records, misread_unions
from leanc.backends.inductive.harness_operands import POINTERS_NOT_TOLD
from leanc.foundation.status import Outcome
from leanc.rules.record_layout import compare_layouts
from leanc.rules.union_arrays import ADDED_MEMBER, START_OF_A_STRUCT
from leanc.toolchain.tools import find_cbmc

TYPES = """# 1 "src/impl.c"
typedef unsigned char byte; typedef unsigned short half; typedef unsigned word; typedef unsigned long size_t;
void *malloc(size_t); void *calloc(size_t, size_t); void free(void *); void *memset(void *, int, size_t);
union cells { word words[2]; byte bytes[8]; };
union one { word words[1]; byte bytes[4]; };
union beside { half whole; half parts[2]; byte low; };
union frame { half length; struct { byte high, low, rest[4]; } wire; byte raw[6]; };
union real { float reals[2]; word bits[2]; };
union grid { half cells[2][2]; word rows[2]; };
struct pixel { half red, blue; };
union pixels { struct pixel pixels[2]; word words[2]; };
struct holder { int n; union { struct { byte kind; union { half pair; byte bytes[2]; } in; } part; word all; } u; };
union widths { byte b; half h; word w; unsigned long l; short s; };
union control { word raw; struct { word on : 1, mode : 3, channel : 4, count : 8, rest : 16; } bits; struct { half low, high; } halves; };
union number { float f; word bits; };
struct item { int number; struct item *next; };
struct value { int kind; union { int number; const char *text; int *cell; struct { size_t count; int *cells; } list; struct { size_t length; const char *text; } string; } as; };
struct node { int kind; union { long number; const struct one_node *one; const struct two_nodes *two; } as; };
struct one_node { struct node *inside; }; struct two_nodes { struct node *left, *right; };
struct entry { int kind; union { int price; int *cell; } u; };
static union cells kept;
static union cells masked(union cells c, word key) { for (int i = 0; i < 2; i++) c.words[i] ^= key; return c; }
static void add(union cells *c, int i, word x) { c->words[i] += x; }
static int first_cell(const struct value *v) { return v->as.list.cells[0]; }
static long value_of(const struct node *node)
{
    if (node->kind == 0) return node->as.number;
    if (node->kind == 1) { long inside = value_of(node->as.one->inside); return -inside; }
    long left = value_of(node->as.two->left); long right = value_of(node->as.two->right);
    return left + right;
}
static void put(void **place, void *thing) { *place = thing; }
static int walk(int n, const struct value *outer, int *cells)
{
    struct value here; here.kind = n; here.as.cell = &cells[n];
    int *seen = outer ? outer->as.cell : 0;
    int below = n ? walk(n - 1, &here, cells) : 0;
    return below * 10 + (seen ? *seen : 0);
}
static int walk_by_a_cast(int n, void **outer, int *cells)
{
    struct entry here; here.kind = n; here.u.cell = &cells[n];
    int *seen = outer ? *outer : 0;
    int below = n ? walk_by_a_cast(n - 1, (void **)&here.u.cell, cells) : 0;
    return below * 10 + (seen ? *seen : 0);
}
"""
UPDATED_IN_A_LOOP = "for (int i = 0; i < 2; i++) c.words[i] ^= 0x01020304;"
CASES = {
    "an element updated in a loop": (
        f"union cells c = {{{{0, 0}}}}; c.words[0] = v; {UPDATED_IN_A_LOOP}", "c.bytes[0] == (byte)(v ^ 4) && c.words[0] == (v ^ 0x01020304)", "c.bytes[0] == (byte)v",
    ),
    "an array of one element": ("union one o = {{v}}; for (int i = 0; i < 1; i++) o.words[i]++;", "o.bytes[0] == (byte)(v + 1)", "o.bytes[0] == (byte)(v + 2)"),
    "an index that is a constant object": (
        "static const int first = 0; union cells c = {{0, 0}}; c.words[0] = v; c.words[first] += 100;", "c.bytes[0] == (byte)(v + 100)", "c.bytes[0] == (byte)(v + 200)",
    ),
    "a static union behind a pointer": (
        "kept.words[0] = v; kept.words[1] = 0; add(&kept, 0, 100);", "kept.bytes[0] == (byte)(v + 100)", "kept.bytes[0] == (byte)(v + 200)",
    ),
    "a union that a function returns": (
        "union cells c = {{v, 7}}; c = masked(c, 0xff);", "c.bytes[0] == (byte)(v ^ 0xff) && c.bytes[4] == (7 ^ 0xff)", "c.bytes[0] == (byte)v",
    ),
    "a union in a heap block": (
        "union cells *c = malloc(2 * sizeof *c); c[1].words[0] = v; c[1].words[1] = 0; add(c + 1, 0, 100); byte b = c[1].bytes[0]; free(c);",
        "b == (byte)(v + 100)", "b == (byte)(v + 200)",
    ),
    "a number beside an array that is read": (
        "union beside b = {0}; b.parts[0] = v; b.parts[1] = v >> 16; int i = 0; b.low = (byte)(b.whole - b.parts[i] + 7);", "b.low == 7", "b.low != 7",
    ),
    "two bytes swapped": (
        "union frame f = {0}; f.length = v; for (int i = 0; i < 1; i++) f.length = (half)(f.raw[i] << 8 | f.raw[i + 1]);",
        "f.length == (half)(v << 8 | (v >> 8 & 255)) && f.wire.high == (byte)(v >> 8) && f.wire.low == (byte)v", "f.length == (half)((v & 255) * 257)",
    ),
    "an array of floats": (
        "union real r = {{0, 0}}; r.reals[0] = v % 1024; for (int i = 0; i < 2; i++) r.reals[i] = r.reals[i] + 1; union number n; n.f = v % 1024 + 1;",
        "r.bits[0] == n.bits && r.bits[1] == 0x3f800000", "r.bits[1] == 0x40000000",
    ),
    "an array of arrays": (
        "union grid g = {{{0}}}; g.rows[0] = v; for (int i = 0; i < 2; i++) for (int j = 0; j < 2; j++) g.cells[i][j] ^= 0x1234;",
        "g.rows[0] == (v ^ 0x12341234) && g.rows[1] == 0x12341234", "g.rows[0] == v",
    ),
    "an array of structs": (
        "union pixels p = {{{0}}}; p.words[0] = v; for (int i = 0; i < 2; i++) p.pixels[i].red += 3;", "(half)p.words[0] == (half)(v + 3)", "(half)p.words[0] == (half)(v + 6)",
    ),
    "a union in a struct in a union": (
        "struct holder h = {0}; h.u.all = v; int i = 1; h.u.part.in.bytes[i] ^= 0x55;", "h.u.all == (v ^ 0x55000000) && h.u.part.in.pair == (half)(v >> 16 ^ 0x5500)", "h.u.all == v",
    ),
    "assigned and copied unions": (
        "union cells a = {{v, 1}}, b, list[2] = {{{3, 4}}, {{5, 6}}}; b = a; int i = 1; list[i] = b; list[i].words[i - 1] += list[0].words[i];",
        "list[1].bytes[0] == (byte)(v + 4) && b.bytes[0] == (byte)v && a.words[1] == list[1].words[1]", "list[1].bytes[0] == (byte)(v + 8)",
    ),
    "numbers of several widths": (
        "union widths u; u.l = (unsigned long)v << 32 | v; u.h += u.b; u.w ^= u.h; u.s = (short)-u.s;", "u.l >> 32 == v && u.b == (byte)-u.s", "u.b == (byte)(v + v)",
    ),
    "bit-fields": (
        "union control c = {.raw = v}; c.bits.on = 1; c.bits.channel = 5; c.bits.count++; c.halves.high ^= 1;",
        "c.raw == (((v & 0xffff000e) | 0x51 | (((v >> 8 & 255) + 1) & 255) << 8) ^ 0x10000)", "c.raw == v",
    ),
    "a float beside a number": (
        "union number n; n.f = v % 1024; word before = n.bits; n.bits ^= 0x80000000; float f = n.f; n.f = -f;", "n.bits == before && f == -(float)(v % 1024)", "f == v % 1024",
    ),
    "a pointer behind a pointer of another type": (
        "int cell = v, other = 7; struct value one = {0}, *p = &one; p->as.cell = &cell; *p->as.cell = 5; int seen = *p->as.cell; p->as.cell = &other;",
        "cell == 5 && seen == 5 && *p->as.cell == 7", "cell == (int)v",
    ),
    "pointers in structs at the same place": (
        'int cells[2] = {(int)v, 3}; struct value list = {1, {.list = {2, cells}}}, string = {2, {.string = {1, "ab"}}}, *p = &string;',
        "first_cell(&list) == (int)v && p->as.string.text[1] == 98", "first_cell(&list) == 3",
    ),
    "a tree on the heap": (
        "struct node *a = malloc(sizeof *a), *b = malloc(sizeof *b), sum = {2}, minus = {1}; struct two_nodes both = {a, b}; struct one_node one = {&sum}; a->kind = b->kind = 0; "
        "a->as.number = v; b->as.number = 3; sum.as.two = &both; minus.as.one = &one; long value = value_of(&minus); free(a); free(b);",
        "value == -((long)v + 3)", "value == 3",
    ),
    "the pointer of an outer call": ("int cells[3] = {5, 6, 7}; int seen = walk(2, 0, cells);", "seen == 670", "seen == 560"),
    "the pointer of an outer call behind a cast": ("int cells[3] = {5, 6, 7}; int seen = walk_by_a_cast(2, 0, cells);", "seen == 670", "seen == 560"),
    "a pointer that a cast stores": (
        "int cell = v; struct entry e = {0}, *p = &e; put((void **)&p->u.cell, &cell); *(int *)*(void **)&p->u = 5;", "cell == 5 && *p->u.cell == 5", "cell == (int)v",
    ),
    "a union that typeof defines": (
        "__typeof__(union { word words[2]; byte bytes[8]; }) m = {{v, 1}}; for (int i = 0; i < 1; i++) m.words[i] ^= 5;", "m.bytes[0] == (byte)(v ^ 5)", "m.bytes[0] == (byte)v",
    ),
    "texts that start a union with pointers": (
        """struct kid { int k; } kid = {5}; union small { char tag[4]; double *d; struct { struct kid *p; long c; } l; };
        struct { int kind; union small u; int after; } s = {1, {{"xyz"}}, 2};
        union small a = {"abc"}, b = {{"abc",}}, c = {.tag = {"abc"}}, d[2] = {{"ab" "c"}, {.l = {&kid, 1}}}; a.tag[0] = v;""",
        "a.tag[0] == (char)v && b.tag[1] == 'b' && c.tag[2] == 'c' && d[0].tag[2] == 'c' && d[1].l.p->k == 5 && s.u.tag[1] == 'y' && s.after == 2",
        "a.tag[0] == 'a'",
    ),
    "a type that is named after itself": (
        "typedef enum { NONE, ONE, TWO } state; typedef int number; typedef struct { state now; state *next; } step; union { step step; state states[2]; byte bytes[8]; } u = {{ONE, 0}}; "
        "for (int i = 0; i < 2; i++) u.states[i] = (state)(u.states[i] + (int)(v & 1));", "u.bytes[0] == 1 + (v & 1) && u.step.now == 1 + (v & 1)", "u.bytes[0] == 1 + 2 * (v & 1)",
    ),
    "unions that a cast and a literal define": (
        "word room[2] = {v, 1}; for (int i = 0; i < 1; i++) ((union { word words[2]; byte bytes[8]; } *)room)->words[i] ^= 5; "
        "byte second = ((union { word n; byte b[4]; }){room[0]}).b[1], third = ((union { word n; byte b[4]; }){.n = v}).b[2];",
        "room[0] == (v ^ 5) && second == (byte)(v >> 8) && third == (byte)(v >> 16)", "room[0] == v",
    ),
}
RIGHT_TODAY = {
    "two bytes swapped", "a union in a struct in a union", "numbers of several widths", "bit-fields", "a float beside a number", "unions that a cast and a literal define",
    "a type that is named after itself",
    "texts that start a union with pointers",
}
OPTIONS = ("--unwind", "9", "--unwinding-assertions", "--object-bits", "10", "--pointer-check")


def _judged(directory: Path, text: str) -> dict[str, tuple[bool, bool]]:
    return judged(directory, CASES, text, *OPTIONS)


def test_every_claim_is_judged_as_the_compiled_program_does(tmp_path):
    check_the_claims_natively(tmp_path, TYPES, CASES)
    as_written = program(TYPES, CASES, claims(CASES))
    assert {name for name, found in _judged(tmp_path, as_written).items() if found == (True, False)} == RIGHT_TODAY
    assert set(_judged(tmp_path, converted(tmp_path, as_written)).values()) == {(True, False)}


NAME_RE, UNION_NAME = re.compile(r"[\w!@$]*#\d+(?:\[\[\w+\]\]|\.\.[\w$]+)+"), "..$anon"
JOINED_LINES_RE, NUMBER_RE = re.compile(r"\n +(?! *guard: )"), re.compile(r"^(?:\(\d+\)|\(sliced\)) *")


def _read_by_the_name_of_a_member(steps: str) -> list[str]:
    lines = (NUMBER_RE.sub("", line) for line in JOINED_LINES_RE.sub(" ", steps).splitlines())
    halves = (line.partition(" == ") for line in lines if line.strip() and not line.startswith(("//", "SHARED_WRITE")))
    return [
        f"{left}{equals}{right}" for left, equals, right in halves
        if (UNION_NAME not in left or not equals) and any(UNION_NAME in name for name in NAME_RE.findall(right if equals else left))
    ]


def test_no_value_is_read_by_the_name_of_a_member(tmp_path):
    (tmp_path / "cases.i").write_text(converted(tmp_path, program(TYPES, CASES, claims(CASES))), encoding="utf-8")
    steps = run_tool([str(find_cbmc()), "cases.i", *OPTIONS, "--program-only"], tmp_path).stdout
    assert "Program constraints:" in steps and UNION_NAME in steps and _read_by_the_name_of_a_member(steps) == []
    assert misread_unions(symbol_table(tmp_path, "cases.i")) == []


VIEWS = """# 1 "src/impl.c"
struct place; void *malloc(unsigned long); void free(void *); void __CPROVER_assert(_Bool, const char *);
union view {
    char raw[40]; struct { unsigned char tag; struct place *one; } a; struct { unsigned x, y, z; struct place *one; unsigned short k; struct place *two; char end; } b;
    struct { struct place *one, *two; char end; } c; struct { double real; char text[3]; unsigned short n; struct place *one; } d;
    struct { unsigned flag : 3; struct place *one; } bits; struct { struct place *one, *two; } both;
};
struct place { union view view; int number; };
int main(void)
{
    union view *v = malloc(sizeof *v); struct place m, n; m.number = 5; n.number = 6;
    v->a.one = &m; int a = v->a.one->number; v->b.two = &n; v->b.one = &m; int b = v->b.one->number + v->b.two->number; v->d.one = &n; int d = v->d.one->number;
    v->bits.one = &m; v->bits.flag = 7; int bits = v->bits.one->number + v->bits.flag; v->both.two = &n; int both = v->c.two->number; free(v);
    __CPROVER_assert(a == 5 && b == 11 && d == 6 && bits == 12 && both == 6, "numbers"); return 0;
}
"""


def test_a_second_view_names_only_the_pointers(tmp_path):
    text = converted(tmp_path, VIEWS)
    for name, content in (("before.i", VIEWS), ("after.i", text)):
        (tmp_path / name).write_text(content)
    before, after = (symbol_table(tmp_path, name) for name in ("before.i", "after.i"))
    assert misread_unions(before) == ["src/impl.c:2: union view"] and misread_unions(after) == []
    named = {(place.kind, place.begin // 64) for place in TypeSizes(after).places(after["tag-view"].type_node) if place.is_named}
    assert named == {("pointer", number) for number in (0, 1, 2, 4)} and text.count(START_OF_A_STRUCT) == 4
    assert compare_layouts(*(cbmc_records(table, str(tmp_path)) for table in (after, before)), lambda record: True) == []
    assert "VERIFICATION SUCCESSFUL" in run_tool([str(find_cbmc()), "after.i", "--pointer-check", "--bounds-check"], tmp_path).stdout


CHILDREN = """# 1 "src/impl.c"
struct json {
    int kind;
    union {
        long number;
        const char *text;
        struct { struct json *items; unsigned long count; } list;
    } as;
};
static long total(const struct json *json)
{
    if (json->kind == 0) return json->as.number;
    if (json->kind == 1) return json->as.text[0];
    long sum = 0;
    for (unsigned long i = 0; i < json->as.list.count; i++) sum += total(&json->as.list.items[i]);
    return sum;
}
int nondet_int(void); void __CPROVER_assert(_Bool, const char *);
int main(void)
{
    struct json inside[2] = {{0, {2}}, {1, {.text = "x"}}}, outside[2] = {{2, {.list = {inside, 2}}}, {0, {1}}}, all = {2, {.list = {outside, 2}}};
    int number = nondet_int(); inside[0].as.number = number;
    __CPROVER_assert(total(&all) == (long)number + 121, "total"); return 0;
}
"""
STEPS_RE = re.compile(r"^size of program expression: (\d+) steps$", re.M)


def test_symex_follows_the_pointers_of_a_value_that_is_known(tmp_path):
    for name, text in (("before.i", CHILDREN), ("after.i", converted(tmp_path, CHILDREN))):
        (tmp_path / name).write_text(text)
    before, after = (cbmc_records(symbol_table(tmp_path, name), str(tmp_path)) for name in ("before.i", "after.i"))
    assert compare_layouts(after, before, lambda record: True) == [] and len(after.records) == len(before.records) == 3
    done = run_tool([str(find_cbmc()), "after.i", "--unwind", "5", "--unwinding-assertions", "--pointer-check"], tmp_path).stdout
    assert "VERIFICATION SUCCESSFUL" in done and int(STEPS_RE.search(done)[1]) < 1000


BIT_FIELD = "unsigned f : 5;"
MEMBERS = (
    "char r[5];", "short h[3];", "int a;", "struct { char k; int n; } s;", "struct { char k; char *p; } q;", "char *p;", "struct { char *a, *b; } two;", BIT_FIELD, "double d;",
    "struct { long x; char y[3]; } e;", "__int128 w;", "long double l;", "float v[3];", "struct { short c; struct { char z; char *deep; } in; } n;", "_Bool t[2];",
)
AROUND = (
    "union {name} {{ {members} }};", "#pragma pack(push, 2)\nunion {name} {{ {members} }};\n#pragma pack(pop)", "union __attribute__((aligned(16))) {name} {{ {members} }};",
    "union {name} {{ struct {{ char first; union {{ {members} }}; char last; }} inside; char bytes[3]; }};",
)


def test_no_union_changes_its_size_or_its_places(tmp_path):
    pairs = [(around, " ".join(pair)) for around in AROUND for pair in combinations(MEMBERS, 2) if "pragma" not in around or BIT_FIELD not in pair]
    unions = "\n".join(around.format(name=f"numbered_{number}", members=members) for number, (around, members) in enumerate(pairs))
    objects = " ".join(f"union numbered_{number} object_{number};" for number in range(len(pairs)))
    unit = f'# 1 "src/impl.c"\n{unions}\nvoid *malloc(unsigned long); int main(void) {{ {objects} return malloc(1) != 0; }}\n'
    (tmp_path / "before.i").write_text(unit)
    (tmp_path / "after.i").write_text(converted(tmp_path, unit))
    before, after = (symbol_table(tmp_path, name) for name in ("before.i", "after.i"))
    records = cbmc_records(before, str(tmp_path))
    assert compare_layouts(cbmc_records(after, str(tmp_path)), records, lambda record: True) == [] and len(records.records) > len(pairs)
    assert misread_unions(after) == [] and len(misread_unions(before)) > 0.8 * len(pairs)


NODES = """# 1 "src/impl.c"
void *malloc(unsigned long); void *calloc(unsigned long, unsigned long);
typedef struct node Node;
struct node { int kind; union { long number; UNION_MEMBERS } as; };
"""
OPERANDS, NAMED = "Node *operand; struct { struct node *left; const Node *right; } pair;", "Node *operand; char name[8]; struct { enum { PLUS } op; short depth; Node *left; } term;"
MALLOC = "Node *made(void) { return malloc(sizeof(Node)); }"
IN_USE = {
    "a block with any content": (MALLOC, True),
    "a cleared block": ("Node *f(void) { return calloc(1, sizeof(Node)); }", False),
    "a variable without a value": ("int f(void) { Node n; n.kind = 1; return n.kind; }", True),
    "a variable that starts in part": ("int f(void) { Node n = {.as.number = 1}, list[2]; return n.kind; }", True),
    "a variable that is cleared": ("int f(void) { Node n = {0}, m = {{0}}; static Node k; return n.kind + k.kind; }", False),
    "a pointer to a pointer from a cast": (f"{MALLOC} void put(void **p) {{ *p = 0; }} void g(Node *n) {{ put((void **)&n->as.operand); }}", False),
    "a cast to the same pointers": (f"{MALLOC} Node *f(void *p) {{ Node *n = p; return n; }}", True),
    "a cast to other pointers": (f"{MALLOC} char f(void *p) {{ struct text {{ char *at; }} *t = p; return *t->at; }}", False),
    "a null pointer": (f"{MALLOC} int f(Node *n) {{ return n == (void *)0; }}", True),
    "memory that is given back": (f"{MALLOC} void free(void *); void f(Node *n) {{ free(n); }}", True),
    "memory seen as bytes": (f"{MALLOC} char f(Node *n) {{ return *(char *)n; }}", False),
    "any memory seen as numbers": (f"{MALLOC} int f(const void *p) {{ return *(const int *)p; }}", False),
    "a number as an address": (f"{MALLOC} char *f(unsigned long n) {{ return *(char **)n; }}", False),
    "a copied node": (f"{MALLOC} void f(Node *n, const struct node *m) {{ __builtin_memcpy(n, m, sizeof *n); }}", True),
    "a copied pointer": (f"{MALLOC} void f(void **p, Node **n) {{ __builtin_memcpy(&p, &n, sizeof p); }}", False),
    "an argument of a list": (f"{MALLOC} void f(int n, ...) {{ __builtin_va_list l; __builtin_va_start(l, n); *__builtin_va_arg(l, void **) = 0; }}", False),
    "a struct of a list": (f"struct text {{ char *at; }}; {MALLOC} char f(int n, ...) {{ __builtin_va_list l; __builtin_va_start(l, n); return *__builtin_va_arg(l, struct text).at; }}", False),
    "a union of pointers to pointers": (f"{MALLOC} void f(Node **n) {{ union {{ Node **n; void **p; }} u = {{n}}; *u.p = 0; }}", False),
}


@pytest.mark.parametrize("members", [OPERANDS, NAMED])
@pytest.mark.parametrize("name", sorted(IN_USE))
def test_pointers_keep_their_names_where_nothing_reads_them_as_others(tmp_path, name, members):
    code, keeps_names = IN_USE[name]
    unit = f"{NODES.replace('UNION_MEMBERS', members)}{code}\n"
    text = whole_program(checked_text(tmp_path, unit, ()))
    marked = {member for member in ("operand", "pair", "name", "term") if f"{ADDED_MEMBER}mark_{member} : 1;" in text}
    has_arrays = members == NAMED
    assert marked == ({"name", "term"} if has_arrays else set()) if keeps_names else ({"operand", "name", "term"} if has_arrays else {"operand", "pair"}), text
    assert (f"{START_OF_A_STRUCT}term;" in text) is (has_arrays and keeps_names)
    (tmp_path / "unit.i").write_text(text)
    assert misread_unions(symbol_table(tmp_path, "unit.i")) == []


@pytest.mark.parametrize("told, keeps_names", [
    (WholeProgram(), False),
    (WholeProgram(unions_that_start_open=frozenset({"malloc"})), True),
    (WholeProgram(unions_that_start_open=frozenset({"n"}), pointers_read_as_others=frozenset({"struct node *"})), True),
    (WholeProgram(unions_that_start_open=frozenset({"n"}), pointers_read_as_others=frozenset({"void *"})), False),
    (WholeProgram(unions_that_start_open=frozenset({"n"}), pointers_beside_others=frozenset({"struct node *", "void **"})), False),
    (WholeProgram(unions_that_start_open=frozenset({"n"}), pointers_between_units=frozenset({"put:0 as void **", "put:1 as void **"})), True),
    (WholeProgram(unions_that_start_open=frozenset({"n"}), pointers_between_units=frozenset({"put:0 as void **", "put:0 as struct node **"})), False),
])
def test_one_unit_decides_for_all(tmp_path, told, keeps_names):
    unit = checked_text(tmp_path, f"{NODES.replace('UNION_MEMBERS', OPERANDS)}void put(Node **n) {{ (*n)->as.number = 0; }}\n", ())
    assert unit.tells.pointers_in_unions == unit.tells.pointers_beside_others == {"struct node *"}
    assert "put:0 as struct node **" in unit.tells.pointers_between_units
    assert (ADDED_MEMBER in unit.text_beside(told)) is not keeps_names


SHARED = "void put(Node **); Node **kept(Node *); extern const Node shelf[]; void each(void (*)(Node *));"
OTHER_UNITS = {
    "the same text": (f"{NODES.replace('UNION_MEMBERS', OPERANDS)}{SHARED}", True),
    "the tag and a length": (f"{NODES.replace('UNION_MEMBERS', OPERANDS)}void put(struct node **n) {{ }} const struct node shelf[3];", True),
    "a type of its own": ("struct text { char *at; }; struct text *first(void);", True),
    "another parameter": ("struct text { char *at; }; void put(struct text **);", False),
    "a parameter of any type": ("void put(void *);", False),
    "another result": ("struct text { char *at; }; struct node; struct text **kept(struct node *);", False),
    "another object": ("extern struct text { char *at; } shelf[];", False),
    "another object in a block": ("struct text { char *at; }; void f(void) { extern struct text shelf[]; shelf[0].at = 0; }", False),
    "another function in a block": ("struct text { char *at; }; void f(void) { void put(struct text **); put(0); }", False),
    "a variable of its own in a block": ("struct text { char *at; }; void f(void) { struct text shelf[2], *kept = shelf; kept->at = 0; }", True),
    "another function that is called back": ("struct text; void each(void (*)(struct text *));", False),
    "another struct of this name": ("struct node { int kind; union { long number; char *text; } as; };", False),
    "another type of this name": ("typedef struct text { char *at; } Node;", False),
}


@pytest.mark.parametrize("name", sorted(OTHER_UNITS))
def test_units_that_read_one_object_as_two_types_lose_the_names(tmp_path, name):
    other, keeps_names = OTHER_UNITS[name]
    units = f"{NODES.replace('UNION_MEMBERS', OPERANDS)}{MALLOC}{SHARED}", other
    first, second = (checked_text(tmp_path / str(number), f"{unit}\n", ()).tells for number, unit in enumerate(units))
    assert first.pointer_reads.leave_the_names_of(frozenset({"struct node *"}))
    assert (first | second).pointer_reads.leave_the_names_of(frozenset({"struct node *"})) is keeps_names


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
CASTS = {"void *": ("int *cell = 0; void **place = (void **)&cell; (void)place;\n", Outcome.ERROR), "int *": ("void *cell = 0; int **place = (int **)&cell; (void)place;\n", Outcome.PASS)}


@pytest.mark.usefixtures("needs_toolchain")
@pytest.mark.parametrize("read", sorted(CASTS))
def test_a_cast_that_only_the_inductive_harness_has(tmp_path, read):
    cast, outcome = CASTS[read]
    result = inductive_outcome(tmp_path, POINTED, COUNTDOWN, in_the_harness=cast)
    assert result.outcome is outcome and (outcome is Outcome.PASS or POINTERS_NOT_TOLD in result.summary), result.summary
