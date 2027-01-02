from __future__ import annotations

import pytest
from check_agreement_support import SIGNED, ZERO, Shape, checked_text, model_errors, native_errors
from inductive_outcome_support import inductive_outcome

from leanc.backends.cbmc.execution import ToolProblem
from leanc.backends.inductive.problems import ATOMIC_BUILT_IN, REACHED_FENCE
from leanc.foundation.status import Outcome
from leanc.rules.atomic_built_ins import KEPT, NAME_IN_USE

pytestmark = pytest.mark.usefixtures("needs_clang")

DECLARATIONS = (
    "typedef float level; struct pair { _Alignas(8) int one; int two; }; static int step(int *k) { return (*k)++; }\n"
    "struct ring { int slots[3]; int head; }; static void swap(int *slot, void *value, void *old) { __atomic_exchange(slot, value, old, 5); }\n"
)
SUMS = {
    "__atomic_fetch_add({place}, {step}, 5)": ("v", "+"), "__atomic_add_fetch({place}, {step}, 5)": ("sum", "+"), "__atomic_fetch_sub({place}, {step}, 5)": ("v", "-"),
    "__atomic_sub_fetch({place}, {step}, 5)": ("sum", "-"), "__sync_fetch_and_add({place}, {step})": ("v", "+"), "__sync_add_and_fetch({place}, {step})": ("sum", "+"),
    "__sync_fetch_and_sub({place}, {step})": ("v", "-"), "__sync_sub_and_fetch({place}, {step})": ("sum", "-"),
}
LIMITS = {"signed char": 1 << 7, "char": 1 << 7, "short": 1 << 15, "int": 1 << 31, "long": 1 << 63, "long long": 1 << 63}
SAME_VALUES = (
    "int slot = a, value[2] = {5, 5}, first = a >> 9; __atomic_exchange(&slot, &value[0], &value[1 - first], 5); (void)(1 / (slot == 5 && value[1 - first] == a));",
    "int slot[2] = {a, 5}, value = 7, first = a >> 9; __atomic_exchange(&slot[0], &value, &slot[1 - first], 5); (void)(1 / (slot[0] == (first ? a : 7) && slot[1 - first] == a));",
    "int slot = a, old = 1; __atomic_exchange(&slot, &slot, &old, 5); (void)(1 / (slot == a && old == a));",
    "struct pair slot = {a, 1}, value = {2, 3}; __atomic_exchange(&slot, &value, &value, 5); (void)(1 / (slot.two == 3 && value.one == a));",
    "float slot = 1.5f, value = a; __atomic_exchange(&slot, &value, &value, 5); (void)(1 / (slot == a && value == 1.5f));",
    "int x, *slot = &x, *value = &a; volatile int *volatile *unused = 0; (void)unused; __atomic_exchange(&slot, &value, &value, 5); (void)(1 / (*slot == a && value == &x));",
    "int k = 0, slot[2] = {a, 1}, value[2] = {5, 6}, old[2] = {0}; a ? __atomic_exchange(&slot[step(&k)], &value[1], old, 5) : (void)0; (void)(1 / (k == 1 && slot[0] == 6 && old[0] == a));",
    "int k = 0, slot[2] = {1, 2}, value[2] = {5, 6}, old[2] = {0}; __atomic_exchange(&slot[0], value + step(&k), old, 5); __atomic_exchange(&slot[0], value, &old[step(&k)], 5); (void)(1 / (k == 2 && old[1] == 5));",
    "float slot = 0.0f * (a >> 9 ? -1 : 1), none = 0.0f, next = 9; int done = __atomic_compare_exchange(&slot, &none, &next, 0, 5, 5); (void)(1 / (done == !(a >> 9) && (done ? slot == 9 : __builtin_signbitf(none) != 0)));",
    "double slot = 0.0 * (a >> 9 ? -1 : 1), none = 0.0, next = 9; int done = __atomic_compare_exchange(&slot, &none, &next, 1, 5, 5); (void)(1 / (done == !(a >> 9)));",
    'level slot = __builtin_nanf(""), next = 9; volatile level *at = &slot; level none = slot; int done = __atomic_compare_exchange(at, &none, &next, 0, 5, 5); (void)(1 / (done && slot == 9));',
    "struct pair slot = {a, 1}, none = slot, next = {2, 3}; int done = __atomic_compare_exchange(&slot, &none, &next, 0, 5, 5); (void)(1 / (done && slot.two == 3));",
    "int k = 0, v[2] = {2147483647, 1}, by[2] = {1, 2}; __atomic_fetch_add(v + step(&k), 1, 5); __sync_fetch_and_add(v, by[step(&k)]); (void)(1 / (k == 2 && v[0] == -2147483647 + 1));",
    "int v = 5; long wide = 1l << 32; __atomic_fetch_add(&v, wide + 1, 5); (void)(1 / (v == 6)); unsigned u = 0; (void)(1 / (__atomic_sub_fetch(&u, 1, 5) == 4294967295u));",
    "int v = 1, w = 2; (void)(1 / (__atomic_add_fetch(&v, __atomic_fetch_add(&w, 1, 5), 5) == 3 && w == 3));",
    "int v = 5; __atomic_fetch_sub(&v, -1.5f, 5); (void)(1 / (v == 6));",
    "int slot = 1069547520, value = a; float old = 0; __atomic_exchange(&slot, &value, &old, 5); (void)(1 / (slot == a && old == 1.5f));",
    "int slot = a, old = 0; float value = 1.5f; __atomic_exchange(&slot, &value, &old, 5); (void)(1 / (slot == 1069547520 && old == a));",
    "int slot = a, value = 5, old = 0; __atomic_exchange(&slot, &value, &old, step(&value)); (void)(1 / (slot == 6 && old == a));",
    "struct pair slot = {a, 1}, value = {2, 3}, old = {0}; { struct pair { char one; }; __atomic_exchange(&slot, &value, &old, 5); } (void)(1 / (slot.two == 3 && old.one == a));",
    "struct ring r = {{1, 2, 3}, 5}; int at = a >> 9, value = 9, old = 0; swap(&r.slots[at], &value, &old); (void)(1 / (r.slots[at] == 9 && old == 1 + at && r.head == 5));",
)
BESIDE_A_LITERAL = (
    "int *slot = &a, *old = 0; __atomic_exchange(&slot, &(int *){&(int){7}}, &old, 5); __atomic_exchange(&slot, &(int *){&(int){8}}, &old, 5); (void)(1 / (*slot == 8 && *old == 7));",
    "{ struct own { _Alignas(8) int one; int two; } slot = {a, 1}, old; __atomic_exchange(&slot, &(struct own){2, 3}, &old, 5); (void)(1 / (slot.two == 3 && old.one == a)); }",
    "int *slot = 0, *old = 0, n = 0; again: switch (n) { case 0: case 1: __atomic_exchange(&slot, &(int *){&(int){n + 7}}, &old, 5); (void)(1 / (*slot == n + 7)); } if (n++ < 1) goto again; (void)(1 / (n == 2));",
    "int slot = a, old = 0; for (int i = 0, *at = &slot; i < 2; i++, __atomic_exchange(at, &(int){i}, &old, 5)) (void)i; (void)(1 / (slot == 2 && old == 1));",
    "int s = a, t = 0; switch (a >> 9) { case 0: t = 1; break; case 1: case 2: __atomic_exchange(&s, &(int){1}, &t, 5); break; default: s = 0; } (void)(1 / (t == ((a >> 9) ? a : 1)));",
    "int s = a, t = 0; if (a >> 9) goto done; s = a; done: __atomic_exchange(&s, &(int){1}, &t, 5); (void)(1 / (s == 1 && t == a));",
    "int s = a, t = a; if (a >> 9) goto done; if (a == 1) done: __atomic_exchange(&s, &(int){1}, &t, 5); (void)(1 / (s == ((a >> 9) ? 1 : a) && t == a));",
    "int (*slot)[2] = 0, (*old)[2] = 0; __atomic_exchange(&slot, &(int (*)[2]){&(int[2]){a, 1}}, &old, 5); (void)(1 / ((*slot)[0] == a && old == 0));",
    "struct pair one = {a, 1}, *slot = 0, *old = &one; { struct pair *pair = &one; __atomic_exchange(&slot, &(struct pair *){pair}, &old, 5); } (void)(1 / (slot == &one && old == 0));",
    "typedef long wide; wide slot = a, old = 0, *at = &slot; { typedef int wide; __atomic_exchange(at, &(long){(wide)3}, &old, 5); } (void)(1 / (slot == 3 && old == a));",
    "int s = a, v = 1; if ((__atomic_exchange(&s, &v, &(int){0}, 5), s == 1)) v = 9; (void)(1 / (v == 9 && s == 1));",
    "int s = a, v = 1, n = 0; for (int i = 0; i < 2; __atomic_exchange(&s, &v, &(int){0}, 5), i++) n += s; (void)(1 / (n == a + 1));",
    "int (*slot)(int *) = step, (*old)(int *) = 0; __atomic_exchange(&slot, &(int (*)(int *)){0}, &old, 5); (void)(1 / (slot == 0 && old == step));",
)
LOOP = """#include "tally.h"
int tally_below(const int *a, int n, int x)
{
    int c = 0;
    for (int i = 0; i < n; i++) {
        if (a[i] < x) {
            @;
        }
    }
    return c;
}
"""
CONTRACT = {"file": "src/tally.c", "line": 5, "invariant": ["0 <= i", "i <= n", "0 <= c", "c <= i"], "assigns": ["i", "c"], "decreases": "n - i"}


def _sums(names: str | tuple[str, ...]) -> list[tuple[Shape, tuple]]:
    cases = []
    for call, (result, sign) in ((call, meaning) for call, meaning in SUMS.items() if call.startswith(names)):
        for kind, limit in LIMITS.items():
            for value, by in ((limit - 1, 1), (-limit, -1), (3, 4), (-limit, 1)):
                total = (value + by if sign == "+" else value - by) + limit
                sum_ = total % (2 * limit) - limit
                start, end = (f"({kind})({number + 1}ll - 1)" if number < 0 else f"{number}ll" for number in (value, sum_))
                run = call.format(place="&v", step=f"({by})")
                cases.append((Shape(f"{kind} v = {start}; {kind} got = {run}; (void)(1 / (v == {end} && got == {start if result == 'v' else end}));", ("int",)), (0,)))
    return cases


@pytest.mark.usefixtures("needs_cbmc")
@pytest.mark.parametrize("names", ["__atomic_fetch_", "__sync_fetch_", ("__atomic_add_", "__atomic_sub_"), ("__sync_add_", "__sync_sub_")])
def test_a_sum_of_an_atomic_built_in_wraps_as_in_the_build(tmp_path, names):
    cases = _sums(names)
    assert native_errors(tmp_path, cases, DECLARATIONS) == [set()] * len(cases)
    assert any(SIGNED in errors for errors in model_errors(tmp_path, cases, DECLARATIONS, as_written=True)) == ("__atomic" in names[0] or "__atomic" in names)
    found = model_errors(tmp_path, cases, DECLARATIONS, checks=())
    assert [(case[0].code, errors) for case, errors in zip(cases, found) if errors] == []


@pytest.mark.usefixtures("needs_cbmc")
@pytest.mark.parametrize(("codes", "misread"), [(SAME_VALUES, 6), (BESIDE_A_LITERAL, 0)], ids=["variables", "literals"])
def test_an_exchange_stores_and_compares_the_bytes_of_the_build_and_evaluates_its_arguments_once(tmp_path, codes, misread):
    cases = [(Shape(code, ("int",)), (a,)) for code in codes for a in (300, 600)]
    assert not any(ZERO in errors for errors in native_errors(tmp_path, cases, DECLARATIONS))
    assert sum(ZERO in errors for errors in model_errors(tmp_path, cases[:10], DECLARATIONS, as_written=True)) == misread
    found = model_errors(tmp_path, cases, DECLARATIONS, checks=())
    assert [(case[0].code, case[1], errors) for case, errors in zip(cases, found) if errors] == []


@pytest.mark.parametrize("call", SUMS)
def test_every_signed_sum_is_computed_without_a_sign_where_no_check_asks_for_it(tmp_path, call):
    text = f"int f(int *p) {{ return {call.format(place='p', step='1')}; }}\n"
    assert "((unsigned int *)(p))" in checked_text(tmp_path, text, ()).text
    assert all("unsigned int" not in checked_text(tmp_path, text, (check,)).text for check in ("conversion", "unsigned-overflow"))


@pytest.mark.parametrize("call", ["__atomic_store_n(p, 1, 5)", "__atomic_exchange_n(p, 1, 5)", "__atomic_compare_exchange(p, q, q, 0, 5, 5)", "__atomic_fetch_or(p, 1, 5)", "__atomic_fetch_add(u, 1, 5)", "__sync_fetch_and_add(s, 1)"])
def test_a_built_in_that_cbmc_computes_as_the_build_stays_as_it_is(tmp_path, call):
    text = checked_text(tmp_path, f"void f(int *p, int *q, unsigned *u, short *s) {{ {call}; }}\n", ()).text
    assert KEPT not in text and "*)" not in text


@pytest.mark.parametrize("declared", [["typedef __typeof__(n ? 1.0f : 2) some; __typeof__(({ some x; x; }))"], ["typedef float some; some", "typedef double some; some"]])
def test_a_compared_type_that_is_not_known_or_has_two_meanings_is_refused(tmp_path, declared):
    functions = (f"void f{at}(void *p, int n) {{ {kind} *at = p; __atomic_compare_exchange(at, at, at, 0, 5, 5); }}\n" for at, kind in enumerate(declared))
    refused = checked_text(tmp_path, "".join(functions), ()).text
    assert isinstance(refused, ToolProblem) and refused.outcome is Outcome.INCONCLUSIVE and "`float *`" in refused.summary


def test_a_name_of_the_inserted_code_is_refused(tmp_path):
    used = checked_text(tmp_path, f"int {KEPT}old; void f(int *p) {{ __atomic_exchange(p, p, p, 5); }}\n", ()).text
    assert isinstance(used, ToolProblem) and NAME_IN_USE in used.summary


@pytest.mark.usefixtures("needs_toolchain")
@pytest.mark.parametrize("step", ["__atomic_store_n(&c, c + 1, 5)", "__sync_fetch_and_add(&c, 1)"])
def test_the_inductive_gate_names_each_atomic_built_in_of_the_program(tmp_path, step):
    refused = inductive_outcome(tmp_path, LOOP.replace("@", step), CONTRACT)
    assert refused.outcome is Outcome.INCONCLUSIVE and f"{ATOMIC_BUILT_IN}: src/tally.c:7: {step.partition('(')[0]}" in refused.summary


@pytest.mark.usefixtures("needs_toolchain")
def test_the_inductive_gate_names_an_atomic_built_in_of_the_harness_and_passes_the_remedy(tmp_path):
    in_the_harness = inductive_outcome(tmp_path / "harness", LOOP.replace("@", "c++"), CONTRACT, "    int k = 0; (void)__atomic_fetch_add(&k, 1, 5);\n")
    assert in_the_harness.outcome is Outcome.INCONCLUSIVE and "harness/inductive.c:9: __atomic_fetch_add" in in_the_harness.summary, in_the_harness.summary
    plain = inductive_outcome(tmp_path / "plain", LOOP.replace("@", "c = c + 1"), CONTRACT)
    assert plain.outcome is Outcome.PASS, plain.summary


@pytest.mark.usefixtures("needs_toolchain")
@pytest.mark.parametrize("fence", ["__atomic_clear((_Bool *)&c, 5)", "__atomic_thread_fence(5)", "__atomic_signal_fence(5)", "__sync_synchronize()"])
def test_the_inductive_gate_names_a_fence_that_the_harness_reaches_and_passes_one_that_it_does_not(tmp_path, fence):
    reached = inductive_outcome(tmp_path / "reached", LOOP.replace("@", f"c = c + 1; {fence}"), CONTRACT)
    assert reached.outcome is Outcome.INCONCLUSIVE and f"{REACHED_FENCE}: src/tally.c:7: {fence.partition('(')[0]}" in reached.summary
    assert [found.rule_id for found in reached.diagnostics] == ["reached-fence"]
    beside = inductive_outcome(tmp_path / "beside", f"{LOOP.replace('@', 'c = c + 1')}void publish(int c) {{ {fence}; }}\n", CONTRACT)
    assert beside.outcome is Outcome.PASS, beside.summary
