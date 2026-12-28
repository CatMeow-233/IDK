from __future__ import annotations

import pytest
from call_shapes_support import HEAD, OPTIONS, compared, converted, failed_checks, named, one_of, results_of_the_build
from check_agreement_support import checked_text, whole_program, with_order_checks
from front_end_words_support import run_in

from leanc.backends.cbmc.operand_conversions import PointerChecks
from leanc.rules.called_pointers import CALLED_POINTER
from leanc.rules.inserted_checks import OPEN_ORDER
from leanc.toolchain.tools import find_cbmc

TYPES = (
    "typedef int (*handler)(int); typedef const handler constant; typedef const handler handlers[4]; typedef void (*setter)(int, int *);\n"
    "struct ops { handler open, close; }; struct pair { int a, b; }; typedef struct pair (*maker)(int);\n"
    "static int one(int x) { return (x & 7) + 1; } static int two(int x) { return (x & 3) + 20; } static void set(int v, int *to) { *to = v + 5; }\n"
    "static struct pair made(int x) { struct pair p = {x, x + 1}; return p; } static const int count[4] = {0, 1, 0, 0};\n"
    "static const int *read_at(int k) { return k == 3 ? 0 : &count[k & 3]; } enum { SECOND = 1, NONE }; static const handler known[3] = {one, two};\n"
)
RIGHT, WRONG = 1, 3
ONE_FUNCTION = {
    "entry": "static const handler F_t[4] = {[1] = one}; static int F(int k) { return F_t[k & 3](k); }",
    "table_of_another_file": "const handler F_t[4] = {[1] = one}; static int F(int k) { return F_t[k & 3](k); }",
    "outside": "static const handler F_t[2] = {one, one}; static int F(int k) { return F_t[k](k); }",
    "far_outside": "static const handler F_t[2] = {one, one}; static int F(int k) { return F_t[k == 3 ? 100000L : 1L](k); }",
    "in_front": "static const handler F_t[2] = {one, one}; static int F(int k) { return F_t[1 - k](k); }",
    "member": "static const struct ops F_t[2] = {{one, one}, {one, 0}}; static int F(int k) { return F_t[k == 3].close(k); }",
    "alias": "static const handler F_t[2] = {one, 0}; static const handler *const F_a = F_t; static int F(int k) { return F_a[k == 3](k); }",
    "member_of_a_holder": "static const handler F_t[2] = {one, 0}; static const struct { const handler *table; } F_h = {F_t}; static int F(int k) { return F_h.table[k == 3](k); }",
    "static_in_the_function": "static int F(int k) { static const handler t[2] = {one, 0}; return t[k == 3](k); }",
    "local": "static int F(int k) { const handler t[2] = {one, 0}; return t[k == 3](k); }",
    "constant_pointer": "static const handler F_t[2] = {one, 0}; static int F(int k) { const handler f = F_t[k == 3]; return f(k); }",
    "dereferenced": "static const handler F_t[2] = {one, 0}; static int F(int k) { return (**F_t[k == 3])(k); }",
    "in_parentheses": "static const handler F_t[2] = {one, 0}; static int F(int k) { return (*(F_t[k == 3]))(k); }",
    "moved": "static const handler F_t[2] = {one, one}; static int F(int k) { return (*(F_t + k))(k); }",
    "index_of_a_caller": "static const handler F_t[2] = {one, 0}; static int F_at(int i, int k) { return F_t[i](k); } static int F(int k) { return F_at(k == 3, k); }",
    "nothing_returned": "static const setter F_t[2] = {set, 0}; static int F(int k) { int v = 0; F_t[k == 3](k, &v); return v; }",
    "struct_returned": "static const maker F_t[2] = {made, 0}; static int F(int k) { return F_t[k == 3](k).b; }",
    "in_a_sum": "static const handler F_t[2] = {one, 0}; static int F(int k) { return 1 + F_t[k == 3](k) * 2; }",
    "in_a_condition": "static const handler F_t[2] = {one, 0}; static int F(int k) { if (F_t[k == 3](k) > 1) return 4; return 5; }",
    "in_an_arm": "static const handler F_t[2] = {one, 0}; static int F(int k) { return k ? F_t[k == 3](k) : 0; }",
    "as_an_argument": "static const handler F_t[2] = {one, 0}; static int F(int k) { return two(F_t[k == 3](k)); }",
    "in_a_loop": "static const handler F_t[4] = {one, one, one}; static int F(int k) { int s = 0; for (int i = 0; i <= k; i++) s += F_t[i](i); return s; }",
    "chosen_by_a_call": "static const handler F_t[4] = {[2] = one, [1] = one}; static int F(int k) { return F_t[F_t[1](k) - (k == 3) * 5](k); }",
    "quotient": "static const handler F_t[2] = {one, one}; static int F(int k) { return F_t[6 / (k - 3) != 0](k); }",
    "overflow": "static const handler F_t[2] = {one, one}; static int F(int k) { return F_t[k * 800000000 > 0](k); }",
    "shift": "static const handler F_t[2] = {one, one}; static int F(int k) { return F_t[1 << k * 11 > 0](k); }",
    "read": "static const handler F_t[2] = {one, one}; static int F(int k) { return F_t[*read_at(k)](k); }",
    "step": "static const handler F_t[3] = {one, one}; static int F(int k) { int i = k - 1, r = F_t[i++](k); return r + i; }",
    "constant_type": "static constant F_t[2] = {one, 0}; static int F(int k) { return F_t[k == 3](k); }",
    "constant_pointer_to_a_table": "static const struct ops F_t[2] = {{one, one}, {one, 0}}; static const struct ops *const F_a = F_t; static int F(int k) { return F_a[k == 3].close(k); }",
    "table_of_pointers": "static const struct ops F_o = {one}, F_c = {0}; static const struct ops *const F_t[2] = {&F_o, &F_c}; static int F(int k) { return F_t[k == 3]->open(k); }",
    "type_of_a_pointer": "typedef const struct ops *const reader; static const struct ops F_o = {one}, F_c = {0}; static reader F_t[2] = {&F_o, &F_c}; "
    "static int F(int k) { return F_t[k == 3]->open(k); }",
    "volatile_too": "static const volatile handler F_t[2] = {one, 0}; static int F(int k) { return F_t[k == 3](k); }",
    "table_type": "static handlers F_t = {[1] = one}; static int F(int k) { return F_t[k & 3](k); }",
    "one_by_member": "static const struct ops F_t[2] = {{one, two}, {two, 0}}; static int F(int k) { int at = k == 3; return F_t[at].close(k); }",
    "one_behind_a_gap": "static const struct { int a : 3, : 0; handler first, second; } F_t[2] = {{1, one, two}, {2, 0, one}}; "
    "static int F(int k) { int at = k == 3; return F_t[at].first(k); }",
    "type_of_a_table": "static const handler F_l[2] = {one}; static __typeof__(F_l) F_t = {one, 0}; static int F(int k) { return F_t[k == 3](k); }",
    "literal": "static int F(int k) { return ((const handler[]){one, 0})[k == 3](k); }",
}
REPORTED_AS_WRITTEN = {
    "two_by_member": "static const struct ops F_t[3] = {{one, one}, {one, two}}; static int F(int k) { int at = k - 1; return F_t[at].close(k); }",
    "two_behind_a_star": "static const handler F_t[3] = {one, &two}; static int F(int k) { return (**F_t[k - 1])(k); }",
    "two_in_a_local_table": "static int F(int k) { const handler t[3] = {one, two}; int at = k - 1; return t[at](k); }",
    "two_in_rows": "static const handler F_t[3][2] = {{one, two}, {two, one}}; static int F(int k) { int at = k - 1; return F_t[at][1](k); }",
    "two_chosen_by_a_call": "static const handler F_t[3] = {one, two}; static int F_at(int k) { return k - 1; } static int F(int k) { return F_t[F_at(k)](k); }",
    "type_of_a_value": "static const handler F_h = one; static __typeof__(F_h) F_t[2] = {one, 0}; static int F(int k) { return F_t[k == 3](k); }",
    "two_functions": "static const handler F_t[4] = {[1] = one, [2] = two}; static int F(int k) { return F_t[k & 3](k); }",
    "not_constant": "static handler F_t[2] = {one, 0}; static int F(int k) { return F_t[k == 3](k); }",
    "parameter": "static int F_of(const struct ops *o, int k) { return o->close(k); } "
    "static int F(int k) { static const struct ops t[2] = {{one, one}, {one, 0}}; return F_of(&t[k == 3], k); }",
    "local_pointer": "static const struct ops F_t[2] = {{one, one}, {one, 0}}; static int F(int k) { const struct ops *o = &F_t[k == 3]; return o->close(k); }",
    "table_of_tables": "static const handler F_t[2][2] = {{one, one}, {one, 0}}; static int F(int k) { return F_t[k == 3][1](k); }",
}
OBJECT_THAT_CHANGES = (
    "static struct ops F_m = {two}; static const struct ops F_c = {one}; static const struct ops *const F_l[2] = {&F_c, &F_m};\n"
    "static int F(int k) { return F_l[k == 3]->open(k); }"
)
LEFT_AS_WRITTEN = ("two_functions", "two_by_member", "two_behind_a_star", "two_in_a_local_table", "two_in_rows", "two_chosen_by_a_call", "not_constant", "parameter")
OUTSIDE = 5
CONSTANT_INDEXES = {
    "variable": f"static const int F_at = {OUTSIDE}; static int F(int k) {{ return k == 3 ? known[F_at](k) : 1; }}",
    "remainder": f"static int F(int k) {{ return k == 3 ? known[k % 1 + {OUTSIDE}](k) : 1; }}",
    "mask": f"static int F(int k) {{ return k == 3 ? known[(k & 0) + {OUTSIDE}](k) : 1; }}",
    "number": f"static int F(int k) {{ return k == 3 ? known[{OUTSIDE}](k) : 1; }}",
    "masked_enumerator": f"enum {{ F_far = {OUTSIDE} }}; static int F(int k) {{ return k == 3 ? known[F_far & 7](k) : 1; }}",
    "far_in_front": "static const handler F_t[2] = {one, two}; static int F(int k) { return k == 3 ? F_t[-2](k) : 1; }",
    "in_front": "static int F(int k) { return k == 3 ? known[-1](k) : 1; }",
    "missing": "static int F(int k) { return k == 3 ? known[NONE](k) : 1; }",
}
UNTOUCHED = [
    "static const struct ops own = {one, two}, more[2] = {{one}, {two, two}}; static const handler first = one;\n"
    "static int f(int k) { return own.open(k) + own.close(k) + more[1].close(k) + more[0].open(k) + first(k) + known[SECOND](k) + (*known[0])(k); }\n",
    "static int (*compare)(const void *, const void *); static const char *(*shown)(int), *(*all_shown[2])(int); static const handler *next;\n"
    "static int f(int k) { const struct ops *o = k ? &(const struct ops){one} : 0; return compare(&k, o) + *shown(k) + *all_shown[k](k) + (*next)(k) + o->open(k); }\n",
    "static int f(handler h, const struct ops *o) { return one(1) + (*two)(2) + (&one)(3) + h(4) + (*h)(5) + o->open(6); }\n",
    "static handler chosen; static struct ops all[2]; static int f(int k) { return chosen(k) + all[k & 1].open(k) + (int)sizeof(chosen(k)); }\n",
]
MANY = 12
OTHERS = "".join(f"static int other{at}(int x) {{ for (int i = 0; i < 9; i++) x += i; return x; }}\n" for at in range(MANY))


@pytest.mark.usefixtures("needs_cbmc", "needs_clang")
@pytest.mark.parametrize("pointers", [PointerChecks.NONE, PointerChecks.COPIED_POINTERS])
@pytest.mark.parametrize("shapes, is_missed", [(ONE_FUNCTION, True), (REPORTED_AS_WRITTEN, False)])
def test_the_checks_of_the_expression_that_names_the_function_are_made(tmp_path, shapes, is_missed, pointers):
    built = results_of_the_build(tmp_path, TYPES, shapes, (RIGHT, WRONG))
    assert all("ERROR: AddressSanitizer" in wrong or "runtime error" in wrong for _, wrong in built.values()), built
    text = TYPES + named(shapes)
    wrong = text + one_of(f"f_{name}({WRONG});" for name in shapes)
    right = text + compared({name: results[:1] for name, results in built.items()}, (RIGHT,))
    places = {f"f_{name}" for name in shapes}
    if not pointers.are_made:
        as_written = {function.removesuffix("_of") for function, _ in failed_checks(tmp_path, HEAD + wrong)}
        assert as_written == (set() if is_missed else places)
    assert {function.removesuffix("_of").removesuffix("_at") for function, _ in failed_checks(tmp_path, converted(tmp_path, wrong, pointers))} == places
    assert failed_checks(tmp_path, converted(tmp_path, right, pointers)) == {("main", f"{name} is reached") for name in shapes}


@pytest.mark.usefixtures("needs_clang")
@pytest.mark.parametrize("name", LEFT_AS_WRITTEN)
def test_a_call_that_keeps_its_checks_is_left_as_it_is(tmp_path, name):
    assert CALLED_POINTER not in converted(tmp_path, TYPES + named({name: REPORTED_AS_WRITTEN[name]}))


@pytest.mark.usefixtures("needs_clang")
def test_an_argument_of_the_call_that_gives_a_table_is_no_entry_of_it(tmp_path):
    code = "static struct ops picked(handler open) { struct ops o = {open}; return o; }\nstatic int f(int k) { const struct ops o = picked(one); return o.open(k); }\n"
    assert CALLED_POINTER in converted(tmp_path, TYPES + code)


@pytest.mark.usefixtures("needs_cbmc", "needs_clang")
def test_an_index_that_cbmc_computes_is_checked(tmp_path):
    built = results_of_the_build(tmp_path, TYPES, CONSTANT_INDEXES, (RIGHT, WRONG))
    assert all(right == "1" and "error" in wrong + "error" * ("DEADLYSIGNAL" in wrong) for right, wrong in built.values()), built
    text = TYPES + named(CONSTANT_INDEXES) + one_of(f"f_{name}({WRONG});" for name in CONSTANT_INDEXES)
    assert {function for function, _ in failed_checks(tmp_path, converted(tmp_path, text))} == {f"f_{name}" for name in CONSTANT_INDEXES}


@pytest.mark.usefixtures("needs_clang")
def test_a_call_in_a_function_of_several_files_is_changed_whatever_this_file_shows_of_the_table(tmp_path):
    shared = "extern const handler shown[2]; inline int chosen(int k) { return shown[k](k); }\n"
    beside = converted(tmp_path / "beside", f"{TYPES}{shared}const handler shown[2] = {{one, two}};\n")
    assert CALLED_POINTER in beside.split("\n")[TYPES.count("\n") + 1]


@pytest.mark.usefixtures("needs_cbmc", "needs_clang")
def test_a_table_beside_an_object_that_changes_calls_the_function_of_the_build(tmp_path):
    shapes = {"beside": OBJECT_THAT_CHANGES}
    built = results_of_the_build(tmp_path, TYPES, shapes, (RIGHT, WRONG))
    assert built == {"beside": ["2", "23"]}
    text = TYPES + named(shapes) + compared(built, (RIGHT, WRONG))
    assert ("main", "beside") in failed_checks(tmp_path, HEAD + text)
    assert failed_checks(tmp_path, converted(tmp_path, text)) == {("main", "beside is reached")}


@pytest.mark.usefixtures("needs_cbmc", "needs_clang")
def test_functions_that_the_table_does_not_name_are_not_run(tmp_path):
    names = ", ".join(f"other{at}" for at in range(MANY))
    code = f"{TYPES}{OTHERS}static const handler all[] = {{{names}}};\n{named({'entry': ONE_FUNCTION['entry']})}"
    text = converted(tmp_path, f"{code}{one_of(['f_entry(1); all[2](1);'])}")
    (tmp_path / "model.i").write_text(text, encoding="utf-8")
    shown = run_in(tmp_path, [str(find_cbmc()), "model.i", *OPTIONS]).stdout
    assert "Unwinding loop other2.0" in shown and shown.count("Unwinding loop other") == shown.count("Unwinding loop other2.0")


@pytest.mark.usefixtures("needs_clang")
@pytest.mark.parametrize("text", UNTOUCHED)
def test_a_call_that_reads_no_constant_object_is_left_as_it_is(tmp_path, text):
    assert CALLED_POINTER not in converted(tmp_path, TYPES + text)


@pytest.mark.usefixtures("needs_cbmc", "needs_clang")
@pytest.mark.parametrize("places, failures", [("&a, &b", set()), ("&a, &a", {("f", OPEN_ORDER)})])
def test_a_call_whose_order_is_checked_reads_its_pointer_behind_the_check(tmp_path, places, failures):
    code = f"{TYPES}static const handler all[2] = {{one, one}};\nstatic int f(int *p, int *q) {{ return all[*p & 1](++*q) + 1; }}\n"
    read = with_order_checks(checked_text(tmp_path / "project", f"{HEAD}{code}int main(void) {{ int a = 1, b = 2; f({places}); return 0; }}\n", ()))
    text = whole_program(read)
    assert OPEN_ORDER in text and CALLED_POINTER in text
    assert failed_checks(tmp_path, text) == failures
