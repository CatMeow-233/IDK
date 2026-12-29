from __future__ import annotations

import pytest
from call_shapes_support import CHOICE, HEAD, compared_for_any_argument, converted, failed_checks, named, results_of_the_build
from check_agreement_support import checked_text
from front_end_words_support import run_in
from inductive_build_support import RETURN_ONLY, SCANNED, scanned_inductively
from record_layout_support import HARNESS, PLAIN_HEADER, layout_project, tally_source

from leanc.backends.cbmc import run_cbmc
from leanc.backends.cbmc.operand_conversions import MEANING_CHANGED
from leanc.foundation.status import Outcome
from leanc.rules.inserted_checks import OUTSIDE_THE_NAMED_ARRAY
from leanc.toolchain.tools import find_cbmc

pytestmark = pytest.mark.usefixtures("needs_cbmc", "needs_clang")

TYPES = """struct point { int x, y; }; struct line { struct point a, b; }; typedef struct point pt; union u { int i; float f; }; struct vec { float x, y; };
struct entry { const char *name; union u value; int marks[2]; }; enum kind { NONE, SOME };
static char name[6] = "hello"; static char rows[2][3] = {"ab", "cd"}; struct holder { char text[4]; int k; } held = {"abc", 1};
"""
NULL_ARMS = {
    "either_arm": "int F(int n) { const char *p = n ? \"text\" : 0, *q = n > 1 ? 0 : name; return (p ? p[n & 1] : 1) * 1000 + (q ? q[1] : 2); }",
    "every_zero": (
        "int F(int n) { const char *p = n ? rows[1] : 0L, *q = n > 1 ? \"x\" : '\\0', *r = n ? \"y\" : (NONE), *s = n ? held.text : (1 - 1), *t = n ? \"z\" : 0u; "
        "return (p ? *p : 1) + (q ? *q : 2) * 3 + (r ? *r : 3) * 5 + (s ? *s : 4) * 7 + (t ? *t : 5) * 11; }"
    ),
    "nested": "int F(int n) { const char *p = n ? n > 1 ? n > 2 ? \"a\" : 0 : \"b\" : 0; return p ? *p : 7; }",
    "compared": "int F(int n) { return ((n ? \"z\" : 0) != 0) + ((n > 1 ? 0 : name) == name) * 2 + !(n ? 0 : rows[0]) * 4; }",
    "handed_over": "static int F_l(const char *p) { return p ? *p : -1; }\nint F(int n) { return F_l(n ? \"q\" : 0) + F_l(n > 2 ? (char[]){\"r\"} : 0); }",
    "without_a_middle": "int F(int n) { const char *p = name ?: 0, *q = (n ? \"s\" : 0) ?: \"t\"; return *p + *q * 2; }",
    "static": (
        "static const char *F_p = SOME ? \"plus\" : 0, *F_t[2] = {NONE ? \"a\" : 0, SOME ? \"b\" : NONE}; "
        "int F(int n) { static const char *const k[2] = {1 ? \"k\" : 0, 0 ? \"m\" : 0}; return F_p[n] + (F_t[n & 1] ? *F_t[n & 1] : 7) + (k[n & 1] ? 1 : 2); }"
    ),
}
LITERALS = {
    "a_struct": "int F(int n) { static struct point p = (struct point){10, 20}, q = ((pt){.y = 3}); p.x += n; return p.x * 10 + p.y + q.x + q.y; }",
    "nested": (
        "int F(int n) { static struct line l = {.b = (struct point){1, 2}}; "
        "static struct point t[] = {(struct point){1, 2}, {3, 4}, [3] = ((struct point){5, 6})}; static struct line m = (struct line){(struct point){7, 8}, (pt){9, 1}}; "
        "return t[n].x * 100 + t[n].y * 10 + l.b.y + l.a.x + m.a.y * 1000 + m.b.x; }"
    ),
    "an_array": "static int F_t[] = (int[]){3, 4, 5, 6}; int F(int n) { static int v[] = (int[]){4, 5, 6, 7}; static char s[] = (char[]){\"abc\"}; return v[n] + s[n] * 10 + F_t[n] + (int)sizeof s; }",
    "a_number": "int F(int n) { static const double k = (const double){2.5}; static int i = (int){7}; return (int)(k * 2) + i * n; }",
    "a_union": "int F(int n) { static union u w = (union u){.f = 1.0f}, z[2] = {(union u){3}, {.f = 2}}; return (w.i >> 20) + (z[n & 1].i >> 20) + z[0].i; }",
    "with_other_forms": (
        "int F(int n) { static struct vec z = (struct vec){(float){1.5f}, __builtin_inff()}; "
        "static struct entry e[2] = {(struct entry){1 ? \"one\" : 0, {.f = 2}, {3, 4}}, {0 ? \"two\" : 0, (union u){5}, {6}}}; "
        "return (z.y > 1e30f) + (int)(z.x * 2) + (e[n & 1].name ? *e[0].name : 9) + e[n & 1].marks[n >> 1] * 10; }"
    ),
    "without_braces_of_its_own": (
        "int F(int n) { static struct line l = {(struct point){1, 2}, 3, 4}, m = {6, 7, (struct point){8, 9}}; "
        "return l.a.x * 7 + l.a.y * 11 + l.b.x * 13 + l.b.y * 17 + m.a.x + m.a.y * 2 + m.b.x * 3 + m.b.y * 4 + n; }"
    ),
    "behind_a_designator": (
        "int F(int n) { static struct entry m = {.value = (union u){.f = 3}, .name = \"xy\", .marks[1] = 4}, w[3] = {[1] = (struct entry){\"q\", {7}, {1, 2}}}; "
        "return (m.value.i >> 20) + m.name[n & 1] + m.marks[1] * 100 + m.marks[0] + w[1].value.i * 1000 + w[1].marks[n & 1] + w[0].marks[1] + (w[2].name ? 5 : 6); }"
    ),
    "a_pointer": "static int *F_p = (int[]){1, 2, 3, 4}; int F(int n) { struct point p = (struct point){n, 2}; return F_p[n] + p.x; }",
}
WIDE = """typedef unsigned long size_t; char *strcpy(char *, const char *); struct point { int x, y; }; struct row { char kind; int at[3]; };
static int spare[4] = {5, 6, 7, 8}; static struct point corners[3] = {{1, 2}, {3, 4}, {5, 6}}; static int used;
static int take(const int *p, int at) { return p ? p[at] : -1; } static int next(int n) { used++; return n; }
"""
LOCALS = (
    "int a[4] = {1, 2 + n, 7, 9}, m[2][3] = {{1, 2, 3}, {4, 5, n}}, (*w)[3] = m, (*open)[] = (int (*)[])m, *q = a; struct row r = {1, {2, 3, n}}, *s = &r; "
    "unsigned u[4] = {9, 8}, *v = u; char c[8] = \"abcdefg\", *t = c; short h[4] = {1, 2, 3}; void *any = c; (void)q; (void)w; (void)open; (void)s; (void)v; (void)t; (void)any; "
)
ZEROS = {"number": "0", "null": "(void *)0"}
ARRAYS = {
    "variable": "a", "file_scope": "spare", "member": "r.at", "pointed_member": "s->at", "row_of_a_table": "m[1]", "pointed_row": "*w", "in_parentheses": "(a)",
    "behind_a_comma": "(next(n), a)", "extension": "__extension__ (a)", "literal": "(int[]){n, 2, 3}", "selected": "__builtin_choose_expr(1, a, q)", "one_of_two": "(n > 1 ? a : spare)",
    "or_nothing": "(n > 0 ? a : 0)", "without_a_middle": "(q ?: a)",
}
STEPPED = {
    **{f"{zero}_{name}": (
        f"int F(int n) {{ {LOCALS}return n ? *((n > 0 ? {array} : {ZEROS[zero]}) + 1) * 100 + (n < 1 ? {ZEROS[zero]} : {array})[2] * 10 + take((n > 0 ? {array} : {ZEROS[zero]}) + n - 1, 0) "
        f"+ (int)sizeof *(n ? {array} : {ZEROS[zero]}) : 7; }}"
    ) for zero in ZEROS for name, array in ARRAYS.items()},
    **{f"{zero}_{name}": f"int F(int n) {{ {LOCALS}return n ? {code.replace('NONE', ZEROS[zero])} : 7; }}" for zero in ZEROS for name, code in {
        "structs": "((n > 0 ? corners : NONE) + 1)->x * 10 + (n > 0 ? corners : NONE)[2].y",
        "rows": "(*((n > 0 ? m : NONE) + 1))[2] * 10 + (int)sizeof *(n ? m : NONE)",
        "without_a_middle": "*((a ?: NONE) + 1) + ((n > 1 ? spare : NONE) ?: a)[2] * 100",
        "kept_in_a_variable": "({ const int *end = (n > 0 ? spare : NONE) + 3; end[-1] + (int)(end - spare); })",
    }.items()},
    "of_a_type_without_a_name": (
        "static struct { int x; char y; } F_u[3] = {{1, 2}, {3, 4}, {5, 6}}; "
        "int F(int n) { return n ? ((n > 0 ? F_u : 0) + 1)->x * 10 + (n > 0 ? F_u : (void *)0)[n - 1].y : 7; }"
    ),
    "in_static_objects": (
        "enum { NO, YES }; static const int *const F_p = YES ? spare : (void *)0, *F_t[2] = {NO ? spare : 0, 1 ? (int[]){4, 5} : 0};\n"
        "int F(int n) { static const int *k = 1 ? spare : 0; static const char *s = 1 ? \"abcde\" : (void *)0; return F_p[n] + (F_t[n & 1] ? F_t[n & 1][1] : 1) * 10 + *(k + 1) + s[n]; }"
    ),
}
MIXED = {
    f"arms_{at}": f"int F(int n) {{ {LOCALS}return n ? (int)((char *)((n > 0 ? {one} : {other}) + 1) - (char *)(n > 0 ? {one} : {other})) * 100 + (int)sizeof *(n ? {one} : {other}) : 7; }}"
    for at, (one, other) in enumerate((
        ("c", "q"), ("a", "c"), ("a", "u"), ("a", "v"), ("u", "q"), ("a", "t"), ("a", "any"), ("q", "t"), ("h", "a"), ("m", "a"), ("w", "open"), ("open", "m"), ('"abcd"', "a"),
        ("q", "(void *)(char *)0"), ("a", "(void *)(char *)0"), ("q", "(const void *)0"), ("m[0]", "(char *)0"),
    ))
}
SELECTED = {
    "a_size_behind_a_comma": f"int F(int n) {{ {LOCALS}return (int)sizeof(n, a) + (int)sizeof(next(n), r.at) * 100; }}",
    "a_step_from_a_selected_array": f"int F(int n) {{ {LOCALS}const char *x = __builtin_choose_expr(1, \"abc\", 0); return *(__builtin_choose_expr(0, q, spare) + 1) + x[n]; }}",
}
FIELDS = ["int : 0", "signed char : 0", "char : 0", "short : 0", "const int : 0", "signed : 0", "enum kind : 0", "enum kind : 3", "unsigned : 0", "int : 3", "short : 2"]


def _values(directory, shapes, *, as_written=False):
    values = results_of_the_build(directory, TYPES, shapes, range(4))
    program = f"{TYPES}{named(shapes)}{compared_for_any_argument(values, 1)}"
    return failed_checks(directory, HEAD + program if as_written else converted(directory, program))


@pytest.mark.parametrize("shapes", [NULL_ARMS, LITERALS], ids=["null arms", "static literals"])
def test_every_form_has_the_value_of_the_build(tmp_path, shapes):
    assert _values(tmp_path, shapes) == {("main", f"{name} is reached") for name in shapes}


@pytest.mark.parametrize("shapes, why", [
    *(({name: code}, "operator .: not defined for types") for name, code in NULL_ARMS.items()),
    *(({name: code}, "expected constant expression|cannot be initialized") for name, code in LITERALS.items() if name != "a_pointer"),
], ids=lambda found: next(iter(found)) if isinstance(found, dict) else "")
def test_cbmc_itself_stops_at_every_form(tmp_path, shapes, why):
    with pytest.raises(AssertionError, match=why):
        _values(tmp_path, shapes, as_written=True)


@pytest.mark.parametrize("shapes", [STEPPED, MIXED, SELECTED], ids=["beside a null pointer", "two types", "a comma or a selection"])
def test_an_array_that_becomes_a_pointer_keeps_the_size_of_its_elements(tmp_path, shapes):
    values = results_of_the_build(tmp_path, WIDE, shapes, range(4))
    program = f"{WIDE}{named(shapes)}{compared_for_any_argument(values, 1)}"
    assert {found for found in failed_checks(tmp_path, converted(tmp_path, program)) if found[0] == "main"} == {("main", f"{name} is reached") for name in shapes}


@pytest.mark.parametrize("code", [
    "take((n ? a : (void *)0) + 1, 0)", "(int)sizeof *(n ? a : (void *)0)", "*(int *)((a ?: (void *)0) + 1)", "take(__builtin_choose_expr(1, a, q) + 1, 0)", "(int)sizeof(n, a)",
    *(f"(int)((char *)((n ? {one} : {other}) + 1) - (char *){one})" for one, other in (("c", "q"), ("a", "v"), ("w", "open"), ("q", "(void *)(char *)0"), ("q", "(const void *)0"))),
])
def test_cbmc_itself_counts_in_elements_of_another_size(tmp_path, code):
    shapes = {"shape": f"int F(int n) {{ {LOCALS}return n ? {code} : 7; }}"}
    values = results_of_the_build(tmp_path, WIDE, shapes, range(4))
    program = f"{WIDE}{named(shapes)}{compared_for_any_argument(values, 1)}"
    assert ("main", "shape") in failed_checks(tmp_path, HEAD + program)
    assert ("main", "shape") not in failed_checks(tmp_path, converted(tmp_path, program))


@pytest.mark.parametrize("arm", ["s->text", "(n++, s->text)", "__builtin_choose_expr(1, s->text, 0)"])
@pytest.mark.parametrize("zero", ZEROS.values())
def test_the_other_checks_still_see_the_array(tmp_path, arm, zero):
    program = (
        f"{WIDE}struct names {{ char text[4], other[8]; }};\nstatic int f(struct names *s, int n) {{ strcpy(n > 0 ? {arm} : {zero}, \"abcdef\"); return s->other[0]; }}\n"
        f"{CHOICE}int main(void) {{ struct names s = {{0}}; int n = nondet_int(); return n > 0 && n < 4 ? f(&s, n) : 0; }}\n"
    )
    assert OUTSIDE_THE_NAMED_ARRAY in {why for _, why in failed_checks(tmp_path, converted(tmp_path, program))}


@pytest.mark.parametrize("code", [
    "const char *f(int n, const char *p) { return n ? p : 0; }", "const char *f(int n, const char *p) { return n ? p : (void *)0; }", "const char *f(int n) { return n ? \"a\" : \"bc\"; }",
    "const char *f(int n, const char *p) { return n ? p : name; }", "int f(int n) { return n ? name[1] : 0; }",
    "struct point p = (struct point){1, 2}, *q = &(struct point){3, 4}; int *r = (int[]){5};",
])
def test_what_cbmc_reads_right_stays_as_it_is(tmp_path, code):
    text = checked_text(tmp_path, f"{HEAD}{TYPES}{code}\n", ()).text
    assert ("&*" in text, "((void *)(" in text, "/* " in text) == (False, False, code.startswith("struct point p"))


def test_the_size_of_a_selected_array_is_refused(tmp_path):
    problem = checked_text(tmp_path, f"{HEAD}int f(int *q) {{ int a[4]; return sizeof(__builtin_choose_expr(1, a, q)); }}\n", ()).text
    assert problem.outcome is Outcome.ERROR and MEANING_CHANGED in problem.summary


@pytest.mark.parametrize("field", FIELDS)
def test_an_unnamed_bit_field_keeps_its_place_and_lets_cbmc_print_the_struct(tmp_path, field):
    record = f"struct words {{ unsigned a : 3; {field}; unsigned b : 4; unsigned char c; }};\n"
    shape = {
        "parts": "int F(int n) { struct words w = {5, 9, 77}; static struct words s = {1, 2, 3}; w.b = w.b + n; unsigned char *q = (unsigned char *)&w; "
        "return s.b * 3 + w.a * 100 + w.b * 1000 + (int)sizeof w + q[0] + q[sizeof w - 1] + q[sizeof w / 2]; }"
    }
    values = results_of_the_build(tmp_path, TYPES + record, shape, range(4))
    program = f"{TYPES}{record}{named(shape)}{compared_for_any_argument(values, 1)}"
    assert failed_checks(tmp_path, converted(tmp_path / "text", program)) == {("main", "parts is reached")}
    shown = run_in(tmp_path, [str(find_cbmc()), "model.i", "--show-symbol-table", "--json-ui"])
    assert shown.returncode == 0 and "__CPROVER_initialize" in shown.stdout


@pytest.mark.parametrize("field, why", [("int : 0", "width >= 1"), ("enum kind : 3", "syntax error")])
def test_cbmc_itself_cannot_read_such_a_struct(tmp_path, field, why):
    (tmp_path / "raw.i").write_text(f"{TYPES}struct s {{ int a : 3; {field}; int b : 4; }} x = {{1, 2}};\nint main(void) {{ return x.a; }}\n", encoding="utf-8")
    shown = run_in(tmp_path, [str(find_cbmc()), "raw.i", "--show-symbol-table", "--json-ui"])
    assert shown.returncode != 0 and why in shown.stdout + shown.stderr


@pytest.mark.parametrize("record", ["struct s { int a : 3, : 0, b : 4; };", "struct s { _Bool a : 1; _Bool : 0; int : 4; };"])
def test_a_shared_declaration_and_other_widths_stay_as_they_are(tmp_path, record):
    assert checked_text(tmp_path, f"{HEAD}{record}\n", ()).text == f"{HEAD}{record}\n"


@pytest.mark.usefixtures("needs_layout_tools")
def test_a_struct_that_cbmc_lays_out_otherwise_does_not_pass(tmp_path):
    for field, outcome in (("signed char : 0", Outcome.PASS), ("int : 0", Outcome.ERROR), ("unsigned : 0", Outcome.ERROR)):
        helper = f"struct w_bits {{ char a : 3; {field}; char b : 4; }};\nstatic int w_b(void)\n{{\n    struct w_bits bits = {{1, 3}};\n    return bits.b;\n}}"
        source = tally_source(helper, "0").replace("    return total;", "    return total + (w_b() != 3);")
        assert run_cbmc(layout_project(tmp_path / field.replace(" ", "_"), source=source, harness=HARNESS)).outcome is outcome


@pytest.mark.usefixtures("needs_layout_tools")
def test_the_gate_reads_the_forms_together(tmp_path):
    header = PLAIN_HEADER.replace("#endif\n", "struct w_state { int mode : 3; int : 0; int level : 5; };\n#endif\n")
    helper = (
        "static const char *w_text(size_t count)\n{\n    return count > 2 ? \"many\" : 0;\n}\n"
        "static int w_level(size_t count)\n{\n    static struct w_state state = (struct w_state){1, 7};\n    state.level = count > 9 ? 0 : state.level;\n    return state.level + state.mode;\n}\n"
    )
    source = tally_source(helper, "0").replace("    return total;", "    return total + (w_text(count) && w_text(count)[0] != 'm') + (w_level(count) != @LEVEL@);")
    for level, outcome in ((8, Outcome.PASS), (9, Outcome.FAIL)):
        harness = HARNESS.replace("total <= 4u * 255u", "total != 1021u || count < 4")
        ctx = layout_project(tmp_path / str(level), source=source.replace("@LEVEL@", str(level)), header=header, harness=harness)
        assert run_cbmc(ctx).outcome is outcome


@pytest.mark.usefixtures("needs_toolchain")
def test_the_inductive_gate_reads_the_forms_and_the_macros_of_math_h(tmp_path):
    first_line = (
        "struct low { int part : 4; int : 0; double level; const char *name; }; "
        "static const struct low start = (struct low){1, __builtin_inff(), 1 ? \"low\" : 0}; "
        "static int is_low(double x) { double most = __builtin_huge_val(); return __builtin_isless(x, most) && __builtin_isfinite(x); }\n"
    )
    loop = "        if (a[i] < x) {\n            c++;\n        }\n"
    marked = "        c += a[i] < x && @WHEN@;\n"
    for name, when, outcome in (("right", "is_low(a[i])", Outcome.PASS), ("wrong", "a[i] / (int)start.level", Outcome.INCONCLUSIVE)):
        source = first_line + SCANNED.replace(loop, marked.replace("@WHEN@", when)).replace("    return c;", "    return c + (c && !start.name) - (start.level != __builtin_inff());")
        _, result = scanned_inductively(tmp_path / name, source, RETURN_ONLY)
        assert result.outcome is outcome, result.summary
