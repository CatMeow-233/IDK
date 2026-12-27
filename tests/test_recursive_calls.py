from __future__ import annotations

import pytest
from call_shapes_support import CHOICE, HEAD, compared, converted, failed_checks, named, one_of, results_of_the_build
from record_layout_support import layout_project, tally_source, without_the_operand_conversions

from leanc.backends.cbmc import run_cbmc
from leanc.backends.cbmc.operand_conversions import PointerChecks
from leanc.foundation.status import Outcome

TYPES = (
    "struct pair { int a, b; int t[3]; int narrow : 5; };\nstatic const int row[4] = {3, 5, 7, 9};\n"
    "static int add(int a, int b) { return a + b; }\n"
)
ARGUMENTS = range(5)
SKIPPED = {
    "arm": "static int F(int n) { return n < 2 ? n : F(n - 1) + F(n - 2); }",
    "first_arm": "static int F(int n) { return n > 1 ? F(n - 1) + F(n - 2) : n; }",
    "short_arm": "static int F(int n) { return (n < 2 ? n + 1 : 0) ?: F(n - 1) + F(n - 2); }",
    "both_hold": "static int F(int n) { return n > 1 && F(n - 1) + F(n - 2) > 1 ? 1 : n & 1; }",
    "one_holds": "static int F(int n) { return (n < 2 || F(n - 1) - F(n - 2) > 0) + n; }",
    "arm_of_an_arm": "static int F(int n) { return n ? n > 1 ? F(n - 1) + F(n - 2) : 1 : 0; }",
    "arguments": "static int F(int n) { return n < 2 ? n : add(F(n - 1), F(n - 2)); }",
    "three_calls": "static int F(int n) { return n < 3 ? n : F(n - 1) * 2 - F(n - 2) + F(n - 3); }",
    "step_beside_a_call": "static int F(int n) { int i = 0; return n < 1 ? 0 : row[i++] + F(n - 1); }",
    "if": "static int F(int n) { int r = n; if (n > 1) r = F(n - 1) + F(n - 2); return r; }",
    "else": "static int F(int n) { int r; if (n < 2) r = n; else r = F(n - 1) + F(n - 2); return r; }",
    "else_if": "static int F(int n) { int r = 0; if (n < 1) r = 0; else if (n < 2) r = 1; else r = F(n - 1) + F(n - 2); return r; }",
    "returned": "static int F(int n) { if (n > 1) return F(n - 1) + F(n - 2); return n; }",
    "else_of_the_inner_if": "static int F(int n) { int r = 9; if (n < 6) if (n > 1) r = F(n - 1) + F(n - 2); else r = n; return r; }",
    "while": "static int F(int n) { int r = n; while (n > 1) r = F(n - 1) + F(n - 2), n = 0; return r; }",
    "for": "static int F(int n) { int r = n == 0; for (int i = 0; i < n; i++) r += F(i) * F(n - 1 - i); return r; }",
    "do": "static int F(int n) { int r = n; if (n > 1) do r = F(n - 1) + F(n - 2); while (0); return r; }",
    "step_of_a_for": "static int F(int n) { int r = n; for (; n > 1; r = F(n - 1) + F(n - 2), n = 0) r = 0; return r; }",
    "condition_of_a_do": "static int F(int n) { int r = n; do { if (n < 2) break; r++; } while (F(n - 1) + F(n - 2) > r); return r; }",
    "condition_of_a_for": "static int F(int n) { int r = 0; for (; n > 1 && F(n - 1) + F(n - 2) > r + 1; r++) ; return r; }",
    "behind_a_goto": "static int F(int n) { int r = n; if (n < 2) goto out; r = F(n - 1) + F(n - 2); out: return r; }",
    "declared_behind_a_goto": "static int F(int n) { int r = n; if (n < 2) goto out; int s = F(n - 1) + F(n - 2); r = s; out: return r; }",
    "returned_before_a_label": "static int F(int n) { if (n < 2) goto out; return F(n - 1) + F(n - 2); out: return n; }",
    "in_front_of_a_case": "static int F(int n) { int r; switch (n) { default: r = F(n - 1) + F(n - 2); break; case 0: case 1: r = n; } return r; }",
    "second_in_a_case": "static int F(int n) { int r; switch (n) { default: r = 1; r = F(n - 1) + F(n - 2); break; case 0: case 1: r = n; } return r; }",
    "declared_in_a_case": "static int F(int n) { int r; switch (n) { default: r = 1; int s = F(n - 1) + F(n - 2); r = s; break; case 0: case 1: r = n; } return r; }",
    "switch_without_braces": "static int F(int n) { int r = n; switch (n > 1) case 1: r = F(n - 1) + F(n - 2); return r; }",
    "through_another_function": "static int F(int n); static int F_other(int n) { return n < 2 ? n : F(n - 1) + F(n - 2); } "
    "static int F(int n) { return n < 2 ? n : F_other(n - 1) + F_other(n - 2); }",
    "through_a_pointer": "static int F(int n); static int (*F_again)(int) = F; static int F(int n) { return n < 2 ? n : F_again(n - 1) + F_again(n - 2); }",
    "through_an_argument": "static int F_of(int (*g)(int), int n) { return g(n); } static int F(int n) { return n < 2 ? n : F_of(F, n - 1) + F_of(F, n - 2); }",
    "member_of_a_literal": "static struct pair F_mk(int n) { return n < 2 ? (struct pair){n} : (struct pair){F_mk(n - 1).a + F_mk(n - 2).a, 1}; } "
    "static int F(int n) { return F_mk(n).a; }",
    "bit_field": "static struct pair *F_at(struct pair *p, int n) { p->narrow += n; return p; } static int F(int n) { struct pair p = {0}; "
    "int v = n ? F_at(&p, 1)->narrow : 0; return v + (n ? F(n - 1) + F(0) : 0); }",
    "wider_type": "static long F_long(int n) { return n < 2 ? n : F_long(n - 1) + F_long(n - 2) + 4294967296; } "
    "static int F(int n) { return (int)(F_long(n) >> 32) + (int)F_long(n); }",
    "narrower_type": "static unsigned char F_byte(int n) { return n < 2 ? n + 254 : F_byte(n - 1) + F_byte(n - 2); } static int F(int n) { return F_byte(n); }",
    "fraction": "static double F_half(int n) { return n < 2 ? n + 0.5 : F_half(n - 1) + F_half(n - 2); } static int F(int n) { return (int)(F_half(n) * 2); }",
    "text": "static const char *F_text(int n) { return n < 2 ? \"ab\" : F_text(n - 1)[1] == F_text(n - 2)[1] ? \"cde\" : \"f\"; } "
    "static int F(int n) { return F_text(n)[1]; }",
    "variable_behind_a_goto": "static int F(int n) { int r = n; if (n < 2) goto out; int s = n * 10; r = F(n - 1) + s; out: return r; }",
    "variables_behind_a_goto": "static int F(int n) { int r = n; if (n < 2) goto out; int a = F(n - 1); int b = F(n - 2); r = a + b; out: return r; }",
    "variables_of_a_case": "static int F(int n) { int r; switch (n) { default: ; int a = F(n - 1); int b = F(n - 2); r = a * b; break; case 0: r = 1; break; case 1: r = 2; } return r; }",
    "declared_by_a_case": "static int F(int n) { int r; switch (n) { default: int a = F(n - 1); int b = F(n - 2); r = a * b; break; case 0: r = 1; break; case 1: r = 2; } return r; }",
    "struct_behind_a_goto": "static int F(int n) { struct pair p = {n}; if (n < 2) goto out; struct pair q = {F(n - 1)}; p.a = F(n - 2) + q.a; out: return p.a; }",
    "address_given_to_a_call": "static void F_put(int v, int *to) { *to = v; } "
    "static int F(int n) { int r = n; if (n < 2) goto out; int s; F_put(n * 10, &s); r = F(n - 1) + s; out: return r; }",
    "two_labels": "static int F(int n) { int r = 1; if (n < 1) goto out; int a = n * 3; if (n < 2) goto less; int b = n * 5; "
    "r = F(n - 1) + F(n - 2) + a + b; less: r += 2; out: return r; }",
    "initial_value": "static int F(int n) { int r = n < 2 ? n : F(n - 1) + F(n - 2), s = r > 0 && add(F(0), r) > 1; return r + s; }",
}
RIGHT_AS_WRITTEN = {
    "condition_of_an_if": "static int F(int n) { if (n < 2) return n; if (F(n - 1) + F(n - 2) > 2) return 2; return 1; }",
    "last_case": "static int F(int n) { int r; switch (n) { case 0: case 1: r = n; break; default: r = F(n - 1) + F(n - 2); } return r; }",
    "no_value": "static void F_add(int n, int *to) { n < 2 ? (void)(*to += n) : (void)(F_add(n - 1, to), F_add(n - 2, to)); } "
    "static int F(int n) { int r = 0; F_add(n, &r); return r; }",
    "arms_without_a_value": "static void F_put(int v, int *to) { *to += v; } static void F_add(int n, int *to) { n < 2 ? F_put(n, to) : F_add(n - 1, to); } "
    "static int F(int n) { int r = 0; F_add(n, &r); return r; }",
    "whole_struct": "static struct pair F_mk(int n) { struct pair p = {n, 1}; return n < 2 ? p : F_mk(F_mk(n - 1).a > 3 ? 1 : 0); } static int F(int n) { return F_mk(n).a; }",
    "array": "static struct pair *F_at(struct pair *p, int n) { const int *t = n > 1 ? F_at(p, n - 1 + F_at(p, 0)->a)->t : p->t; p->b += t[1]; return p; } "
    "static int F(int n) { struct pair p = {0, 0, {1, 2, 3}}; const int *t = n ? F_at(&p, n)->t : p.t; return t[2] + p.b + (t == p.t); }",
    "list": "static int F(int n) { if (n < 2) return n; int t[2] = {F(n - 1), F(n - 2)}; return t[0] + t[1]; }",
    "row": "static int (*F_at(int (*m)[2], int n))[2] { return n ? F_at(m, n - 1) : m; } "
    "static int F(int n) { int m[2][2] = {{1, 2}, {3, 4}}; int *r = n > 2 ? F_at(m, n)[1] : m[0]; r[1] = 7; return m[0][1] * 10 + m[1][1]; }",
}
UNTOUCHED = {
    "without_recursion": "static int F(int n) { if (n) return add(n, 1) + add(n, 2); return n ? add(1, n) : 0; }",
    "a_call_of_the_library": "extern unsigned long strlen(const char *); int F(const char *s) { return s ? (int)strlen(s) : 0; }",
    "kept_literal": "static int F_of(const int *p) { return *p; } static int F(int n) { return n < 2 ? n : F_of((int[]){n}) + F(n - 2); }",
}
FIBONACCI = "static unsigned w_fib(unsigned n)\n{\n    return n < 2 ? n : w_fib(n - 1) + w_fib(n - 2);\n}\n"
NEEDED_BEHIND = {
    "address": "int s = n * 10; p = &s; r = F(n - 2); out: return *p + r;",
    "static": "static int s = 3; int t = n; r = F(n - 2) + t; out: return s + r;",
    "type": "typedef int count; count s = n; r = F(n - 2) + s; out: return (count)r;",
    "literal": "int s = n; p = (int[]){n, s}; r = F(n - 2); out: return *p + r;",
    "goto_back": "int s = n; r = F(n - 2) + s; if (r == 99) goto start; out: return r;",
}
IN_SEVERAL_FILES = "inline int shown(int n) { if (n) return other(n - 1) + other(n - 2); return 0; }\n"


@pytest.mark.usefixtures("needs_cbmc", "needs_clang")
@pytest.mark.parametrize("pointers", [PointerChecks.NONE, PointerChecks.COPIED_POINTERS])
@pytest.mark.parametrize("shapes, wrong_as_written", [(SKIPPED, set(SKIPPED)), (RIGHT_AS_WRITTEN, set())])
def test_a_function_that_calls_itself_gets_the_values_of_the_build(tmp_path, shapes, wrong_as_written, pointers):
    text = TYPES + named(shapes) + compared(results_of_the_build(tmp_path, TYPES, shapes, ARGUMENTS), ARGUMENTS)
    if not pointers.are_made:
        as_written = {failure for function, failure in failed_checks(tmp_path, HEAD + text, "--unwind", "6") if function == "main"}
        assert as_written & set(shapes) == wrong_as_written
    assert failed_checks(tmp_path, converted(tmp_path, text, pointers)) == {("main", f"{name} is reached") for name in shapes}


@pytest.mark.usefixtures("needs_cbmc", "needs_clang")
def test_the_value_of_the_first_call_is_never_too_narrow_as_written(tmp_path):
    code = "static int F(int n) { return n < 2 ? n : F(n - 1) + F(n - 2); }"
    either = one_of(['int r = f_open(4), v = nondet_int(); __CPROVER_assert(r != v, "any value");'])
    ways = [f'int r = f_open(4); __CPROVER_assert(r != {value}, "{value}");' for value in (3, 4, -7)]
    found = failed_checks(tmp_path, HEAD + named({"open": code}) + one_of(ways), "--unwind", "9")
    assert found == {("main", "3"), ("main", "4"), ("main", "-7")}
    assert ("main", "any value") in failed_checks(tmp_path, HEAD + named({"open": code}) + either, "--unwind", "9")


@pytest.mark.usefixtures("needs_clang")
@pytest.mark.parametrize("name", UNTOUCHED)
def test_other_code_is_left_as_it_is(tmp_path, name):
    text = TYPES + named({name: UNTOUCHED[name]})
    assert converted(tmp_path, text) == HEAD + text


@pytest.mark.usefixtures("needs_clang")
@pytest.mark.parametrize("name", NEEDED_BEHIND)
def test_what_the_code_behind_a_label_needs_stays_outside_a_block(tmp_path, name):
    code = f"static int F(int n) {{ int r = n, *p = &r; start: if (n < 2) goto out; {NEEDED_BEHIND[name]} }}"
    kept = converted(tmp_path, named({"kept": code}))
    assert "{ r = f_kept(n - 2)" in kept and not any(f"goto out; {{ {word}" in kept for word in ("int", "static", "typedef"))


@pytest.mark.usefixtures("needs_clang")
def test_a_function_that_several_files_define_is_changed_whatever_a_file_shows_of_the_others(tmp_path):
    alone = converted(tmp_path / "alone", f"int other(int n);\n{IN_SEVERAL_FILES}")
    beside = converted(tmp_path / "beside", f"int other(int n) {{ return n; }}\n{IN_SEVERAL_FILES}")
    assert alone.split("\n")[2] == beside.split("\n")[2] != IN_SEVERAL_FILES.rstrip()


@pytest.mark.usefixtures("needs_clang")
def test_a_function_of_another_file_may_call_back(tmp_path):
    text = f"{CHOICE}int other(int n);\nint asked(int n) {{ if (n) return other(n - 1) + other(n); return nondet_int(); }}\n"
    assert "{ return other(n - 1) + other(n); }" in converted(tmp_path / "outside", text)
    static = text.replace("int asked", "static int asked")
    assert converted(tmp_path / "inside", static) == HEAD + static


@pytest.mark.usefixtures("needs_cbmc", "needs_layout_tools")
def test_the_bounded_gate_passes_a_function_that_calls_itself_twice(tmp_path, monkeypatch):
    source = tally_source(FIBONACCI, "w_fib(4) - 3")
    passed = run_cbmc(layout_project(tmp_path / "read", source=source))
    assert passed.outcome is Outcome.PASS, passed.summary
    without_the_operand_conversions(monkeypatch)
    assert run_cbmc(layout_project(tmp_path / "as_written", source=source)).outcome is Outcome.FAIL
