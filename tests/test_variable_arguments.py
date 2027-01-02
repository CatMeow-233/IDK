from __future__ import annotations

import pytest
from call_shapes_support import CHOICE, HEAD, OPTIONS, compared_for_any_argument, converted, failed_checks, named, results_of_the_build
from check_agreement_support import checked_text
from enum_operand_support import SOURCE
from front_end_words_support import run_in
from record_layout_support import HARNESS, SOURCE_FILE, layout_project, tally_source

from leanc.backends.cbmc import run_cbmc
from leanc.backends.cbmc.evaluation_order import open_order
from leanc.backends.cbmc.findings import HOW_TO_STAY_WITHIN_THE_LIMIT
from leanc.backends.cbmc.insertions import PointerChecks
from leanc.foundation.reasons import Reason
from leanc.foundation.status import Outcome
from leanc.pipeline.reason_codes import stage_reason_codes
from leanc.rules.argument_lists import LIST_NAMED_WITH_EFFECTS, LIST_USED_AGAIN, STARTS_BEHIND_NO_NAME, STARTS_ELSEWHERE, USED_AS_A_POINTER
from leanc.rules.inserted_checks import OTHER_ARGUMENT
from leanc.rules.variable_arguments import PASSED_IN_AN_UNKNOWN_WAY, TWO_LISTS_OF_PARAMETERS

pytestmark = pytest.mark.usefixtures("needs_cbmc", "needs_clang")

TYPES = """typedef __builtin_va_list va_list; int printf(const char *, ...);
struct vec { float x, y; }; struct one { double d; }; struct two { double d[2]; }; struct pair { int a; short b; }; struct longs { long a, b; };
struct bytes33 { char c[33]; }; struct big { double d[3]; }; struct bigl { long d[3]; }; typedef struct { long n; char c; } item; enum color { RED, GREEN };
typedef double real; typedef int fn(int, ...); static int twice(int x) { return x * 2; }
"""
PASSED = {
    "int": "-7", "unsigned": "7u", "long": "-7L", "unsigned long": "9ul", "char *": "(char *)16", "double": "2.5", "float": "2.5f", "char": "(char)'a'",
    "short": "(short)-3", "_Bool": "(_Bool)1", "enum color": "GREEN", "struct vec": "(struct vec){1, 2}", "struct one": "(struct one){3}",
    "struct two": "(struct two){{3, 4}}", "struct longs": "(struct longs){-1, 5}", "struct bytes33": '(struct bytes33){"abc"}',
    "struct big": "(struct big){{1, 2, 3}}", "struct bigl": "(struct bigl){{1, 2, 3}}", "__int128": "(__int128)-5",
}
PROMOTED = {"float": "double", "char": "int", "short": "int", "_Bool": "int"}
START, END = "va_list ap; __builtin_va_start(ap, n); ", "__builtin_va_end(ap); "
SUM = "static int F_v(int n, va_list ap) { int s = 0; while (n--) s += __builtin_va_arg(ap, int); return s; }\n"
MOST = "static int F_m(int n, va_list ap) { int s = 0; while (n--) { int k = __builtin_va_arg(ap, int); if (k > s) s = k; } return s; }\n"
POSITIVE = (
    "static int F_c(int n, va_list ap) { va_list b; __builtin_va_copy(b, ap); int s = 0; while (n--) s += __builtin_va_arg(b, int) > 0; __builtin_va_end(b); "
    "return s; }\n"
)
FIRST = "static int F_c(va_list a, int k) { va_list b; @BEFORE@__builtin_va_copy(b, a); int r = __builtin_va_arg(b, int); __builtin_va_end(b); return r * 10 + k; }\n"
CALLED = "}\nint F(int n) { return F_s(3, n, 2, 5); }"
BEGIN = f"static int F_s(int n, ...) {{ {START}"
RIGHT = {
    "floats": (
        f"static float F_s(int n, ...) {{ {START}float s = 0; for (int i = 0; i < n; i++) s += (float)__builtin_va_arg(ap, double); {END}return s / 2; }}\n"
        "int F(int n) { float a = n * 0.5f, b = 3; return (int)(F_s(2, a, b) * 100); }"
    ),
    "small_integers": (
        f"static int F_s(int n, ...) {{ {START}int s = 0; while (n--) s += __builtin_va_arg(ap, int); {END}return s; }}\n"
        "int F(int n) { char c = 'a'; short k = 3; _Bool on = n; struct { unsigned b : 3; } z = {5}; return F_s(6, c, k, on, n > 1, z.b, GREEN); }"
    ),
    "a_format": (
        "static int F_s(const char *n, ...) { va_list ap; __builtin_va_start(ap, n); int s = 0; for (; *n; n++) switch (*n) {\n"
        "case 'd': s += __builtin_va_arg(ap, int); break; case 'l': s += (int)__builtin_va_arg(ap, long); break; case 'f': s += (int)(__builtin_va_arg(ap, double) * 10); "
        "break; case 's': s += *__builtin_va_arg(ap, const char *); break;\n"
        "case 'v': { struct vec v = __builtin_va_arg(ap, struct vec); s += (int)(v.x + v.y * 2); break; } case 'p': s += __builtin_va_arg(ap, struct pair).b; break;\n"
        "case 'i': s += (int)__builtin_va_arg(ap, item).n; break; case 'c': s += __builtin_va_arg(ap, int (*)(int))(3); break; case 'r': s += (int)__builtin_va_arg(ap, real); "
        f"break; case 'e': s += __builtin_va_arg(ap, enum color); }} {END}return s; }}\n"
        "int F(int n) { struct vec v = {n, 2}; struct pair p = {1, (short)n}; item i = {n, 0}; "
        'return F_s("dlfsv", n, (long)n, n * 0.5f, "Abc", v) + F_s("picre", p, i, twice, (real)n, GREEN) + F_s("") + F_s("s", n ? "x" : "y"); }'
    ),
    "through_a_pointer": (
        f"static int F_s(int n, ...) {{ {START}int s = 0; while (n--) s += (int)__builtin_va_arg(ap, double); {END}return s; }}\n"
        "static int (*F_p)(int, ...) = F_s; static fn *F_q = F_s; int F(int n) { float f = n; return F_p(1, f) + F_q(2, f, 2.5f) + (n ? F_s : F_p)(1, f); }"
    ),
    "a_list_in_a_struct": (
        "struct F_r { va_list ap; int k; }; static int F_next(struct F_r *r) { return __builtin_va_arg(r->ap, int); }\n"
        "static int F_s(int n, ...) { struct F_r r; __builtin_va_start(r.ap, n); int s = 0; while (n--) s = s * 3 + F_next(&r); __builtin_va_end(r.ap); return s; }\n"
        "int F(int n) { return F_s(3, n, 2, n > 1); }"
    ),
    "a_pointer_to_a_list": (
        "static int F_next(va_list *p) { int k = __builtin_va_arg(*p, int); return k + (int)__builtin_va_arg(*p, double); }\n"
        f"{BEGIN}int s = F_next(&ap); s = s * 5 + F_next(&ap); {END}return s; }}\nint F(int n) {{ return F_s(2, n, 1.5f, 2, (float)n); }}"
    ),
    "handed_once": f"{SUM}{BEGIN}int r = F_v(n, ap); {END}return r; {CALLED}",
    "handed_as_a_copy": (
        f"{SUM}{MOST}{BEGIN}va_list b; __builtin_va_copy(b, ap); int r = F_v(n, ap); r = r * 10 + F_m(n, b); __builtin_va_end(b); {END}return r; {CALLED}"
    ),
    "started_again": f"{SUM}{MOST}{BEGIN}int r = F_v(n, ap); {END}__builtin_va_start(ap, n); r = r * 10 + F_m(n, ap); {END}return r; {CALLED}",
    "handed_in_two_arms": f"{SUM}{MOST}{BEGIN}int r; if (n > 2) r = F_v(n, ap); else r = F_m(n, ap); {END}return r; {CALLED}",
    "handed_in_two_cases": (
        f"{SUM}{MOST}{BEGIN}int r = 0; switch (n) {{ case 1: r = F_v(n, ap); break; case 3: r = F_m(n, ap); break; }} {END}return r; {CALLED}"
    ),
    "only_copied_there": f"{POSITIVE}{SUM}{BEGIN}int r = F_c(n, ap); r = r * 10 + F_v(n, ap); {END}return r; {CALLED}",
    "read_then_handed": f"{SUM}{BEGIN}int r = __builtin_va_arg(ap, int); r = r * 10 + F_v(n - 1, ap); {END}return r; {CALLED}",
    "copied_in_a_loop": (
        f"{SUM}{BEGIN}int r = 0; for (int i = 0; i < 2; i++) {{ va_list b; __builtin_va_copy(b, ap); r += F_v(n, b); __builtin_va_end(b); }} {END}return r; {CALLED}"
    ),
    "handed_on": f"{SUM}static int F_w(int n, va_list ap) {{ return F_v(n, ap) + 1; }}\n{BEGIN}int r = F_w(n, ap); {END}return r; {CALLED}",
    "handed_through_a_pointer": f"{SUM}static int (*F_p)(int, va_list) = F_v;\n{BEGIN}int r = F_p(n, ap); {END}return r; {CALLED}",
    "handed_from_a_struct": f"struct F_r {{ va_list ap; }};\n{SUM}{BEGIN}struct F_r r; __builtin_va_copy(r.ap, ap); int s = F_v(n, r.ap); __builtin_va_end(r.ap); {END}return s; {CALLED}",
    "read_by_address_then_handed": (
        f"{SUM}static int F_w(va_list *p) {{ return __builtin_va_arg(*p, int); }}\n{BEGIN}int r = F_w(&ap); r += F_v(n - 1, ap); {END}return r; {CALLED}"
    ),
    "started_behind_another_parameter": (
        "static int F_s(const char *text, int n, ...) { va_list ap, b; __builtin_va_start(ap, text); int k = n; __builtin_va_start(b, k); "
        f"int r = __builtin_va_arg(ap, int) * 10 + __builtin_va_arg(b, int); __builtin_va_end(b); {END}__builtin_va_start(ap, n + 0); r = r * 10 + __builtin_va_arg(ap, int); "
        f"{END}__builtin_va_start(ap, (n)); r = r * 10 + __builtin_va_arg(ap, int); {END}return r; }}\nint F(int n) {{ return F_s(\"a\", 9, n + 4, 2); }}"
    ),
    "not_read_at_all": (
        f"static int F_n(int n, va_list ap) {{ (void)ap; return n; }}\nstatic int F_m(int n, va_list ap) {{ return n; }}\n"
        f"{BEGIN}int r = F_m(n, ap); r = r * 10 + __builtin_va_arg(ap, int); r = r * 10 + F_n(n, ap); {END}return r; {CALLED}"
    ),
    "copied_behind_an_assertion": (
        "void __assert_fail(const char *, const char *, unsigned, const char *) __attribute__((noreturn));\n"
        + FIRST.replace("@BEFORE@", "(k < 9) ? (void)0 : __assert_fail(\"k\", \"f\", 1, \"g\"); ")
        + f"{BEGIN}int r = F_c(ap, 1); r = r * 10 + __builtin_va_arg(ap, int); {END}return r; {CALLED}"
    ),
    "copied_on_one_path": f"{FIRST.replace('@BEFORE@', 'if (k == 1) return 0; else ')}{BEGIN}int r = F_c(ap, 1); r += F_c(ap, 2); r = r * 10 + __builtin_va_arg(ap, int); {END}return r; {CALLED}",
    "stepped_beside_a_copy": f"{FIRST.replace('@BEFORE@', '')}{BEGIN}int r = F_c(ap, __builtin_va_arg(ap, int)); {END}return r; {CALLED}",
    "stepped_beside_a_reader": f"static int F_w(int k, va_list ap) {{ return k * 10 + __builtin_va_arg(ap, int); }}\n{BEGIN}int r = F_w(__builtin_va_arg(ap, int), ap); {END}return r; {CALLED}",
    "ended_through_a_pointer": (
        f"struct F_r {{ va_list ap; int k; }};\n{SUM}static int F_w(struct F_r *r, int n, ...) {{ __builtin_va_start(r->ap, n); int s = F_v(n, r->ap); __builtin_va_end(r->ap); return s; }}\n"
        "int F(int n) { struct F_r r; return F_w(&r, 3, n, 2, 5); }"
    ),
    "a_struct_from_a_list": (
        "struct F_r { int k; char t[4]; }; static struct F_r F_w(va_list ap) { struct F_r r = {__builtin_va_arg(ap, int), \"abc\"}; return r; }\n"
        f"static void F_x(int *r, va_list ap) {{ *r += __builtin_va_arg(ap, int); }}\n{BEGIN}va_list b; __builtin_va_copy(b, ap); int r = F_w(ap).k; F_x(&r, b); __builtin_va_end(b); {END}return r; {CALLED}"
    ),
    "compared_and_classified": (
        "static int F_s(int n, ...) { va_list ap; __builtin_va_start(ap, n); int r = __builtin_isless(__builtin_va_arg(ap, double), 1.5); "
        "r = r * 2 + __builtin_isgreater(1.0f, (float)__builtin_va_arg(ap, double)); r = r * 2 + (__builtin_isinf_sign(__builtin_va_arg(ap, double)) != 0); "
        f"r = r * 5 + __builtin_fpclassify(0, 1, 4, 3, 2, __builtin_va_arg(ap, double)); {END}return r; }}\nint F(int n) {{ return F_s(4, n * 1.0, n / 2.0f, n > 1 ? __builtin_inf() : 0.0, n * 0.5); }}"
    ),
    "two_calls_in_one_expression": f"{SUM}{BEGIN}int r = F_v(n, ap); {END}return r; }}\nint F(int n) {{ return F_s(3, n, 2, 5) - F_s(1, n); }}",
}
USED_AGAIN = {
    "handed_twice": f"{SUM}{MOST}{BEGIN}int r = F_v(n, ap); r = r * 10 + F_m(n, ap); {END}return r; {CALLED}",
    "read_after_that": f"{SUM}{BEGIN}int r = F_v(1, ap); r = r * 10 + __builtin_va_arg(ap, int); {END}return r; {CALLED}",
    "handed_in_a_loop": f"{SUM}{BEGIN}int r = 0; for (int i = 0; i < 2; i++) r += F_v(1, ap); {END}return r; {CALLED}",
    "handed_behind_a_goto": f"{SUM}{BEGIN}int r = 0, i = 0; again: r += F_v(1, ap); if (i++ < 1) goto again; {END}return r; {CALLED}",
    "copied_after_that": f"{SUM}{BEGIN}int r = F_v(1, ap); va_list b; __builtin_va_copy(b, ap); r += F_v(1, b); __builtin_va_end(b); {END}return r; {CALLED}",
    "a_parameter": f"{SUM}static int F_w(int n, va_list ap) {{ int r = F_v(n, ap); return r + F_v(n, ap); }}\n{BEGIN}int r = F_w(n, ap); {END}return r; {CALLED}",
    "a_list_in_a_struct": (
        f"struct F_r {{ va_list ap; }};\n{SUM}{BEGIN}struct F_r r; __builtin_va_copy(r.ap, ap); int s = F_v(1, r.ap); s += F_v(1, r.ap); __builtin_va_end(r.ap); {END}"
        f"return s; {CALLED}"
    ),
    "behind_a_pointer": f"{SUM}static int F_w(va_list *p) {{ return __builtin_va_arg(*p, int); }}\n{BEGIN}int r = F_v(1, ap); r += F_w(&ap); {END}return r; {CALLED}",
    "read_under_a_second_name": (
        "static int F_w(va_list a, va_list same) { va_list b; int last = __builtin_va_arg(same, int); __builtin_va_copy(b, a); int r = __builtin_va_arg(b, int); __builtin_va_end(b); "
        f"return r * 10 + last; }}\n{BEGIN}int r = F_w(ap, ap); {END}return r; {CALLED}"
    ),
    "read_through_its_address": f"{FIRST.replace('int k', 'va_list *k').replace('* 10 + k', '').replace('@BEFORE@', '(void)__builtin_va_arg(*k, int); ')}{BEGIN}int r = F_c(ap, &ap); {END}return r; {CALLED}",
    "read_at_file_scope": (
        f"static va_list F_a; static int F_next(void) {{ return __builtin_va_arg(F_a, int); }}\n{FIRST.replace('@BEFORE@', 'k += F_next(); ')}"
        f"static int F_s(int n, ...) {{ __builtin_va_start(F_a, n); int r = F_c(F_a, 1); __builtin_va_end(F_a); return r; {CALLED}"
    ),
    "copied_again_behind_a_label": (
        "static int F_w(va_list a, va_list *p) { va_list b; int i = 0, r = 0; again: __builtin_va_copy(b, a); r = r * 10 + __builtin_va_arg(b, int); __builtin_va_end(b); "
        f"r += __builtin_va_arg(*p, int); if (i++ < 1) goto again; return r; }}\n{BEGIN}int r = F_w(ap, &ap); {END}return r; {CALLED}"
    ),
    "replaced_before_the_copy": (
        f"{FIRST.replace('int k', 'va_list *k').replace('* 10 + k', '').replace('@BEFORE@', '__builtin_va_copy(k[0], k[1]); ')}"
        f"{BEGIN}va_list b[2]; __builtin_va_copy(b[0], ap); __builtin_va_copy(b[1], ap); (void)__builtin_va_arg(b[1], int); int r = F_c(b[0], b); {END}return r; {CALLED}"
    ),
    "replaced_with_its_struct": (
        f"struct F_r {{ va_list ap; }}; {FIRST.replace('int k', 'struct F_r *k').replace('* 10 + k', '').replace('@BEFORE@', '*k = k[1]; ')}"
        f"{BEGIN}struct F_r z[2]; __builtin_va_copy(z[0].ap, ap); __builtin_va_copy(z[1].ap, ap); (void)__builtin_va_arg(z[1].ap, int); int r = F_c(z[0].ap, z); {END}return r; {CALLED}"
    ),
    "replaced_while_it_is_held": (
        f"static int F_w(va_list a, va_list *p, va_list *q) {{ __builtin_va_copy(*p, *q); return __builtin_va_arg(a, int); }}\n"
        f"{BEGIN}va_list b; __builtin_va_copy(b, ap); (void)__builtin_va_arg(b, int); int r = F_w(ap, &ap, &b); __builtin_va_end(b); {END}return r; {CALLED}"
    ),
    "handed_behind_the_list_of_parameters": (
        f"static int F_w(int k, ...) {{ return k; }}\n{BEGIN}int r = F_w(1, ap); r += __builtin_va_arg(ap, int); {END}return r; {CALLED}"
    ),
}
READ_WRONGLY = {
    "float_as_float": "float s = __builtin_va_arg(ap, float); r = s > 1;} int F(int n) { return F_s(1, 1.5f); }",
    "double_as_int": "r = __builtin_va_arg(ap, int);} int F(int n) { return F_s(1, 2.5); }",
    "long_as_double": "r = __builtin_va_arg(ap, double) > 1;} int F(int n) { return F_s(1, 5L); }",
    "double_as_long": "r = __builtin_va_arg(ap, long) > 1;} int F(int n) { return F_s(1, n * 1.0); }",
    "char_as_char": "r = __builtin_va_arg(ap, char);} int F(int n) { return F_s(1, 'a'); }",
    "zero_as_a_pointer": "r = __builtin_va_arg(ap, char *) == 0;} int F(int n) { return F_s(1, 0); }",
    "behind_the_last": "while (n--) (void)__builtin_va_arg(ap, int); (void)__builtin_va_arg(ap, int);} int F(int n) { return F_s(2, 1, n); }",
    "on_one_path": "if (n) r = __builtin_va_arg(ap, long) > 0; else r = __builtin_va_arg(ap, int);} int F(int n) { return F_s(n > 2, n); }",
    "numbers_as_bits": "r = __builtin_va_arg(ap, struct longs).a > 1;} int F(int n) { return F_s(1, (struct two){{1, n}}); }",
}
PASSES_ALREADY = ("float_as_float", "double_as_int", "long_as_double", "double_as_long", "char_as_char", "numbers_as_bits")
REFUSED = {
    "int f(int n, ...) { va_list ap; __builtin_va_start(ap, n); va_list *p = &ap; int r = __builtin_va_arg(*p++, int); return r; }": (LIST_NAMED_WITH_EFFECTS, "__builtin_va_arg(*p++, int)"),
    "int g(void *); int f(int n, ...) { va_list ap; __builtin_va_start(ap, n); return g(ap); }": (USED_AS_A_POINTER, "ap"),
    "int f(va_list a, va_list b) { a = b; return __builtin_va_arg(a, int); }": (USED_AS_A_POINTER, "b"),
    "int f(va_list ap) { va_list *p = (va_list *)&ap; return __builtin_va_arg(*p, int); }": (USED_AS_A_POINTER, "&ap"),
    "int f(va_list ap) { return ap ? 1 : 0; }": (USED_AS_A_POINTER, "ap"),
    "struct mixed { double price; long n; }; int g(int, ...); int f(struct mixed m) { return g(1, m); }": (PASSED_IN_AN_UNKNOWN_WAY, "m"),
    "struct mixed { double price; long n; }; long f(va_list ap) { return __builtin_va_arg(ap, struct mixed).n; }": (
        PASSED_IN_AN_UNKNOWN_WAY, "__builtin_va_arg(ap, struct mixed)",
    ),
    "struct { int a; } s; int g(int, ...); int f(void) { return g(1, s); }": (PASSED_IN_AN_UNKNOWN_WAY, "s"),
    "int f(int n, ...) { va_list ap; { int n = 3; __builtin_va_start(ap, n); } return __builtin_va_arg(ap, int); }": (STARTS_ELSEWHERE, "__builtin_va_start(ap, n)"),
    "int f(int n, int, ...) { va_list ap; __builtin_va_start(ap, n); return __builtin_va_arg(ap, int); }": (STARTS_BEHIND_NO_NAME, "__builtin_va_start(ap, n)"),
    **{f"int g(int, ...); int h(int); int f(int n) {{ typedef int fn(int, ...); {{ typedef {other}; {used} }} fn *p = g; return p(1, n, 0.5); }}": (TWO_LISTS_OF_PARAMETERS, "fn")
       for other, used in (("int fn(int)", "fn *q = h; n = q(n);"), ("int fn(int, int, ...)", "fn *q = 0; (void)q;"))},
}
LISTED = "typedef __builtin_va_list va_list; int kept;\n"
NEXT = "static int next(va_list ap) { return __builtin_va_arg(ap, int); }\n"
COUNTED = f"static int sum(int n, ...) {{ {START}int s = 0; while (n--) s += next(ap); {END}return s; }}\n"
KEEPING = f"static int keep(int n, ...) {{ {START}int s = __builtin_va_arg(ap, int); {END}kept += s; return s; }}\n"
STORING = f"static int store(int n, ...) {{ {START}int *p = __builtin_va_arg(ap, int *); {END}*p += n; return *p; }}\n"
ORDERS = {
    "int f(int a) { return sum(3, a, 1, 2) - sum(2, a, 1); }": None,
    "int f(int n, ...) { va_list ap, b; __builtin_va_start(ap, n); __builtin_va_copy(b, ap); return next(ap) - __builtin_va_arg(b, int); }": None,
    "int f(int a) { return keep(1, a) + keep(1, a); }": "kept", "int f(int a) { return keep(1, a) + kept; }": "kept",
    "int f(int a) { return store(1, &a) + a; }": "a",
    "int f(int n, ...) { va_list ap; __builtin_va_start(ap, n); return next(ap) - next(ap); }": "ap",
    "int f(int n, ...) { va_list ap; __builtin_va_start(ap, n); return __builtin_va_arg(ap, int) - __builtin_va_arg(ap, int); }": "ap",
    "int f(va_list ap) { return next(ap) * 2 + __builtin_va_arg(ap, int); }": "ap",
}


def _of_any_number(name, code):
    return f"{TYPES}{named({name: code})}{CHOICE}int main(void) {{ int n = nondet_int(); if (n < 0 || n > 3) return 0; f_{name}(n); return 0; }}\n"


def test_every_argument_is_read_as_what_it_was_passed_as_or_reported(tmp_path):
    pairs = [(passed, read) for passed in PASSED for read in PASSED]
    functions = "".join(
        f"static int read_{at}(int n, ...) {{ {START}{read} got = __builtin_va_arg(ap, {read}); {END}{PROMOTED.get(passed, passed)} given = {PASSED[passed]}; int same = 1; "
        f"for (unsigned i = 0; i < sizeof got && i < sizeof given; i++) same &= ((unsigned char *)&got)[i] == ((unsigned char *)&given)[i]; return same; }}\n"
        for at, (passed, read) in enumerate(pairs)
    )
    calls = " ".join(f"if (nondet_int()) read_{at}(1, {PASSED[passed]});" for at, (passed, _) in enumerate(pairs))
    text = converted(tmp_path, f"{TYPES}{functions}{CHOICE}int main(void) {{ {calls} return 0; }}\n")
    failed = failed_checks(tmp_path, text, "--bounds-check", "--pointer-check", "--unwind", "34", "--object-bits", "12")
    reported = {int(function.removeprefix("read_")) for function, why in failed if why == OTHER_ARGUMENT}
    assert {int(function.removeprefix("read_")) for function, _ in failed} == reported
    accepted = [at for at in range(len(pairs)) if at not in reported]
    assert {passed for passed, read in map(pairs.__getitem__, accepted) if PROMOTED.get(passed, passed) == read} == set(PASSED)
    assert not {read for _, read in map(pairs.__getitem__, accepted)} & PROMOTED.keys()
    printed = " ".join(f'printf("%d ", read_{at}(1, {PASSED[pairs[at][0]]}));' for at in accepted)
    chosen = [line for at, line in enumerate(functions.splitlines()) if at in accepted]
    (tmp_path / "native.c").write_text("\n".join([TYPES, *chosen, f"int main(void) {{ {printed} return 0; }}\n"]), encoding="utf-8")
    for compiler, level in (("clang", "-O0"), ("clang", "-O2"), ("gcc", "-O0"), ("gcc", "-O2")):
        assert run_in(tmp_path, [compiler, "-w", level, "-o", "native", "native.c"]).returncode == 0
        assert run_in(tmp_path, ["./native"]).stdout.split() == ["1"] * len(accepted)


@pytest.mark.parametrize("pointers", [PointerChecks.NONE, PointerChecks.COPIED_POINTERS])
def test_right_functions_give_the_value_of_the_build(tmp_path, pointers):
    values = results_of_the_build(tmp_path, TYPES, RIGHT, range(4))
    text = converted(tmp_path, f"{TYPES}{named(RIGHT)}{compared_for_any_argument(values, 1)}", pointers)
    assert failed_checks(tmp_path, text, *OPTIONS, "--object-bits", "12") == {("main", f"{name} is reached") for name in RIGHT}


def test_cbmc_itself_refutes_promoted_arguments(tmp_path):
    for name in ("floats", "small_integers"):
        failed = {why for _, why in failed_checks(tmp_path, HEAD + _of_any_number(name, RIGHT[name]))}
        assert any(why.startswith("dereference failure: pointer outside object bounds") for why in failed)


def test_cbmc_itself_starts_behind_the_parameter_that_is_named(tmp_path):
    shapes = {"start": f"static int F_s(int m, int n, ...) {{ va_list ap; __builtin_va_start(ap, m); int r = __builtin_va_arg(ap, int); {END}return r; }}\nint F(int n) {{ return F_s(2, 7, n); }}"}
    values = results_of_the_build(tmp_path, TYPES, shapes, range(4))
    program = f"{TYPES}{named(shapes)}{compared_for_any_argument(values, 1)}"
    assert failed_checks(tmp_path, HEAD + program) == {("main", "start")}
    assert failed_checks(tmp_path, converted(tmp_path, program)) == {("main", "start is reached")}


@pytest.mark.parametrize("name", USED_AGAIN)
def test_a_list_that_is_used_again_is_a_limit_and_no_counterexample(tmp_path, name):
    program = _of_any_number(name, USED_AGAIN[name])
    assert failed_checks(tmp_path, HEAD + program) == set()
    assert {why for _, why in failed_checks(tmp_path, converted(tmp_path, program))} == {LIST_USED_AGAIN}


@pytest.mark.parametrize("name", READ_WRONGLY)
def test_an_argument_of_another_type_is_reported(tmp_path, name):
    program = _of_any_number(name, f"static int F_s(int n, ...) {{ int r = 0; {START}" + READ_WRONGLY[name].replace("}", f" {END}return r; }}", 1))
    assert (failed_checks(tmp_path, HEAD + program) == set()) == (name in PASSES_ALREADY)
    assert OTHER_ARGUMENT in {why for _, why in failed_checks(tmp_path, converted(tmp_path, program))}


@pytest.mark.parametrize("code", REFUSED)
def test_what_lean_c_cannot_check_is_refused_with_a_way_out(tmp_path, code):
    why, shown = REFUSED[code]
    problem = checked_text(tmp_path, f"{HEAD}typedef __builtin_va_list va_list;\n{code}\n", ()).text
    assert problem.outcome is Outcome.INCONCLUSIVE and f"{SOURCE}:2: {why.format(code=shown, name=shown if why == TWO_LISTS_OF_PARAMETERS else 'n')}" in problem.summary


@pytest.mark.parametrize("code", ORDERS)
def test_only_a_step_of_a_shared_list_has_an_open_order(tmp_path, code):
    order = open_order([checked_text(tmp_path, f"{HEAD}{LISTED}{NEXT}{COUNTED}{KEEPING}{STORING}{code}\n", ()).tree])
    clashes = [place.clash for place in order.places]
    assert not order.checks_in(SOURCE) and (clashes == [] if ORDERS[code] is None else ORDERS[code] in clashes[0]), clashes


@pytest.mark.usefixtures("needs_layout_tools")
def test_the_gate_passes_the_right_function_and_names_the_way_out_of_the_wrong_ones(tmp_path):
    helper = (
        "#include <stdarg.h>\nstatic float w_first(int n, ...)\n{\n    va_list list;\n    va_start(list, n);\n    float first = (float)va_arg(list, double);\n"
        "    va_end(list);\n    return first;\n}\n"
        "static int w_all(int n, va_list list)\n{\n    int all = 0;\n    while (n-- > 0)\n        all += va_arg(list, int);\n    return all;\n}\n"
        "static int w_both(int n, ...)\n{\n    va_list list;\n    va_start(list, n);\n    int all = w_all(n, list);\n    @AGAIN@\n    va_end(list);\n    return all;\n}\n"
    ).replace("@AGAIN@", "(void)all;")
    source = tally_source(helper, "0").replace("    return total;", "    return total + (w_first(1, (float)count) > 4.0f) + (w_both(2, 1, (char)count) > 5) * 1u;")
    assert run_cbmc(layout_project(tmp_path / "right", source=source, harness=HARNESS)).outcome is Outcome.PASS
    wrong = run_cbmc(layout_project(tmp_path / "wrong", source=source.replace("(float)va_arg(list, double)", "va_arg(list, float)"), harness=HARNESS))
    [failure] = [failure for failure in wrong.failures if failure.description == OTHER_ARGUMENT]
    assert failure.location.file == SOURCE_FILE and "write (float)va_arg(ap, double)" in failure.explanation
    again = run_cbmc(layout_project(tmp_path / "again", source=source.replace("(void)all;", "all += w_all(0, list);"), harness=HARNESS))
    assert again.failures == [] and [code.code for code in stage_reason_codes(again)] == [Reason.GATE_INCONCLUSIVE]
    assert again.outcome is Outcome.INCONCLUSIVE and f"{LIST_USED_AGAIN}; {HOW_TO_STAY_WITHIN_THE_LIMIT[LIST_USED_AGAIN]}" in again.summary
