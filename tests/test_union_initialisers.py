from __future__ import annotations

import pytest
from check_agreement_support import checked_text
from union_support import check_the_claims_natively, claims, converted, judged, program

from leanc.backends.cbmc.operand_conversions import WholeProgram

TYPES = """# 1 "src/impl.c"
void *malloc(unsigned long); void free(void *);
union word { unsigned whole; unsigned char bytes[4]; };
union cell { int *cell; const char *text; };
union value { int number; const char *text; };
union real { double real; struct { int *first; const char *second; } two; };
union deep { union word word; struct { int *first; const char *second; } two; };
union full { int number; struct { int *first; const char *second; } two; char raw[16]; };
union unnamed { struct { int low, high; }; struct { int *first; const char *second; } two; };
struct key { int size; union word words[2]; union word check; };
struct cells { int n; union cell list[2]; union cell last; };
struct typed { union value as; int kind; };
struct lead { union real u; int after; };
struct around { struct { union value w; int n; } in; int k; };
static int cells[3] = {5, 6, 7};
static struct typed cleared[4] = {0}; static union deep deep[2] = {0}; static struct lead lead = {1.5, 2}, named = {.u = 2.5, .after = 3};
"""
CASES = {
    "an array of unions": ("struct key k = {8, v, 0x55667788};", "k.words[0].whole == v && k.words[1].whole == 0x55667788 && k.check.whole == 0", "k.check.whole == 0x55667788"),
    "an array of structs": (
        "struct key k[2] = {{1, 2, 3, 4}, 5, v, 7, 8};", "k[0].check.whole == 4 && k[1].size == 5 && k[1].words[0].whole == v && k[1].words[1].whole == 7 && k[1].check.whole == 8",
        "k[1].words[0].whole == 7",
    ),
    "braces of the array": (
        "struct key k = {8, {1, v}, 3}, l = {.words = {v, 2}, 7};",
        "k.words[1].whole == v && k.check.whole == 3 && l.words[0].whole == v && l.words[1].whole == 2 && l.check.whole == 7", "l.words[0].whole == 7",
    ),
    "a named element": ("struct key k = {.words[1] = v, .check = 9};", "k.words[0].whole == 0 && k.words[1].whole == v && k.check.whole == 9", "k.words[0].whole == v"),
    "pointers": (
        "struct cells p = {5, &cells[1], &cells[2]}, q = {5, {&cells[1]}, {&cells[2]}};",
        "p.list[1].cell == &cells[2] && p.last.cell == 0 && q.list[1].cell == 0 && q.last.cell == &cells[2]", "p.last.cell == &cells[2]",
    ),
    "a named pointer": ('struct cells p = {5, .list[1] = {&cells[1]}, .last.text = "ab"};', "p.list[0].cell == 0 && *p.list[1].cell == 6 && p.last.text[1] == 98", "p.list[1].cell == 0"),
    "structs that start with a union": (
        "struct typed s[2] = {{1, 2}, 3, 4}, t[4] = {0}, u[2] = {(int)v, 2, 3};",
        "s[0].kind == 2 && s[1].as.number == 3 && s[1].kind == 4 && t[3].kind == 0 && t[0].as.number == 0 && u[0].as.number == (int)v && u[1].as.number == 3", "s[1].as.number == 0",
    ),
    "static objects": (
        "", "cleared[2].kind == 0 && deep[0].word.whole == 0 && lead.u.real == 1.5 && lead.after == 2 && named.u.real == 2.5 && named.after == 3", "lead.after == 0",
    ),
    "a union that starts with a union": ('union deep d = {{v}}, e = {.two = {cells, "x"}};', "d.word.bytes[0] == (unsigned char)v && *e.two.first == 5 && e.two.second[0] == 120", "d.word.whole == 5"),
    "a struct in a struct": ("struct around s = {(int)v, 5}, t = {.in = 6, .k = 7};", "s.in.w.number == (int)v && s.in.n == 5 && s.k == 0 && t.in.w.number == 6 && t.k == 7", "s.k == 5"),
    "a number of another size": (
        "struct lead a = {1.25, 7}, b = {.u.real = 1.75, .after = 2}, c = {.u = {2.25}};", "a.u.real == 1.25 && a.after == 7 && b.u.real == 1.75 && b.after == 2 && c.u.real == 2.25", "a.u.real == 0",
    ),
    "a structure in a call": ("union word w = {v}; struct key k = {8, w, w, 5};", "k.words[1].whole == v && k.check.whole == 5", "k.check.whole == v"),
    "a first member without a name": ('union unnamed u = {{(int)v, 7}}, w = {.two = {cells, "x"}};', "u.low == (int)v && u.high == 7 && w.two.first[1] == 6", "u.high == 0"),
    "a designator through an unnamed struct": (
        "union { struct { int *none; struct { int n; int *cell; } in; }; const char *text; } u = {.in.cell = &cells[1]};", "*u.in.cell == 6 && u.in.n == 0", "u.in.cell == 0",
    ),
}


def test_every_value_reaches_the_member_that_clang_sets(tmp_path):
    check_the_claims_natively(tmp_path, TYPES, CASES)
    as_written = program(TYPES, CASES, claims(CASES))
    for text in (as_written, converted(tmp_path, as_written), converted(tmp_path, as_written, WholeProgram())):
        assert set(judged(tmp_path, CASES, text, "--pointer-check", "--bounds-check").values()) == {(True, False)}


WRITTEN = {
    "union word w = {5};": "union word w = {{5}};",
    "struct key k = {8, 5, 6};": "struct key k = {8, {{{5}}, {{6}}}};",
    "struct key k = {8, {5}, 6};": "struct key k = {8, {{{5}}}, {{6}}};",
    "struct key k = {.words[1] = 5};": "struct key k = {.words[1] = {{5}}};",
    "struct key k = {.check.whole = 5};": "struct key k = {.check.whole = 5};",
    "union word w = {.whole = 5};": "union word w = {.whole = 5};",
    "union cell c = {cells};": "union cell c = {{cells}};",
    "union full f = {5};": "union full f = {{5}};",
    "union unnamed u = {{5}};": "union unnamed u = {{{5}}};",
    "struct typed t[4] = {0};": "struct typed t[4] = {{{{.number = 0}}}};",
    "struct typed t = {.as = 5};": "struct typed t = {.as = {{.number = 5}}};",
    "struct lead l = {.u = {1.5}, 2};": "struct lead l = {.u = {{.real = 1.5}}, 2};",
    "struct lead l = {{.two = {cells}}, 2};": "struct lead l = {{.two = {cells}}, 2};",
}


@pytest.mark.parametrize("written", sorted(WRITTEN))
def test_braces_are_added_for_every_level_that_leaves_them_out(tmp_path, written):
    declared = f"{TYPES}int main(void) {{ {written} return 0; }}\n"
    assert f"int main(void) {{ {WRITTEN[written]} return 0; }}" in converted(tmp_path, declared, WholeProgram())


def test_a_value_that_gets_a_check_stands_inside_its_braces(tmp_path):
    values = "struct { unsigned bits : 5; } s = {3}; enum state { OFF, ON } state = ON; float real = 2.5f;"
    text = f"{TYPES}int main(void) {{ {values} union value a = {{(int)real}}, b = {{s.bits = 4}}; union word w[2] = {{state, state - 1}}; return a.number + b.number + w[0].whole; }}\n"
    apart = checked_text(tmp_path, text, ()).text_beside(WholeProgram())
    assert "a = {{.number = (int)({" in apart and "b = {{.number = ((int)(s.bits = 4))}}" in apart and "w[2] = {{{((unsigned int)(state))}}, {{((" in apart, apart
