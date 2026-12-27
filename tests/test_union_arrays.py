from __future__ import annotations

import re
from pathlib import Path

import pytest
from check_agreement_support import checked_text, whole_program
from enum_operand_support import is_refused_at
from inductive_outcome_support import inductive_outcome
from library_model_support import run_tool, symbol_table
from record_layout_support import layout_project

from leanc.backends.cbmc.argv import build_cbmc_argv
from leanc.backends.cbmc.gate import run_cbmc
from leanc.backends.cbmc.library_models import called_library_functions, known_object_model, refused_calls
from leanc.backends.cbmc.object_sizes import object_sizes
from leanc.backends.cbmc.operand_conversions import PointerChecks
from leanc.backends.cbmc.property_selection import PROPERTY_FLAG
from leanc.backends.cbmc.symbol_records import cbmc_records, unions_with_a_long_array
from leanc.foundation.status import Outcome
from leanc.rules.array_check_functions import ARRAY_STORED
from leanc.rules.record_layout import compare_layouts
from leanc.rules.union_arrays import ADDED_MEMBER, CAST, LONG_ARRAY_IN_A_UNION
from leanc.toolchain.tools import find_cbmc, find_clang

TYPES = """# 1 "src/impl.c"
typedef unsigned char byte;
typedef unsigned long size_t;
void *malloc(size_t); void free(void *); void *memset(void *, int, size_t); void *memcpy(void *, const void *, size_t);
int memcmp(const void *, const void *, size_t); char *strcpy(char *, const char *); size_t strlen(const char *); int strcmp(const char *, const char *);
typedef byte page[128];
typedef byte block __attribute__((vector_size(128)));
struct point { unsigned short x, y; };
struct text { byte kind, length; char letters[198]; };
typedef struct { unsigned id; struct text text; int last; } letter;
union bytes { struct { unsigned short kind, length; } head; byte raw[256]; unsigned word; };
struct packet { unsigned long used; union bytes u; unsigned check; };
union message { struct text text; struct { byte kind, digits; int value; } number; letter letter; };
struct sheet { int n; union { struct point at[100]; page page; unsigned word; }; };
union grid { unsigned short cells[5][70]; unsigned long long words[80]; struct { byte rows[3][80]; } small; };
union table { void *slots[100]; struct { int *first, *second; } named; int (*ways[70])(int); };
union outer { int number; struct { union bytes inner; int after; } part; };
static union bytes kept;
static struct packet given(struct packet p, unsigned v) { p.u.word = v; p.check = p.u.raw[1]; return p; }
static byte first_of(const byte *bytes) { return bytes[0]; }
static byte sum_of(const byte *bytes, int n) { byte sum = 0; for (int i = 0; i < n; i++) sum ^= bytes[i]; return sum; }
static int next(int x) { return x + 1; }
"""
LENGTHS, ELEMENTS = (64, 65, 128, 1500, 4096), ("unsigned char", "unsigned short", "unsigned", "unsigned long long")
OF_A_LENGTH = (
    "union {{ unsigned long long all; {type} raw[{n}]; }} u = {{0}}; u.all = v; {type} was = u.raw[0]; u.all = v + 1ull; "
    "u.raw[{n} - 1] = v; {type} last = u.raw[{n} - 1]; u.raw[{n} - 1] = v + 2;",
    "was == ({type})v && u.raw[0] == ({type})(v + 1ull) && last == ({type})v && u.raw[{n} - 1] == ({type})(v + 2)",
    "u.raw[0] == was || u.raw[{n} - 1] == last",
)
CASES = {
    **{f"{n} elements of {type}": tuple(part.format(n=n, type=type) for part in OF_A_LENGTH) for n in LENGTHS for type in ELEMENTS},
    "a static union": ("kept.word = v; byte was = kept.raw[1]; kept.word = v + 256;", "was == (byte)(v >> 8)", "kept.raw[1] == was"),
    "a union in a struct": (
        "struct packet p; memset(&p, 0, sizeof p); p.u.word = v; byte was = p.u.raw[0]; p.u.head.kind = v + 1;",
        "was == (byte)v && p.u.raw[0] == (byte)(v + 1) && p.u.raw[1] == (byte)((v + 1) >> 8)", "p.u.raw[0] == was",
    ),
    "a union in an array": (
        "struct packet p[3]; memset(p, 0, sizeof p); p[1].u.word = v; byte was = p[1].u.raw[0]; p[1].u.word = v + 1; p[2].u.word = 7;",
        "was == (byte)v && p[1].u.raw[0] == (byte)(v + 1) && p[0].u.raw[0] == 0 && p[2].u.raw[0] == 7", "p[1].u.raw[0] == was",
    ),
    "a union in a union": (
        "union outer o = {0}; o.part.inner.word = v; byte was = o.part.inner.raw[1]; o.part.inner.word = v + 256;",
        "was == (byte)(v >> 8) && o.part.inner.raw[1] == (byte)((v + 256) >> 8)", "o.part.inner.raw[1] == was",
    ),
    "an unnamed union": (
        "struct sheet s; memset(&s, 0, sizeof s); s.at[0].x = v; byte was = s.page[0]; s.at[0].x = v + 1;",
        "was == (byte)v && s.page[0] == (byte)(v + 1) && s.at[0].x == (unsigned short)(v + 1) && s.page[2] == 0", "s.page[0] == was",
    ),
    "a struct as the element": (
        "struct sheet s; memset(&s, 0, sizeof s); s.word = v; unsigned short was = s.at[0].x; s.word = v + 1; s.at[99].y = v;",
        "was == (unsigned short)v && s.at[0].x == (unsigned short)(v + 1) && s.at[99].y == (unsigned short)v", "s.at[0].x == was",
    ),
    "an array of arrays": (
        "union grid g; memset(&g, 0, sizeof g); g.words[0] = v; unsigned short was = g.cells[0][0]; g.words[0] = v + 1ull; g.cells[4][69] = v; "
        "g.small.rows[2][79] = v;",
        "was == (unsigned short)v && g.cells[0][0] == (unsigned short)(v + 1) && g.cells[4][69] == (unsigned short)v && g.small.rows[2][79] == (byte)v",
        "g.cells[0][0] == was",
    ),
    "a long array in a struct": (
        'union message m = {.text = {1, 2, "ab"}}; char was = m.text.letters[2]; m.number.value = v; char now = m.text.letters[2];',
        "was == 0 && now == (char)v && m.text.kind == 1 && m.text.length == 2", "now == was",
    ),
    "a long array in a struct in a struct": (
        "union message m = {0}; m.letter.text.letters[1] = v; char was = m.letter.text.letters[1]; m.letter.text.letters[1] = v + 1; m.letter.last = v;",
        "was == (char)v && m.letter.text.letters[1] == (char)(v + 1) && m.letter.last == (int)v && m.text.letters[5] == (char)(v + 1)",
        "m.letter.text.letters[1] == was",
    ),
    "a pointer to an element": (
        "struct packet p; memset(&p, 0, sizeof p); byte *raw = p.u.raw, *second = &p.u.raw[1]; p.u.word = v; byte was = *second; p.u.word = v + 256; "
        "raw[2] = 9;",
        "was == (byte)(v >> 8) && raw[1] == (byte)((v + 256) >> 8) && p.u.raw[2] == 9 && raw[3] == (byte)((v + 256) >> 24)", "*second == was",
    ),
    "a pointer that a function takes": (
        "union bytes u = {0}; u.word = v; byte was = first_of(u.raw), sum = sum_of(u.raw, 4); u.word = v ^ 1;",
        "was == (byte)v && first_of(u.raw) == (byte)(v ^ 1) && sum_of(u.raw, 4) == (byte)(sum ^ 1)", "sum_of(u.raw, 4) == sum",
    ),
    "a parameter and a returned union": (
        "struct packet p; memset(&p, 0, sizeof p); struct packet q = given(p, v), r = given(q, v + 256);",
        "q.check == (byte)(v >> 8) && r.u.raw[1] == (byte)((v + 256) >> 8) && p.u.raw[1] == 0", "r.u.raw[1] == q.u.raw[1]",
    ),
    "an assigned union": (
        "union bytes a = {0}, b = {0}; a.word = v; b = a; byte was = b.raw[0]; a.word = v + 1; b = a;",
        "was == (byte)v && b.raw[0] == (byte)(v + 1)", "b.raw[0] == was",
    ),
    "an assigned struct": (
        "struct packet a, b; memset(&a, 0, sizeof a); a.u.word = v; b = a; byte was = b.u.raw[0]; a.u.word = v + 1; b = a;",
        "was == (byte)v && b.u.raw[0] == (byte)(v + 1)", "b.u.raw[0] == was",
    ),
    "a compound literal": (
        "union bytes u = (union bytes){.raw = {1, 2}}; byte was = u.raw[1]; u = (union bytes){.word = v ^ 512};",
        "was == 2 && u.raw[1] == (byte)((v >> 8) ^ 2)", "u.raw[1] == was",
    ),
    "a branch": (
        "union bytes u = {0}; u.word = 5; if (v & 1) u.word = v; byte was = u.raw[0]; if (v & 2) u.head.kind = 9;",
        "was == (v & 1 ? (byte)v : 5) && u.raw[0] == (v & 2 ? 9 : was)", "u.raw[0] == was",
    ),
    "a loop": (
        "union bytes u = {0}; for (long i = 0; i < 4; i++) u.raw[i] = v + i; int same = 1; for (long i = 0; i < 4; i++) same &= u.raw[i] == (byte)(v + i);",
        "same && u.head.kind == ((byte)v | (byte)(v + 1) << 8)", "u.raw[3] == u.raw[2]",
    ),
    "a heap block": (
        "struct packet *p = malloc(sizeof *p); p->u.word = v; byte was = p->u.raw[0]; p->u.word = v + 1; byte now = p->u.raw[0]; free(p);",
        "was == (byte)v && now == (byte)(v + 1)", "now == was",
    ),
    "two unions in a heap block": (
        "union bytes *p = malloc(2 * sizeof *p); p[1].word = v; byte was = p[1].raw[0]; p[1].word = v + 1; byte now = p[1].raw[0]; free(p);",
        "was == (byte)v && now == (byte)(v + 1)", "now == was",
    ),
    "a heap block of an unknown size": (
        "union bytes *p = malloc(sizeof *p + (v & 3)); p->word = v; byte was = p->raw[0]; p->word = v + 1; byte now = p->raw[0]; free(p);",
        "was == (byte)v && now == (byte)(v + 1)", "now == was",
    ),
    "a cast over other memory": (
        "unsigned room[80]; memset(room, 0, sizeof room); union bytes *u = (union bytes *)room; u->word = v; byte was = u->raw[1]; room[0] = v + 256;",
        "was == (byte)(v >> 8) && u->raw[1] == (byte)((v + 256) >> 8)", "u->raw[1] == was",
    ),
    "another type over the union": (
        "union bytes u = {0}; unsigned *words = (unsigned *)&u; words[1] = v; byte was = u.raw[4]; words[1] = v + 1;",
        "was == (byte)v && u.raw[4] == (byte)(v + 1)", "u.raw[4] == was",
    ),
    "memory functions": (
        "union bytes u; memset(&u, 0, sizeof u); memcpy(u.raw + 4, &v, 4); byte was = u.raw[4], out[2]; memcpy(out, u.raw + 4, 2); unsigned w = v + 1; "
        "memcpy(&u.raw[4], &w, 4);",
        "was == (byte)v && out[1] == (byte)(v >> 8) && u.raw[4] == (byte)(v + 1) && memcmp(u.raw + 4, &w, 4) == 0", "memcmp(u.raw + 4, &v, 4) == 0",
    ),
    "text functions": (
        'union message m; memset(&m, 0, sizeof m); strcpy(m.text.letters, "abc"); char was = m.text.letters[2]; m.text.letters[2] = v & 1 ? 0 : 100;',
        'was == 99 && (v & 1 ? strlen(m.text.letters) == 2 : strcmp(m.text.letters, "abd") == 0)', "m.text.letters[2] == was || strlen(m.text.letters) == 3",
    ),
    "pointers": (
        "int a = v, b = 7; union table t; memset(&t, 0, sizeof t); t.slots[0] = &a; int was = *(int *)t.slots[0]; t.slots[0] = &b; t.slots[1] = &a; "
        "*(int *)t.slots[1] = 5; t.ways[3] = next;",
        "was == (int)v && *t.named.first == 7 && a == 5 && t.slots[99] == 0 && t.ways[3](3) == 4", "*(int *)t.slots[0] == 5",
    ),
    "types that typeof names": (
        "struct text text = {0}, *old = &text; union { unsigned word; __typeof__(*old) texts[2]; struct text pair[2]; } u = {0}; union { long word; __typeof__(int (*)(int)) ways[70]; } w = {0}; "
        "u.word = v; char was = u.texts[0].letters[0]; u.word = v ^ 65536; w.word = 1; int none = !w.ways[0]; w.word = 0;",
        "was == (char)(v >> 16) && u.texts[0].letters[0] == (was ^ 1) && u.pair[0].letters[0] == u.texts[0].letters[0] && !none && !w.ways[0]",
        "u.texts[0].letters[0] == was || none == !w.ways[0]",
    ),
    "a vector": (
        "union { unsigned word; block block; byte bytes[128]; } u = {0}; u.word = v; byte was = u.bytes[1]; u.word = v + 256;",
        "was == (byte)(v >> 8) && u.bytes[1] == (byte)((v + 256) >> 8)", "u.bytes[1] == was",
    ),
    "two members in one declaration": (
        "union { unsigned word; byte raw[100], few[2]; } u = {0}; u.word = v; byte was = u.few[1]; u.word = v + 256;",
        "was == (byte)(v >> 8) && u.few[1] == (byte)((v + 256) >> 8) && u.raw[1] == u.few[1]", "u.few[1] == was",
    ),
    "types defined in front of the array": (
        "union { unsigned word; struct { enum { OFF, ON } state; byte raw[80]; } a; struct { struct head { byte n, m; } head; byte raw[80]; } b; } u = {0}; "
        "u.word = v; byte was = u.b.raw[0]; u.b.head.n = 1; u.word = v ^ 65536;",
        "was == (byte)(v >> 16) && u.b.raw[0] == (was ^ 1) && u.b.head.n == (byte)v && u.a.state == (int)(v ^ 65536)", "u.b.raw[0] == was",
    ),
    "arrays that the second view leaves out": (
        "union { unsigned word; struct { byte n; _Alignas(16) byte wide[100]; int end; } a; struct { byte n; byte left[100], right[90]; int end; } b; } u = {0}; "
        "u.word = v; byte was = u.b.left[0]; u.b.end = 7; u.a.wide[3] = v; u.word = v + 256;",
        "was == (byte)(v >> 8) && u.b.left[0] == (byte)((v + 256) >> 8) && u.a.n == u.b.n && u.b.end == 7 && u.b.left[18] == (byte)v", "u.b.left[0] == was",
    ),
    "digraphs, a GNU designator and names that are not ASCII": (
        "union <% unsigned char raw<:100:>; unsigned word; struct { byte ä, 長; byte ö[90]; byte ü; } ß; %> u = <%0%>, w = <%<%5, 6%>%>, d = {raw: {7, 8}}; "
        "u.word = v; byte was = u.raw[1]; u.word = v + 256; u.ß.ü = 9;",
        "was == (byte)(v >> 8) && u.ß.長 == (byte)((v + 256) >> 8) && w.raw[1] == 6 && d.raw[1] == 8 && u.raw[92] == 9", "u.raw[1] == was",
    ),
    "pointers on both sides of a long array": (
        'int a = v, b = 7; union { struct { int *left; char name[80]; int *right; } node; long raw[12]; } c = {.node = {&a, "", &b}}; int was = *c.node.right; '
        "c.raw[1] = v; char first = c.node.name[0]; c.raw[1] = v + 1l; c.node.right = v & 1 ? c.node.left : &b; *c.node.right = 5;",
        "was == 7 && first == (char)v && c.node.name[0] == (char)(v + 1) && *c.node.right == 5 && (v & 1 ? a == 5 && b == 7 : a == (int)v && b == 5)",
        "c.node.name[0] == first",
    ),
    "initialisers": (
        'union bytes a = {{1, 2}}, b = {.raw = {4, 5}}; union first { byte raw[90]; int n; struct text text; } c = {{7, 8}}, d = {0}, '
        'e = {.text = {1, 2, "xy"}}, f = {"\\3\\4"}, list[2] = {{{9}}, {.raw = "z"}}; struct { int n; union first u; } g = {5, {{6}}}; '
        "union { struct point at[70]; long n; } h = {{{1, 2}, {3, 4}}};",
        "a.raw[2] == 2 && b.raw[1] == 5 && b.raw[2] == 0 && c.raw[1] == 8 && c.raw[89] == 0 && d.raw[0] == 0 && e.text.letters[1] == 121 && "
        "e.raw[1] == 2 && f.raw[1] == 4 && f.raw[2] == 0 && list[0].raw[0] == 9 && list[1].raw[0] == 122 && g.n == 5 && g.u.raw[0] == 6 && "
        "h.at[1].x == 3 && h.at[0].y == 2 && h.at[69].y == 0",
        "a.raw[2] == a.raw[0] || c.raw[1] == c.raw[0] || h.at[1].x == h.at[0].x",
    ),
    "initialisers of unnamed members": (
        "union { struct { byte kind, n; char raw[100]; int end; }; unsigned word; struct { struct {}; byte deep[80]; }; } u = {.kind = 1, .n = 2, "
        '.raw = {3, 4}, .end = 5}, t = {{1, 2, "xy", 6}}, w = {.word = 0x0201};',
        "u.kind == 1 && u.n == 2 && u.raw[1] == 4 && u.raw[2] == 0 && u.end == 5 && u.deep[3] == 4 && t.raw[1] == 121 && t.end == 6 && "
        "w.kind == 1 && w.n == 2 && w.raw[0] == 0", "u.raw[1] == u.raw[0] || w.kind == w.n",
    ),
}
RIGHT_TODAY = {f"64 elements of {type}" for type in ELEMENTS} | {
    "a union in a union", "a heap block of an unknown size", "a cast over other memory",
}
FUNCTION = "static int case_{number}(unsigned v, int wrong)\n{{\n    {statements}\n    return wrong ? ({wrong}) : ({right});\n}}\n"
NATIVE = "int printf(const char *, ...); int main(void) { unsigned values[] = {0, 1, 2, 77, 255, 4660, 305419896, 4294967295u}; "
SOLVER = "unsigned nondet_uint(void); int main(void) { unsigned v = nondet_uint();\n"
OPTIONS = ("--unwind", "210", "--unwinding-assertions", "--object-bits", "10")
RESULT_RE = re.compile(r"^\[main\.assertion\.\d+\] line \d+ (?P<claim>right|wrong) (?P<number>\d+): (?P<status>SUCCESS|FAILURE)$", re.M)
STEPS_RE = re.compile(r"^size of program expression: (\d+) steps$", re.M)
NEVER_ASSIGNED_RE = re.compile(r"#0(?:\[\[\w+\]\])*\.\.[^\s()]*\]\]")


def _program(main: str) -> str:
    functions = (FUNCTION.format(number=number, statements=case[0], right=case[1], wrong=case[2]) for number, case in enumerate(CASES.values()))
    return f"{TYPES}{''.join(functions)}{main}"


def _claims() -> str:
    numbered = [(number, claim, wrong) for number in range(len(CASES)) for claim, wrong in (("right", 0), ("wrong", 1))]
    return SOLVER + "".join(f'__CPROVER_assert(case_{number}(v, {wrong}), "{claim} {number}");\n' for number, claim, wrong in numbered) + "return 0; }\n"


def _judged(directory: Path, text: str) -> dict[str, tuple[bool, bool]]:
    (directory / "cases.i").write_text(text, encoding="utf-8")
    done = run_tool([str(find_cbmc()), "cases.i", *OPTIONS], directory)
    held = {(found["claim"], int(found["number"])): found["status"] == "SUCCESS" for found in RESULT_RE.finditer(done.stdout)}
    assert len(held) == 2 * len(CASES), done.stdout[-1500:] + done.stderr[-1500:]
    return {name: (held["right", number], held["wrong", number]) for number, name in enumerate(CASES)}


def _converted(directory: Path, text: str) -> str:
    return whole_program(checked_text(directory, text, ()))


def test_every_claim_is_judged_as_the_compiled_program_does(tmp_path):
    loops = "".join(f"for (int i = 0; i < 8; i++) printf(\"%d %d %d\\n\", {number}, case_{number}(values[i], 0), case_{number}(values[i], 1));\n" for number in range(len(CASES)))
    (tmp_path / "native.c").write_text(_program(f"{NATIVE}{loops}return 0; }}\n"), encoding="utf-8")
    built = run_tool([str(find_clang()), "-w", "-fsanitize=address,undefined", "-fno-sanitize=alignment", "native.c", "-o", "native"], tmp_path)
    assert built.returncode == 0, built.stderr
    told = [tuple(map(int, line.split())) for line in run_tool(["./native"], tmp_path).stdout.splitlines()]
    assert len(told) == 8 * len(CASES) and all(right for _, right, _ in told)
    assert {number for number, _, wrong in told if not wrong} == set(range(len(CASES)))
    as_written = _program(_claims())
    assert {name for name, judged in _judged(tmp_path, as_written).items() if judged == (True, False)} == RIGHT_TODAY
    assert set(_judged(tmp_path, _converted(tmp_path, as_written)).values()) == {(True, False)}


WITH_A_KEPT_POINTER = """char *strcat(char *, const char *); struct person { char name[4], city[4]; }; struct cursor { char *at; };
static struct person person; static struct cursor cursor = {person.name};
unsigned nondet_uint(void); int main(void) { strcat(cursor.at, "ab"); unsigned v = nondet_uint();
"""


@pytest.mark.parametrize("checks", [PointerChecks.NONE, PointerChecks.EVERY_ACCESS, PointerChecks.COPIED_POINTERS])
def test_every_claim_is_judged_so_beside_a_kept_pointer_and_with_pointer_checks(tmp_path, checks):
    read = checked_text(tmp_path, _program(_claims()).replace(SOLVER, WITH_A_KEPT_POINTER), ())
    model = known_object_model(checks, read.tells.literals) if checks.are_made else ""
    assert ARRAY_STORED in read.text
    assert set(_judged(tmp_path, whole_program(read.with_pointer_checks(checks)) + model).values()) == {(True, False)}


def test_no_element_has_a_name_that_nothing_assigns(tmp_path):
    for text, is_found in ((_program(_claims()), True), (_converted(tmp_path, _program(_claims())), False)):
        (tmp_path / "cases.i").write_text(text, encoding="utf-8")
        steps = run_tool([str(find_cbmc()), "cases.i", *OPTIONS, "--program-only"], tmp_path).stdout
        assert "Program constraints:" in steps and bool(NEVER_ASSIGNED_RE.search(steps)) is is_found
        assert bool(unions_with_a_long_array(symbol_table(tmp_path, "cases.i"))) is is_found


LEFT_ALONE = {
    "at most 64 elements": "union u { unsigned word; byte raw[64]; struct { byte rows[64][64]; } grid; } u;",
    "no union": "struct s { unsigned word; byte raw[256]; } s;",
    "a pointer to a long array": "union u { byte (*raw)[256]; struct text *text; void (*call)(byte raw[256]); } u;",
    "a long array of a union in another union": "union u { int n; union { int m; byte raw[64]; } v; } u; byte raw[256];",
    "an array of unions": "union u { int n; byte raw[4]; } u[256];",
    "a vector of at most 64 elements": "typedef byte half __attribute__((vector_size(64))); union u { half half, two[2]; byte raw[64]; } u;",
    "an enumeration without a tag": "union u { enum { A, B } state, more[2]; byte raw[64]; } u;",
}


@pytest.mark.parametrize("name", sorted(LEFT_ALONE))
def test_a_unit_without_a_long_array_in_a_union_keeps_its_text(tmp_path, name):
    text = f'# 1 "src/impl.c"\ntypedef unsigned char byte; struct text {{ byte n; char letters[100]; }};\n{LEFT_ALONE[name]}\n'
    assert checked_text(tmp_path, text, ()).text == text


RECORDS = """# 1 "src/impl.c"
typedef unsigned char byte;
typedef struct { byte n; int rows[70][2]; } rows;
struct __attribute__((packed)) tight { byte n; unsigned words[70]; };
struct flags { unsigned kind : 5, length : 11; byte raw[70]; };
union wide { int n; unsigned long words[70]; const char *names[65], first[3], *last; };
union mixed { rows rows; struct tight tight; struct flags flags; struct { short a; struct tight b[2]; }; union wide wide; };
struct sealed { byte raw[100]; int sum; };
struct spread { byte n; int sum; byte raw[100]; };
union envelope { struct sealed one, two; int n; };
struct __attribute__((packed)) frame { byte n; union { unsigned words[70]; struct { byte kind; byte raw[279]; } part; } u; byte end; };
#pragma pack(push, 2)
struct pair { short n; union { unsigned words[70]; long all[35]; byte raw[66]; struct spread spread; }; int end; };
#pragma pack(pop)
void *malloc(unsigned long); unsigned long nondet_ulong(void);
int main(void)
{
    union envelope envelope = {.n = 1}; union mixed *mixed = malloc(nondet_ulong() * sizeof *mixed); struct frame *frame = malloc(sizeof *frame); struct pair pairs[2];
    return mixed->flags.kind + frame->end + pairs[1].end + envelope.one.sum;
}
"""


def test_the_added_records_change_no_size_and_no_place(tmp_path):
    with_records_added = checked_text(tmp_path, RECORDS, ()).text
    assert with_records_added.count(f"char {ADDED_MEMBER}") == 17, with_records_added
    (tmp_path / "before.i").write_text(RECORDS)
    (tmp_path / "after.i").write_text(with_records_added)
    tables = [symbol_table(tmp_path, f"{name}.i") for name in ("before", "after")]
    before, after = (cbmc_records(table, str(tmp_path)) for table in tables)
    assert object_sizes(tables[:1]) == object_sizes(tables[1:]) and unions_with_a_long_array(tables[1]) == []
    assert len(after.records) == len(before.records) == 14 and compare_layouts(after, before, lambda record: True) == []


HOLDING_TEXT = "union box { unsigned kind; struct text body; }"
NOT_SET_APART = {
    "in sizeof": f"union box *m = malloc(sizeof({HOLDING_TEXT})); m->kind = 1;",
    "beside a pointer": "union box *m = malloc(sizeof(union box { unsigned kind; struct text *next, body; })); m->kind = 1;",
    "with a type that typeof names": "struct text t; union box *m = malloc(sizeof(union box { unsigned kind; __typeof__(t) body; })); m->kind = 1;",
    "in typeof": f"__typeof__({HOLDING_TEXT}) m; m.kind = 1;",
    "of two texts": "union box *m = malloc(sizeof(union box { unsigned kind; struct text body[2]; })); m->kind = 1;",
    "with an object behind it": f"unsigned long size = sizeof({HOLDING_TEXT}); union box m; m.kind = size;",
    "of a hidden struct": (
        "unsigned long size = sizeof(struct __attribute__((packed)) page { unsigned char bytes[90]; }); "
        "union box *m = malloc(sizeof(union box { unsigned kind; struct page body; })); m->kind = size;"
    ),
    "of a struct that hides another one": (
        "struct part { unsigned kind, more; }; { unsigned long size = sizeof(struct part { char bytes[90]; }); "
        "union box { unsigned kind; struct part body; } m; m.kind = size; }"
    ),
    "of a constant that hides another one": (
        "enum { ROOM = 3 }; struct part { char name[ROOM]; char text[90]; int end; }; { enum { ROOM = 5 }; union box { unsigned kind; struct part body; } m; m.kind = 1; }"
    ),
}


@pytest.mark.parametrize("name", sorted(NOT_SET_APART))
def test_the_symbol_table_shows_a_union_that_is_not_set_apart(tmp_path, name):
    start = '# 1 "src/impl.c"\nvoid *malloc(unsigned long); struct text { char letters[LETTERS]; };\n'
    text = f"{start}int main(void) {{ {NOT_SET_APART[name]} return 0; }}\n".replace("LETTERS", "100")
    for number, (read, is_open) in enumerate(((text, True), (text.replace("[100]", "[10]").replace("[90]", "[9]"), False))):
        (tmp_path / f"{number}.i").write_text(_converted(tmp_path, read))
        assert unions_with_a_long_array(symbol_table(tmp_path, f"{number}.i")) == ["src/impl.c:2: union box"] * is_open


HIDDEN_IN_THE_HARNESS = """#include <assert.h>
#include <stdlib.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    unsigned char table[1] = {0};
    union box *box = malloc(sizeof(union box { unsigned kind; struct text *next, body; }));
    box->kind = w_tally(table, 1);
    char first = box->body.letters[0];
    box->kind = nondet_uint();
    LEANC_REACH("called");
    assert(box->body.letters[0] == first);
    return 0;
}
"""


@pytest.mark.usefixtures("needs_toolchain")
@pytest.mark.parametrize("letters, outcome", [(198, Outcome.ERROR), (62, Outcome.FAIL)])
def test_the_gate_refuses_a_union_that_is_not_set_apart(tmp_path, letters, outcome):
    header = HEADER.replace("LETTERS + 2", str(letters + 2)).replace("LETTERS", str(letters))
    source = SOURCE.replace("CLAIM", "1")
    ctx = layout_project(tmp_path, source=source, header=header, harness=HIDDEN_IN_THE_HARNESS, more_sources=(("src/clear.c", CLEAR),))
    result = run_cbmc(ctx)
    assert result.outcome is outcome and (f"{LONG_ARRAY_IN_A_UNION}: " in result.summary) is (outcome is Outcome.ERROR), result.summary


def test_a_struct_that_the_syntax_tree_hides_may_hold_a_long_array(tmp_path):
    hidden = "int n = sizeof(struct text { byte n; char letters[100]; }); union { struct text text; byte raw[8]; } u = {0};"
    text = checked_text(tmp_path, f'# 1 "src/impl.c"\ntypedef unsigned char byte; int f(void) {{ {hidden} return u.raw[0] + n; }}\n', ()).text
    assert "union { union { struct text text; char lean_c_union_mark_text : 1; }; byte raw[8]; } u = {{{0}}};" in text


@pytest.mark.parametrize("last, refused", [("", []), ("int sum;", ["memcmp"])])
def test_the_padding_of_an_added_struct_is_none_of_the_program(tmp_path, last, refused):
    union = f"union message {{ struct {{ byte kind; byte raw[100]; {last} }} text; }} a, b;"
    text = f'# 1 "src/impl.c"\ntypedef unsigned char byte; int memcmp(const void *, const void *, unsigned long); {union} int main(void) {{ return memcmp(&a, &b, sizeof a); }}\n'
    (tmp_path / "unit.i").write_text(_converted(tmp_path, text))
    table = symbol_table(tmp_path, "unit.i")
    assert [call.function for call in refused_calls(table, called_library_functions((table,))[0])] == refused


@pytest.mark.parametrize("letters, found", [(100, ["src/impl.c:1: unnamed union"]), (112, [])])
def test_an_added_union_with_padding_is_refused(tmp_path, letters, found):
    text = f'# 1 "src/impl.c"\nunion box {{ int n; _Alignas(16) char letters[{letters}]; short many[130]; }}; int main(void) {{ return sizeof(union box); }}\n'
    (tmp_path / "unit.i").write_text(_converted(tmp_path, text))
    assert unions_with_a_long_array(symbol_table(tmp_path, "unit.i")) == found


SHORT, LONG = "struct text { byte letters[4]; };", "struct text { byte letters[100]; };"
OF_THE_FILE, OF_THE_BLOCK = "union message { unsigned kind; struct text text; };", "union note { unsigned kind; texts text; struct text one; };"


@pytest.mark.parametrize("of_the_file, of_the_block, apart", [(SHORT, LONG, ("struct text one",)), (LONG, SHORT, ("struct text text", "texts text"))])
def test_a_type_name_means_what_its_scope_declares(tmp_path, of_the_file, of_the_block, apart):
    text = (
        f'# 1 "src/impl.c"\ntypedef unsigned char byte; {of_the_file} typedef struct text texts[2]; {OF_THE_FILE}\n'
        f"unsigned f(union message m) {{ {of_the_block} {OF_THE_BLOCK} union note n = {{m.kind}}; return n.kind; }}\n"
        "union reply { struct text text; unsigned kind; };\n"
    )
    read = checked_text(tmp_path, text, ()).text
    members = ("struct text text", "texts text", "struct text one", "struct text text")
    assert [f"union {{ {member}; char {ADDED_MEMBER}" in line for member, line in zip(members, (*read.splitlines()[1:3], read.splitlines()[2], read.splitlines()[3]))] == [
        member in apart for member in members
    ], read


def test_a_cast_to_a_union_names_the_member(tmp_path):
    text = '# 1 "src/impl.c"\nstruct text { char letters[100]; }; union message { unsigned kind; struct text text; };\n'
    text += "union message f(struct text t) { return CAST; }\n"
    problem = checked_text(tmp_path, text.replace("CAST", "(union message)t"), ()).text
    assert is_refused_at(problem, 2, CAST.format(code="(union message)t", member="text", union="union message")), problem
    for accepted in ("(union message)5u", "(union message){.text = t}"):
        _converted(tmp_path, text.replace("CAST", accepted))


SIDES = {
    "int length; byte letters[200];": 1,
    "byte letters[200]; int length;": 2,
    "byte letters[200]; struct { int length; }; byte more[90];": 2,
}


@pytest.mark.parametrize("members", sorted(SIDES))
def test_a_loop_still_ends_at_a_length_beside_the_long_array(tmp_path, members):
    union = f"union {{ unsigned kind; struct {{ {members} }} text; }} m;"
    body = f"{union} m.text.length = 5; byte sum = 0; for (byte i = 0; i < m.text.length; i++) {{ m.text.letters[i] = v; sum += m.text.letters[i] ? 1 : 2; }}"
    text = _converted(tmp_path, f"{TYPES}{SOLVER}{body} __CPROVER_assert(sum == (v % 256 ? 5 : 10), \"sum\"); return sum; }}\n")
    (tmp_path / "loop.i").write_text(text)
    assert text.count("byte letters[200];") == SIDES[members] and text.count("byte more[90];") <= 1
    runs = [run_tool([str(find_cbmc()), "loop.i", "--unwind", unwind, "--unwinding-assertions"], tmp_path).stdout for unwind in ("6", "200")]
    assert len({STEPS_RE.search(run)[1] for run in runs}) == 1 and all("VERIFICATION SUCCESSFUL" in run for run in runs)


HEADER = """#ifndef W_H
#define W_H
#include <stddef.h>
struct text { unsigned char kind, length; char letters[LETTERS]; };
union message { struct text text; struct { unsigned char kind, digits; int value; } number; unsigned char raw[LETTERS + 2]; };
unsigned w_tally(const unsigned char *table, size_t count);
void w_clear(union message *message);
#endif
"""
CLEAR = '#include "w.h"\nvoid w_clear(union message *message) { message->number.value = 0; }\n'
SOURCE = """#include "w.h"
#include <string.h>
static unsigned char sum_of(const unsigned char *bytes, size_t length)
{
    unsigned char sum = 0;
    for (size_t i = 0; i < length; i++)
        sum ^= bytes[i];
    return sum;
}
unsigned w_tally(const unsigned char *table, size_t count)
{
    static union message message;
    if (count != 4)
        return 0;
    memcpy(message.text.letters, table, 4);
    char last = message.text.letters[3];
    unsigned char sum = sum_of(message.raw + 2, 4);
    w_clear(&message);
    return CLAIM ? 1 : 9999;
}
"""
CHANGED = "last == (char)table[3] && message.text.letters[3] == 0 && sum_of(message.raw + 2, 4) == (table[0] ^ table[1])"
KEPT = "message.text.letters[3] == last && sum_of(message.raw + 2, 4) == sum"


@pytest.mark.usefixtures("needs_toolchain")
@pytest.mark.parametrize("letters, claim, outcome", [(198, CHANGED, Outcome.PASS), (198, KEPT, Outcome.FAIL), (62, CHANGED, Outcome.PASS)])
def test_the_gate_checks_the_bytes_of_a_message(tmp_path, letters, claim, outcome):
    header = HEADER.replace("LETTERS + 2", str(letters + 2)).replace("LETTERS", str(letters))
    ctx = layout_project(tmp_path, source=SOURCE.replace("CLAIM", claim), header=header, more_sources=(("src/clear.c", CLEAR),))
    result = run_cbmc(ctx)
    assert result.outcome is outcome, result.summary
    assert "$anon" not in str(result.failures) and ADDED_MEMBER not in str(result.failures)
    assert all("\n " not in (ctx.run_dir / raw).read_text() for raw in result.details["raw"].values())
    checked = [Path(unit).read_text() for argv in result.details["argv"].values() for unit in argv if unit.endswith("src/w.i")]
    assert {ADDED_MEMBER in text for text in checked} == {letters > 64}
    for mode, argv in result.details["argv"].items():
        without_selection = " ".join(argv).partition(f" {PROPERTY_FLAG} ")[0]
        assert " ".join(build_cbmc_argv(ctx, mode=mode, inputs=[part for part in argv if part.endswith(".i")])).startswith(without_selection)


COUNTED = """#include "tally.h"
union message { unsigned number; unsigned char raw[200]; };
int tally_below(const int *a, int n, int x)
{
    union message message = {0};
    int left = n;
    message.number = (unsigned)x;
    unsigned char was = message.raw[0];
    while (left > 0) { left--; }
    message.number = (unsigned)x + (a && x == 7);
    return CLAIM ? 0 : -1;
}
"""
COUNTDOWN = {"file": "src/tally.c", "line": 9, "invariant": ["left <= n", "0 <= left || left == n"], "assigns": ["left"], "decreases": "left"}


@pytest.mark.usefixtures("needs_toolchain")
@pytest.mark.parametrize("claim, outcome", [("message.raw[0] == was + (a && x == 7)", Outcome.PASS), ("message.raw[0] == was", Outcome.INCONCLUSIVE)])
def test_the_inductive_gate_reads_the_new_bytes(tmp_path, claim, outcome):
    result = inductive_outcome(tmp_path, COUNTED.replace("CLAIM", claim), COUNTDOWN)
    assert result.outcome is outcome and (outcome is Outcome.PASS or "property_unproved" in result.summary), result.summary


@pytest.mark.usefixtures("needs_toolchain")
@pytest.mark.parametrize("letters, outcome", [(100, Outcome.ERROR), (10, Outcome.PASS)])
def test_the_inductive_gate_refuses_a_union_that_is_not_set_apart(tmp_path, letters, outcome):
    hidden = f"unsigned long size = sizeof(union box {{ unsigned kind; struct {{ char letters[{letters}]; }} body; }}); union box *box = 0; (void)box; (void)size;\n"
    result = inductive_outcome(tmp_path, COUNTED.replace("CLAIM", "1"), COUNTDOWN, in_the_harness=hidden)
    assert result.outcome is outcome and (LONG_ARRAY_IN_A_UNION in result.summary) is (outcome is Outcome.ERROR), result.summary
