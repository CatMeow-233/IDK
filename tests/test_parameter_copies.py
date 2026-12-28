from __future__ import annotations

import pytest
from call_shapes_support import CHOICE, HEAD, USE_AFTER_RETURN, compared, converted, failed_checks, named, one_of, results_of_the_build
from check_agreement_support import checked_text
from enum_operand_support import is_refused_at
from record_layout_support import layout_project, tally_source

from leanc.backends.cbmc import run_cbmc
from leanc.backends.cbmc.operand_conversions import PointerChecks
from leanc.backends.counterexample.names import without_inserted_names
from leanc.foundation.status import Outcome
from leanc.rules.parameter_copies import GIVEN_PREFIX, STARTS_THE_OTHER_ARGUMENTS

TYPES = (
    "struct s { int a; int t[3]; int m[2][2]; unsigned bits : 5; }; union u { int i; float f; int t[2]; };\n"
    "typedef int three[3]; enum e { E0, E1, E2 }; struct node { int v; struct node *next; }; struct wide { int v[100]; };\n"
    "static struct s mk(int k) { struct s s = {k, {k, k + 1, k + 2}, {{k, 1}, {2, 3}}, 7}; return s; }\n"
    "static int at(const int *p) { return *p; } static void put(int *p, int v) { *p = v; } static int pick(int v) { return v + 1; }\n"
    "static int *kept; static const struct s *kept_struct;\n"
)
DECLARED = "void *malloc(unsigned long); void free(void *); void *memcpy(void *, const void *, unsigned long); int memcmp(const void *, const void *, unsigned long);\n"
ARGUMENTS = range(5)
ENDED = {
    "int": "static int *F_at(int x) { return &x; } static int F(int k) { return *F_at(k); }",
    "double": "static double *F_at(double x) { return &x; } static int F(int k) { return *F_at(k + 1.0) > 0; }",
    "pointer": "static int **F_at(int *x) { return &x; } static int F(int k) { return **F_at(&k); }",
    "struct": "static struct s *F_at(struct s x) { return &x; } static int F(int k) { return F_at(mk(k))->a; }",
    "const_struct": "static const struct s *F_at(const struct s x) { return &x; } static int F(int k) { return F_at(mk(k))->m[1][0]; }",
    "member": "static int *F_at(struct s x) { return &x.a; } static int F(int k) { return *F_at(mk(k)); }",
    "member_array": "static int *F_at(struct s x) { return x.t; } static int F(int k) { return F_at(mk(k))[1]; }",
    "row": "static int *F_at(struct s x) { return x.m[1]; } static int F(int k) { return F_at(mk(k))[1]; }",
    "element": "static int *F_at(struct s x, int i) { return &x.t[i]; } static int F(int k) { return *F_at(mk(k), 2); }",
    "step_of_an_array": "static int *F_at(struct s x, int i) { return x.t + i; } static int F(int k) { return *F_at(mk(k), 2); }",
    "address_of_an_address": "static int *F_at(struct s x) { return &(&x)->m[1][1]; } static int F(int k) { return *F_at(mk(k)); }",
    "union": "static union u *F_at(union u x) { return &x; } static int F(int k) { union u u = {k}; return F_at(u)->i; }",
    "array_of_a_union": "static int *F_at(union u x) { return x.t; } static int F(int k) { union u u = {k}; return F_at(u)[0]; }",
    "enum": "static enum e *F_at(enum e x) { return &x; } static int F(int k) { return *F_at(k ? E1 : E2); }",
    "bool": "static _Bool *F_at(_Bool x) { return &x; } static int F(int k) { return *F_at(k); }",
    "character": "static char *F_at(char x) { return &x; } static int F(int k) { return *F_at((char)k); }",
    "const": "static const int *F_at(const int x) { return &x; } static int F(int k) { return *F_at(k); }",
    "volatile": "static volatile int *F_at(volatile int x) { return &x; } static int F(int k) { return *F_at(k); }",
    "array": "static int **F_at(int x[3]) { return &x; } static int F(int k) { int t[3] = {k}; return **F_at(t); }",
    "named_array": "static int **F_at(three x) { return &x; } static int F(int k) { three t = {k}; return **F_at(t); }",
    "const_array": "static int *const *F_at(int x[const 3]) { return &x; } static int F(int k) { int t[3] = {k}; return **F_at(t); }",
    "table": "static int (**F_at(int x[][2]))[2] { return &x; } static int F(int k) { int t[2][2] = {{k}}; return (**F_at(t))[0]; }",
    "function": "static int (**F_at(int x(int)))(int) { return &x; } static int F(int k) { return (*F_at(pick))(k); }",
    "function_pointer": "static int (**F_at(int (*x)(int)))(int) { return &x; } static int F(int k) { return (*F_at(pick))(k); }",
    "old_style": "static int *F_at(x) int x; { return &x; } static int F(int k) { return *F_at(k); }",
    "beside_one_without_a_name": "static int *F_at(int n, struct s x, int) { return n ? x.t : &x.a; } static int F(int k) { return *F_at(k, mk(k), 1); }",
    "length_of_another": "static int *F_at(int n, int t[n]) { t[0] = n; return &n; } static int F(int k) { int t[5]; return *F_at(3 + (k & 1), t); }",
    "declared_before": "static int *F_at(int first); static int *F_at(int x) { return &x; } static int F(int k) { return *F_at(k); }",
    "kept": "static void F_keep(int x) { kept = &x; } static int F(int k) { F_keep(k); return *kept; }",
    "kept_struct": "static void F_keep(struct s x) { kept_struct = &x; } static int F(int k) { F_keep(mk(k)); return kept_struct->a; }",
    "given_out": "static void F_put(int **out, int x) { *out = &x; } static int F(int k) { int *p; F_put(&p, k); return *p; }",
    "on_the_heap": "static int **F_at(int x) { int **p = malloc(sizeof *p); if (p) *p = &x; return p; } "
    "static int F(int k) { int **p = F_at(k); int v = p ? **p : 0; free(p); return v; }",
    "list": "static struct node *F_head; static void F_push(struct node x) { x.next = F_head; F_head = &x; } "
    "static int F(int k) { struct node n = {k}; F_head = 0; F_push(n); F_push(n); return F_head->v; }",
    "handed_on": "static int *F_same(int *p) { return p; } static int *F_at(int x) { return F_same(&x); } static int F(int k) { return *F_at(k); }",
    "recursion": "static int *F_at(int x, int n) { if (n) return F_at(x + 1, n - 1); return &x; } static int F(int k) { return *F_at(k, 2); }",
    "returned_early": "static int *F_at(int x) { if (x > 2) return &x; kept = 0; return &x; } static int F(int k) { return *F_at(k); }",
    "behind_a_goto": "static int *F_at(int x) { int *p = &x; if (x) goto out; x = 2; out: return p; } static int F(int k) { return *F_at(k); }",
    "in_a_loop": "static int *F_at(int x) { for (;;) { int y = x; if (y) return &x; x++; } } static int F(int k) { return *F_at(k); }",
    "inline": "static inline int *F_at(int x) { return &x; } static int F(int k) { return *F_at(k); }",
    "through_a_library_function": "static int *F_at(int x, int y) { return memcpy(&x, &y, sizeof x); } static int F(int k) { return *F_at(1, k); }",
    "written": "static int *F_at(int x) { return &x; } static int F(int k) { *F_at(k) = 3; return 3; }",
    "wide_struct": "static int *F_at(struct wide x) { return x.v; } static int F(int k) { struct wide l; l.v[0] = l.v[1] = k; return F_at(l)[1]; }",
}
HONEST = {
    "handed_down": "static int F(int x) { put(&x, x + 2); return x; }",
    "sum_of_an_array": "static int F_sum(const int *p, int n) { int s = 0; for (int i = 0; i < n; i++) s += p[i]; return s; } "
    "static int F_of(struct s x) { return F_sum(x.t, 3) + F_sum(x.m[1], 2); } static int F(int k) { return F_of(mk(k)); }",
    "changed": "static struct s F_of(struct s x) { int *p = x.t; p[1] = 9; x.a = p[0] + p[1]; return x; } "
    "static int F(int k) { struct s s = mk(k), r = F_of(s); return r.a * 100 + s.t[1]; }",
    "const": "static int F_of(const struct s x, const int y) { const int *p = &y; return at(p) + at(x.t); } static int F(int k) { return F_of(mk(k), k); }",
    "recursion": "static int F_of(int x, int *above) { int own = x; if (x < 1) return *above; int r = F_of(x - 1, &x); return r + x * 10 + own + *above; } "
    "static int F(int k) { return F_of(k, &k); }",
    "two_calls": "static int F_of(int n, struct s x) { put(&x.t[n & 1], n); return n < 2 ? at(x.t) : F_of(n - 1, x) + F_of(n - 2, x) * 2; } "
    "static int F(int k) { return F_of(k, mk(3)); }",
    "text": "static int F_of(const char *x) { const char **p = &x; while (**p) ++*p; return **p + 3; } static int F(int k) { return F_of(\"abc\" + (k & 1)); }",
    "length": "static int F_of(int n, int t[n]) { int *p = &n; for (int i = 0; i < *p; i++) t[i] = i; return t[n - 1] + (int)sizeof(n); } "
    "static int F(int k) { int t[8]; return F_of(k + 1, t); }",
    "old_style": "static int F_of(x, y) int y; struct s x; { return at(&y) * 10 + at(x.t); } static int F(int k) { return F_of(mk(k), k); }",
    "goto": "static int F(int x) { int *p = &x; again: if (*p < 3) { ++*p; goto again; } if (x > 5) goto out; x += 20; out: return x; }",
    "switch": "static int F_of(int x, int y) { put(&y, x); switch (y) { case 0: return 1; case 1: { int x = 3; return at(&x) + y; } default: break; } "
    "return x + y; } static int F(int k) { return F_of(k, 9); }",
    "static_beside": "static int F_of(int x) { static int calls; calls = at(&x); return calls + x; } static int F(int k) { return F_of(k) + F_of(1); }",
    "union": "static int F_of(union u x) { int *p = x.t; p[1] = 4; return x.i + p[1]; } "
    "static int F(int k) { union u u = {.t = {k, 1}}; return F_of(u) + u.t[1]; }",
    "swap": "static void F_swap(int *a, int *b) { int t = *a; *a = *b; *b = t; } static int F_of(int x, int y) { if (x > y) F_swap(&x, &y); return x * 10 + y; } "
    "static int F(int k) { return F_of(k, 2); }",
    "hidden_by_a_block": "static int F(int x) { put(&x, x + 1); { int x = 5; put(&x, 6); } for (int x = 0; x < 2; x++) ; return x; }",
    "tag_of_its_name": "struct F_x { int v; }; static int F_of(struct F_x F_x) { struct F_x *p = &F_x; return p->v + (int)sizeof(struct F_x) + (int)sizeof F_x; } "
    "static int F(int k) { struct F_x o = {k}; return F_of(o); }",
    "counted_down": "static int F_of(unsigned x) { unsigned *p = &x; int s = 0; while (x--) s += (int)*p; return s; } static int F(int k) { return F_of((unsigned)k); }",
    "beside_other_arguments": "static int F_of(int x, int last, ...) { __builtin_va_list list; __builtin_va_start(list, last); put(&x, x + last); "
    "__builtin_va_end(list); return x; } static int F(int k) { return F_of(k, 3, 4); }",
}
UNTOUCHED = [
    "static int f(struct s x, int i) { return x.t[i] + x.m[i][0] + x.a + (int)sizeof(&x); }\n",
    "static int f(struct s *x, int *y) { return at(&x->a) + at(&y[1]) + at(x->t); }\n",
    "static int f(int k) { const int *p = ((struct s){k}).t; return at(p) + at(&(struct s){k}.a) + mk(k).t[1]; }\n",
    "static void f(unsigned x, struct s y, unsigned char *out) { memcpy(out, &x, sizeof x); memcpy(out, y.t, sizeof y.t); }\n",
    "static int f(struct s x, int i, const int *p) { return *(x.t + i) + (&*x.m[1])[i] + (p == &x.a) + memcmp(&x, p, sizeof x); }\n",
    "int main(int count, char **arguments) { return at(&count); }\n",
]
RAISED = "struct w_limits { unsigned low, high; };\nstatic void w_put(unsigned *to)\n{\n    *to += 1;\n}\n"
RAISED_BY_VALUE = {
    "renamed": "static unsigned w_raised(struct w_limits limits, unsigned count)\n{\n    w_put(&limits.low);\n    return limits.low + count;\n}\n",
    "in_a_block": "static unsigned w_raised(limits, count) struct w_limits limits; unsigned count;\n{\n    w_put(&limits.low);\n    return limits.low + count;\n}\n",
}
STARTS_FROM_ITS_COPY = "static int f(int last, ...) { __builtin_va_list list; __builtin_va_start(list, last); put(&last, 3); return last; }\n"


@pytest.mark.usefixtures("needs_cbmc", "needs_clang")
@pytest.mark.parametrize("pointers", [PointerChecks.NONE, PointerChecks.COPIED_POINTERS])
def test_every_use_of_a_parameter_behind_its_call_is_reported(tmp_path, pointers):
    assert results_of_the_build(tmp_path, DECLARED + TYPES, ENDED, [3]) == {name: [USE_AFTER_RETURN] for name in ENDED}
    text = DECLARED + TYPES + named(ENDED) + one_of(f"f_{name}(3);" for name in ENDED)
    if not pointers.are_made:
        assert failed_checks(tmp_path, HEAD + text) == set()
    found = failed_checks(tmp_path, converted(tmp_path, text, pointers))
    ended = {function.removeprefix("f_") for function, failure in found if failure.startswith("dereference failure: dead object")}
    assert ended == set(ENDED) and {function for function, _ in found} == {f"f_{name}" for name in ENDED}


@pytest.mark.usefixtures("needs_cbmc", "needs_clang")
@pytest.mark.parametrize("pointers", [PointerChecks.NONE, PointerChecks.COPIED_POINTERS])
def test_a_function_that_uses_the_address_of_its_parameter_computes_what_the_build_does(tmp_path, pointers):
    built = results_of_the_build(tmp_path, TYPES, HONEST, ARGUMENTS)
    for names in [[name] for name in HONEST] if pointers.are_made else [list(HONEST)]:
        text = TYPES + named({name: HONEST[name] for name in names}) + compared({name: built[name] for name in names}, ARGUMENTS)
        assert failed_checks(tmp_path, converted(tmp_path, text, pointers)) == {("main", f"{name} is reached") for name in names}


@pytest.mark.usefixtures("needs_cbmc", "needs_clang")
def test_a_report_names_the_parameter_as_it_is_written(tmp_path):
    text = f"{TYPES}{CHOICE}int f(struct s x, int n);\nint f(struct s x, int n) {{ put(&n, n); return at(x.t) + x.t[n]; }}\n"
    checked = converted(tmp_path, f"{text}int main(void) {{ return f(mk(1), nondet_int()); }}\n")
    assert f"int f(struct s {GIVEN_PREFIX}x, int {GIVEN_PREFIX}n) {{" in checked and checked.count("\n", 0, checked.index("int main")) == 9
    assert ("f", "array 'x'.t upper bound in x.t[(signed long int)n]") in failed_checks(tmp_path, checked)


@pytest.mark.usefixtures("needs_clang")
@pytest.mark.parametrize("text", UNTOUCHED)
def test_a_parameter_whose_address_stays_inside_is_left_as_it_is(tmp_path, text):
    assert GIVEN_PREFIX not in converted(tmp_path, DECLARED + TYPES + text)


@pytest.mark.usefixtures("needs_clang")
def test_the_last_parameter_before_others_cannot_be_replaced(tmp_path):
    read = checked_text(tmp_path, HEAD + TYPES + STARTS_FROM_ITS_COPY, ())
    why = STARTS_THE_OTHER_ARGUMENTS.format(code="__builtin_va_start(list, last)", name="last")
    assert is_refused_at(read.text, 6, why), read.text


@pytest.mark.usefixtures("needs_cbmc", "needs_layout_tools")
@pytest.mark.parametrize("name", RAISED_BY_VALUE)
def test_a_counterexample_shows_the_parameter_and_not_its_copy(tmp_path, name):
    source = tally_source(RAISED + RAISED_BY_VALUE[name], "w_raised((struct w_limits){(unsigned)count, 9}, 1)")
    result = run_cbmc(layout_project(tmp_path, source=source))
    assert result.outcome is Outcome.FAIL, result.summary
    shown = [step.text for failure in result.failures for step in failure.trace]
    assert "call w_raised(limits.low=4, limits.high=9, count=1)" in shown, shown
    assert not any("lean_c" in text or "$$" in text for text in (*shown, *(failure.description for failure in result.failures)))


def test_a_report_names_a_variable_beside_another_of_its_name_as_it_is_written():
    assert without_inserted_names("pointer outside object bounds in f_text$$1$$1$$x[0l] + y$$z") == "pointer outside object bounds in x[0l] + y$$z"
