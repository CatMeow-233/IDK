from __future__ import annotations

import pytest
from call_shapes_support import HEAD, compared_for_any_argument, converted, failed_checks, named, one_of, results_of_the_build
from check_agreement_support import checked_text

from leanc.backends.cbmc.insertions import PointerChecks
from leanc.rules.skipped_variables import CANNOT_BE_MOVED

TYPES = (
    "struct pair { int a, b; int t[3]; };\ntypedef struct { int v; } box; typedef const int whole; typedef int row[2]; typedef int four __attribute__((vector_size(16))); struct marked { const int a; int b; }; enum kind { LOW, HIGH = 9 };\n"
    "static int one(int x) { return x + 1; } static int two(int x) { return x + 2; } static int low = 1, high = 9;\n"
)
ARGUMENTS, CHANGED = range(8), 3


def _skipped(declared: str, changed: str, used: str, start: str = "", end: str = "return r;") -> str:
    return f"static int F(int n) {{ int r = 0; {start} if (n < 1) goto out; {declared} if (n & 1) {{ {changed} F(0); }} r += {used}; out: {end} }}"


PASSED = {
    "value": _skipped("int s = 1;", "s = 9;", "s"),
    "value_set_later": _skipped("int s; s = 1;", "s = 9;", "s"),
    "goto_back": "static int F(int n) { int r = 0, left = 2; again: if (n < 1) goto out; int s = 1; if (n & 1) { s = 9; F(0); } r += s; "
    "if (--left) goto again; out: return r; }",
    "goto_back_and_an_attribute": "static int F(int n) { int r = 0, left = 2; again: if (n < 1) goto out; int s __attribute__((unused)); s = left; "
    "if (n & 1) { s = 9; F(0); } r += s; if (--left) goto again; out: return r; }",
    "kept_address": f"static const int *F_kept; {_skipped('int s = 1; F_kept = &s; if (*F_kept > 1) goto out;', 's = 9;', 's', end='F_kept = 0; return r;')}",
    "beside_a_static": _skipped("static int calls; int s = 1; calls = 1;", "s = 9;", "s", end="return calls > 1 ? 0 : r;"),
    "beside_a_type": _skipped("typedef int count; count s = 1; const count *p = &s, t = 2;", "s = 9;", "*p + t", end="return (count)r;"),
    "beside_another_type": _skipped("struct own { int z; } o = {2}; int s = 1;", "s = 9;", "s + o.z"),
    "beside_a_literal": _skipped("int s = 1; struct pair p = (struct pair){0, 9};", "s = 9;", "s + p.a + p.b"),
    "two_labels": "static int F(int n) { int r = 0; if (n < 1) goto less; int s = 1; if (n > 5) goto out; int e = n - 1; if (n & 1) { s = 9; F(0); } "
    "r += s + e; less: if (r > 100) r = 100; out: return r; }",
    "one_after_the_other": "static int F(int n) { int r = 0; if (n < 1) goto out; int a = 1; if (n < 3) goto out; int b = 2; "
    "if (n & 1) { a = 5; b = 9; F(2); } r = a + b; out: return r; }",
    "later_case": "static int F(int n) { int r = 0; switch (n) { default: ; int s = 1; if (n & 1) { s = 9; F(0); } r += s; break; case 0: r = 3; } return r; }",
    "later_cases": "static int F(int n) { int r = 0; switch (n) { case 3: r = 1; int a = 4; if (n & 1) { a = 5; F(0); } r += a; break; "
    "case 5: r = 2; int b = 6; if (n) { b = 7; F(3); } r += b; break; default: ; int s = 1; if (n & 1) { s = 9; F(0); } r += s; case 0: r += 3; } return r; }",
    "goto_in_a_case": "static int F(int n) { int r = 0; switch (n) { default: if (n > 5) goto end; int s = 1; if (n & 1) { s = 9; F(0); } r += s; end: r++; "
    "break; case 0: r = 3; } return r; }",
    "in_a_loop": "static int F(int n) { int r = 0; for (int i = 0; i < 3; i++) { if (i >= n) goto next; int s = i; if (n & 1) { s = 9; F(0); } r += s; next: ; } return r; }",
    "array": _skipped("int t[3] = {1, 2, 3};", "t[1] = 9; t[2] = n;", "t[0] + t[1] + t[2]"),
    "array_reached_again": "static int F(int n) { int r = 0, left = 2; again: if (n < 1) goto out; int t[2], u[2] = {left}; t[0] = left; if (n & 1) { t[0] = 9; u[1] = 7; F(0); } "
    "r += t[0] + u[0] * u[1]; if (--left) goto again; out: return r; }",
    "array_set_later": _skipped("int t[3]; t[0] = 1; t[1] = 2;", "t[1] = 9;", "t[0] + t[1]"),
    "text": _skipped('char t[] = "ab";', "t[1] = 'z';", "t[0] + t[1] + t[2] + (int)sizeof(t)"),
    "rows": _skipped("int t[2][2] = {{1, 2}, {3}};", "t[1][0] = 9;", "t[0][1] + t[1][0]"),
    "struct": _skipped("struct pair p = {1, 2, {3}};", "p.b = 9; p.t[1] = 5;", "p.a + p.b + p.t[0] + p.t[1]"),
    "struct_without_a_tag": _skipped("box p = {1};", "p.v = 9;", "p.v"),
    "constants": _skipped("const int c = n + 1; whole d = 2; const int e[2] = {1, 2}; int s = c;", "s = 9;", "s + c + d + e[n & 1]"),
    "constant_struct": _skipped("struct marked s = {1, 2};", "s.b = 9;", "s.a + s.b"),
    "vector": _skipped("four s = {1, 2};", "s[1] = 9;", "s[0] + s[1]"),
    "enumerator": _skipped("enum kind s = LOW;", "s = HIGH;", "s"),
    "fraction": _skipped("double s = 1.5;", "s = 9;", "(int)(s * 2)"),
    "pointer": _skipped("int *s = &low;", "s = &high;", "*s"),
    "constant_pointer": _skipped("int t[2] = {1, 2}; int *const s = &t[1];", "*s = 9;", "*s + t[1]"),
    "function": _skipped("int (*s)(int) = one; int (*const c)(int) = two;", "s = two;", "s(3) + c(4)"),
    "table_of_functions": _skipped("int (*const s[2])(int) = {one, two}; int i = 0;", "i = 1;", "s[i](3)"),
    "several": _skipped("int s = 1, u = s + 1, *p = &u, t[2] = {s, u}, v = t[1];", "s = 9; *p = 4; t[0] = v;", "s + u + *p + t[0] + t[1] + v"),
    "other_storage": _skipped("volatile int s = 1; register int u = 2; __auto_type l = 3L;", "s = 9; u = 3; l = 5;", "s + u + (int)l"),
    "name_of_other_things": _skipped(
        "int s = 1;", "s = 9;", "s + q.s + g[n & 1]", start='struct s { int s; } q = {.s = 2}, *p = &q; const char *g = "s s"; p->s++; if (n > 90) { int s = n; goto s; s: r += s; }'
    ),
    "name_of_an_inner_block": "static int F(int n) { int r = 0; { if (n > 1) { int s = n; r += s; } if (n < 1) goto out; int s = 1; "
    "if (n & 1) { s = 9; F(0); } r += s; out: ; } return r; }",
}
RIGHT_AS_WRITTEN = {
    "value_of_a_static": "static int F(int n) { int r = 0; if (n < 1) goto out; static int calls; int s = 1; calls += s; if (n & 1) { s = 9; F(n - 1); } r += s; "
    "out: return r * 10 + calls; }",
    "left_by_continue": "static int F(int n) { int r = 0; for (int i = 0; i < 3; i++) { if (i >= n) continue; int s = i; if (n & 1) { s = 9; F(0); } r += s; } return r; }",
    "left_by_break": "static int F(int n) { int r = 0; do { if (n < 1) break; int s = 1; if (n & 1) { s = 9; F(0); } r += s; } while (0); "
    "switch (n) { default: if (n > 5) break; { int s = 2; if (n & 1) { s = 7; F(0); } r += s; } } return r; }",
    "left_by_return": "static int F(int n) { int r = 0; if (n < 1) return r; int s = 1; if (n & 1) { s = 9; F(0); } if (n > 5) return s; r += s; return r; }",
    "address_of_a_literal": "static int F(int n) { int r = 0; if (n < 1) goto out; const int *p = (int[]){n, 3}; if (n > 90) r = F(0); r += p[1]; out: return r; }",
    "address_in_a_list": "static struct F_note { int value; struct F_note *next; } *F_notes; "
    "static void F_push(struct F_note *note, int value) { note->value = value; note->next = F_notes; F_notes = note; } "
    + _skipped("struct F_note own; F_push(&own, 1);", "own.value = 9;", "0", end="for (; F_notes; F_notes = F_notes->next) r += F_notes->value; return r;"),
}
REFUSED = {
    "a_case_in_a_block": "static int F(int n) { int r = 0; switch (n) { default: { int s = 1; if (n & 1) { s = 9; F(0); } r += s; break; case 0: r = 0; } } return r; }",
    "a_goto_into_a_block": "static int F(int n) { int r = 0; if (n < 1) goto out; { int s = 1; if (n & 1) { s = 9; F(0); } r += s; out: ; } return r; }",
    "a_goto_into_a_switch": "static int F(int n) { int r = 0; if (n == 4) goto in; switch (n) { default: ; int s = 1; if (n & 1) { s = 9; F(0); } r += s; break; "
    "case 0: in: r = 3; } return r; }",
    "a_type_behind_the_jump": _skipped("struct own { int z; } s = {1};", "s.z = 9;", "s.z"),
    "a_pointer_to_such_a_type": _skipped("typedef box own; own *s = 0;", "s = &(own){9};", "(s ? s->v : 1)"),
    "a_long_array": _skipped('char s[65] = "a";', "s[1] = 9;", "s[0] + s[1]"),
    "an_array_of_a_type_of_an_array": _skipped("row s[2] = {{1}};", "s[1][0] = 9;", "s[1][0]"),
    "an_array_of_a_constant_type": _skipped("whole s[2] = {1}; const int *p = s;", "p = &low;", "*p"),
    "a_type_without_a_name": _skipped("struct { int z; } s = {1};", "s.z = 9;", "s.z"),
    "a_name_in_use": "static int F(int n) { int r = 0, s = n; { if (s < 1) goto out; int s = 1; if (n & 1) { s = 9; F(0); } r += s; out: ; } return r; }",
    "a_name_in_a_typeof": "static long s = 1; " + _skipped("short s = 1;", "s = 9;", "s", start="__typeof__(s) sum = n; r = sum > 9;"),
    "a_name_in_the_typeof_of_its_block": "static long s = 1; " + _skipped("__typeof__(s) u = n; short s = 1;", "s = 9;", "s + u"),
    "a_name_in_the_length_of_an_array": "static long s = 1; " + _skipped("short s = 1;", "s = 9;", "s", start="char t[sizeof(s)]; r = sizeof(t);"),
    "a_name_in_a_designator": "enum { NONE, s }; " + _skipped("short s = 1;", "s = 9;", "s", start="const int t[3] = {[s] = 4}; r = t[1];"),
    "an_accented_name": "static long é = 1; " + _skipped("short é = 1;", "é = 9;", "é", start="__typeof__(é) sum = n; r = sum > 9;"),
    "a_name_of_a_type": "typedef struct { int z; } s; " + _skipped("s s = {1};", "s.z = 9;", "s.z"),
}
LEFT_ALONE = {
    "a_case_of_an_inner_switch": "static int F(int n) { int r = 0; switch (n) { default: { int s = 1; switch (n & 1) { case 1: s = 9; F(0); default: ; } r += s; break; } case 0: r = 3; } return r; }",
    "a_value_that_never_changes": "static int F(int n) { int r = 0; switch (n) { default: { int s = n * 3, t[2] = {s, 1}; r = n > 90 ? F(0) : s + t[n & 1]; break; case 0: r = 0; } } return r; }",
    "no_jump": "static int F(int n) { int r = n; if (n < 1) return 0; int s = 1; if (n & 1) { s = 9; r = F(0); } return r + s; }",
    "a_jump_that_leaves_the_block": "static int F(int n) { int r = 0; { int s = n; if (s < 1) goto out; s++; r = F(0) + s; } out: return r; }",
}
KEPT_LITERAL = _skipped("struct pair *p = &(struct pair){1, 9};", "p->a = 9;", "p->a")


@pytest.mark.usefixtures("needs_cbmc", "needs_clang")
@pytest.mark.parametrize("pointers", [PointerChecks.NONE, PointerChecks.COPIED_POINTERS])
def test_a_variable_that_a_jump_passes_has_the_value_of_the_build(tmp_path, pointers):
    shapes = PASSED | RIGHT_AS_WRITTEN
    text = TYPES + named(shapes) + compared_for_any_argument(results_of_the_build(tmp_path, TYPES, shapes, ARGUMENTS), CHANGED)
    if not pointers.are_made:
        assert {failure for _, failure in failed_checks(tmp_path, HEAD + text, "--unwind", "9")} & set(shapes) == set(PASSED)
    assert failed_checks(tmp_path, converted(tmp_path, text, pointers)) == {("main", f"{name} is reached") for name in shapes}


@pytest.mark.usefixtures("needs_cbmc", "needs_clang")
@pytest.mark.parametrize("declared, used", [("int s;", "s"), ("int s[2];", "s[1]"), ("int s[500];", "s[499]")])
def test_a_declaration_that_a_goto_reaches_again_leaves_any_value(tmp_path, declared, used):
    code = (
        f"static int F(int n) {{ int r = 0, left = 2; again: if (n < 1) goto out; {declared} if (left == 2) {used} = 1; r += {used}; "
        "if (--left) goto again; r += F(0); out: return r; }"
    )
    text = converted(tmp_path, named({"again": code}) + one_of(['__CPROVER_assert(f_again(1) == 2, "the value is kept");']))
    assert ("main", "the value is kept") in failed_checks(tmp_path, text) and len(text) < 2 * len(code) + 500


@pytest.mark.usefixtures("needs_clang")
@pytest.mark.parametrize("name", REFUSED)
def test_a_declaration_that_cannot_be_moved_is_refused_with_its_name(tmp_path, name):
    read = checked_text(tmp_path, HEAD + TYPES + named({"wrong": REFUSED[name]}), ())
    assert not isinstance(read.text, str) and CANNOT_BE_MOVED.format(name="é" if name == "an_accented_name" else "s") in read.text.summary


@pytest.mark.usefixtures("needs_clang")
@pytest.mark.parametrize("name", LEFT_ALONE)
def test_a_declaration_that_needs_no_change_stays_where_it_is(tmp_path, name):
    assert "__typeof__" not in converted(tmp_path, TYPES + named({"right": LEFT_ALONE[name]}))


@pytest.mark.usefixtures("needs_cbmc", "needs_clang")
def test_a_literal_that_a_jump_passes_is_reported_and_never_accepted(tmp_path):
    shapes = {"literal": KEPT_LITERAL}
    text = TYPES + named(shapes) + compared_for_any_argument(results_of_the_build(tmp_path, TYPES, shapes, ARGUMENTS), CHANGED)
    assert ("f_literal", "dereference failure: dead object in p->a") in failed_checks(tmp_path, converted(tmp_path, text))
