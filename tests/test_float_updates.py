from __future__ import annotations

import itertools
import re

import pytest
from check_agreement_support import RANGES, checked_text, whole_program
from enum_operand_support import SOURCE, is_refused_at
from front_end_words_support import run_in
from value_forms_support import converted_program, model_program, native_values, wrong_forms

from leanc.rules.float_conversions import OUTSIDE
from leanc.rules.inserted_checks import BEYOND_THE_BIT_FIELD, OUT_OF_RANGE
from leanc.toolchain.tools import find_cbmc

pytestmark = pytest.mark.usefixtures("needs_cbmc", "needs_clang")

BIT_FIELDS = {
    "_Bool": (1,), "char": (3, 8), "signed char": (5, 8), "unsigned char": (4, 8), "short": (5, 16), "unsigned short": (5, 16), "int": (5, 31, 32),
    "unsigned": (4, 31, 32), "long": (5, 40, 64), "unsigned long": (4, 33, 64),
}
ENUMS = """enum mode { OFF, ON, HIGH = 12 }; enum side { BELOW = -4, MIDDLE, ABOVE = 3 }; typedef enum { NO, YES } answer;
enum __attribute__((packed)) tiny { NONE, SOME = 200 }; enum __attribute__((packed)) small { LESS = -100, MORE = 100 };
"""
ENUM_FIELDS = {"mode": "enum mode mode : 4", "side": "enum side side : 3", "answer": "answer answer : 2", "tiny": "enum tiny tiny : 8", "small": "enum small small : 7", "wide": "enum mode wide : 32"}
INPUTS = [(0, 0.5), (1, 2.75), (3, 1.0), (5, 3.5), (2, 0.25), (7, 2.0)]


def _name(kind: str, width: int) -> str:
    return f"{kind.replace(' ', '_').strip('_')}_{width}"


FIELDS = {_name(kind, width): (kind, width) for kind, widths in BIT_FIELDS.items() for width in widths}
RECORD = "".join(f"{kind} {name} : {width}; " for name, (kind, width) in FIELDS.items())
DECLARATIONS = f"{ENUMS}struct fields {{ {RECORD}{'; '.join(ENUM_FIELDS.values())}; }};\n"
SMALL = "i & 3"


def _values_of_bit_fields() -> list[str]:
    forms = []
    for name in FIELDS:
        forms += [
            f"struct fields s = {{.{name} = d}}; return s.{name};", f"struct fields s; s.{name} = d; return s.{name};",
            f"return ((struct fields){{.{name} = d + 0.25}}).{name} * 2.0;", f"struct {{ int before; struct fields in; }} s = {{1, {{.{name} = 1.5f}}}}; return s.in.{name};",
        ]
    return forms


def _bit_fields_as_floating_values() -> list[str]:
    forms = []
    for name in (*(field for field, (kind, width) in FIELDS.items() if kind == "_Bool" or width in (4, 8, 40)), *ENUM_FIELDS):
        value = SMALL if FIELDS.get(name, ("", 0))[1] != 1 else "i & 1"
        start = f"struct fields s = {{0}}, *p = &s; s.{name} = {value}; float f = d;"
        forms += [
            f"{start} double r = s.{name}; return r;", f"{start} return p->{name} * 0.5f;", f"{start} f += s.{name}; f -= 2 * p->{name}; return f;",
            f"{start} double r[2] = {{d, s.{name}}}; return r[1];", f"{start} return (0.5 < s.{name}) + 2 * (p->{name} == 1.0) + 4 * (s.{name} >= f);",
            f"{start} return (i > 2 ? s.{name} : 0.25) + (float)(i > 1 ? s.{name} : p->{name});", f"{start} return -(double)(0, s.{name});",
        ]
    return forms


def _updates_in_place() -> list[str]:
    forms, updates = [], itertools.cycle((("+", "float"), ("*", "float"), ("+", "double")))
    for name, (kind, _) in FIELDS.items():
        if kind != "_Bool":
            forms += [f"struct fields s = {{0}}, *p = &s; s.{name} = {SMALL}; p->{name} {sign}= ({number})(d / 4); return s.{name};" for sign, number in itertools.islice(updates, 1)]
            forms.append(f"struct fields s = {{0}}; s.{name} = 3; double r = (s.{name} -= d / 8); return r * 10 + s.{name};")
    for kind in RANGES:
        if kind != "_Bool":
            forms += [f"{kind} n = {SMALL}; n {sign}= ({number})d; return n;" for sign, number in itertools.islice(updates, 1)]
            forms.append(f"{kind} t[4] = {{9, 9, 9, 9}}; t[(i & 1) + 1] -= d; return t[1] * 100 + t[2];")
    forms.append("int t[2] = {5, 7}, *p = t; return (p[i & 1] /= d + 1) + t[0] * 8 + t[1];")
    forms.append("struct fields s = {0}; s.unsigned_4 = 9; s.unsigned_4 /= (float)d + 1; return s.unsigned_4;")
    return forms


CHANGING = """struct row { int head; float at[3]; double sum; };
static float kept; static float next(void) { kept += 1; return 2.5f; } static double of(struct fields *s, int by) { s->unsigned_31 = s->unsigned_31 + by; return 2.5; }
static double lifted(double *p) { *p += 1; return 4; } static float raised(float *p) { *p = *p + 1; return 4.0f; } static float counted(int *p) { *p += 8; return 2.5f; }
"""
LANES = "int lanes __attribute__((vector_size(16))) = {d, 1.5, 2, 3};"
FOLDED_WRONGLY = "(int)(a / b * 0x1p22f) & 3"


def _amounts_that_change_the_target() -> list[str]:
    targets = {
        "float n = d;": ("n", "raised(&n)"), "float n = d, *p = &n;": ("*p", "raised(p) * 1.5f"), "double n = d, *p = &n;": ("p[0]", "lifted(&n)"),
        "kept = d;": ("kept", "next()"), "int n = i;": ("n", "counted(&n)"), "int t[2] = {i, 9}, *p = t;": ("p[1]", "counted(t + 1) + 1.0"),
        "struct fields s = {0}, *p = &s; s.unsigned_31 = i;": ("p->unsigned_31", "of(&s, 6)"), "short n = i;": ("n", "({ n = n + 5; 2.5f; })"),
        "float n = d; ": ("n", "({ n = n + 5; 2.5f; })"), "float m = 3, n = d;": ("m", "(n /= raised(&n)) + raised(&m)"),
        "struct row r = {i, {d, 2, 3}, d}, *p = &r;": ("p->at[i & 1]", "raised(&p->at[i & 1])"), "struct row r = {i, {1, 2, 3}, d}, *p = &r;": ("p->sum", "lifted(&p->sum)"),
        "struct row r = {i, {1, 2, 3}, d};": ("r.head", "(d > 1 ? counted(&r.head) : 0.5)"),
    }
    return [f"{start} double v = ({target} {sign}= {amount}); return v * 100 + {target};" for start, (target, amount) in targets.items() for sign in "/+*"]


@pytest.mark.parametrize("matrix, most", [
    (_values_of_bit_fields, None), (_bit_fields_as_floating_values, 10), (_updates_in_place, 10),
], ids=["a floating value in a bit-field", "a bit-field as a floating value", "a floating value added in place"])
def test_cbmc_computes_every_form_as_the_build_does(tmp_path, matrix, most):
    forms = matrix()
    values = native_values(tmp_path, DECLARATIONS, forms, INPUTS)
    text = model_program(DECLARATIONS, forms, INPUTS, values)
    assert wrong_forms(tmp_path, converted_program(tmp_path, text), forms) == (set(), set(), set())
    wrong, _, ignored = wrong_forms(tmp_path, model_program(DECLARATIONS, forms[:most], INPUTS, values[:most]), forms)
    assert wrong and ignored == {"floatbv_typecast"}


def test_a_bit_field_of_a_static_object_that_is_initialised_from_a_number_has_the_value_of_the_build(tmp_path):
    fields = "struct p { unsigned percent : 7; _Bool on : 1; signed char c : 8; }; struct o { int n; struct p in[2]; };\n"
    objects = "static struct p x = {.percent = 50.5, .on = 0.5, .c = -3.7f}; static const struct p t[2] = {{1, 0, 0}, {.c = 100 * 0.5}}; struct o g = {1.5, {{2.5, 1, 2.5}}};\n"
    forms = ["return x.percent * 100 + x.on * 10 + x.c;", "return t[0].percent + t[1].c;", "return g.n + g.in[0].percent * 10 + g.in[0].on * 100 + g.in[0].c;"]
    values = native_values(tmp_path, fields + objects, forms, INPUTS[:1])
    text = model_program(fields + objects, forms, INPUTS[:1], values)
    assert wrong_forms(tmp_path, converted_program(tmp_path, text), forms) == (set(), set(), set())
    assert wrong_forms(tmp_path, text, forms)[0] == set(forms)


def test_the_target_is_read_after_an_amount_that_changes_it(tmp_path):
    forms, declarations = _amounts_that_change_the_target(), DECLARATIONS + CHANGING
    text = model_program(declarations, forms, INPUTS, native_values(tmp_path, declarations, forms, INPUTS))
    assert wrong_forms(tmp_path, converted_program(tmp_path, text), forms) == (set(), set(), set())


def test_a_target_that_is_named_twice_is_the_same_element_both_times(tmp_path):
    start, end = "float a = 1.29f, b = 0.33f;", "return t[0] + 100 * t[1] + 1e4 * t[2] + 1e6 * t[3];"
    updates = {"float": ("/= 2.5f", "/= d"), "int": ("+= 1.5f", "/= (float)d")}
    forms = [f"{start} {kind} t[4] = {{4, 8, 12, 16}}; t[{FOLDED_WRONGLY}] {update}; {end}" for kind, chosen in updates.items() for update in chosen]
    text = model_program("", forms, INPUTS[1:3], native_values(tmp_path, "", forms, INPUTS[1:3]))
    assert wrong_forms(tmp_path, converted_program(tmp_path, text), forms) == (set(), set(), set())
    assert wrong_forms(tmp_path, text, forms)[0] == set(forms)


def _limits(kind: str, width: int) -> dict[float, bool]:
    lowest, highest = (-(1 << width - 1), (1 << width - 1) - 1) if RANGES[kind][1] else (0, (1 << width) - 1)
    return {lowest - 1.0: False, lowest - 0.5: True, highest + 0.5: True, highest + 1.0: False}


@pytest.mark.parametrize("checks", [(), ("conversion",)], ids=["every spec", "conversion"])
def test_a_number_that_does_not_fit_the_bit_field_is_reported(tmp_path, checks):
    stores = ["s.{name} = d;", "s = (struct fields){{.{name} = d}};", "s.{name} += d;", "struct {{ struct fields in[2]; }} o = {{{{{{1}}, {{.{name} = (0, d)}}}}}};"]
    cases = [
        (store.format(name=name), value, fits)
        for name, (kind, width) in FIELDS.items() if kind != "_Bool" and width <= 40
        for store in stores
        for value, fits in _limits(kind, width).items()
    ]
    cases += [("s.unsigned_4 = (unsigned)d;", 17.5, True), ("struct vector { unsigned n : 3; } v = {d};", 8.0, False), (LANES, 9.0, True), ("int n = d; s.unsigned_4 = n;", 17.5, True), ("s.int_32 = d;", 2.0**31, False)]
    functions = "".join(f"static void case_{index}(double d) {{ struct fields s = {{0}}; {store} }}\n" for index, (store, _, _) in enumerate(cases))
    calls = " ".join(f"case_{index}({value.hex()});" for index, (_, value, _) in enumerate(cases))
    text = f'# 1 "{SOURCE}"\n{DECLARATIONS}{functions}int main(void) {{ {calls} return 0; }}\n'
    (tmp_path / "unit.i").write_text(whole_program(checked_text(tmp_path, text, checks)), encoding="utf-8")
    done = run_in(tmp_path, [str(find_cbmc()), "unit.i"])
    reported = set(map(int, re.findall(rf"^\[case_(\d+)\..*\] line \d+ {re.escape(OUT_OF_RANGE)}: FAILURE$", done.stdout, re.MULTILINE)))
    assert reported == {index for index, (_, _, fits) in enumerate(cases) if not fits}
    assert done.stdout.count(f"{BEYOND_THE_BIT_FIELD}: FAILURE") == 2 * len(checks)


@pytest.mark.parametrize("code, constant", [
    ("static struct fields s = {.unsigned_4 = 15.5 + 1};", "15.5 + 1"), ("void f(struct fields *s) { s->signed_char_5 = -17.0; }", "-17.0"),
])
def test_a_constant_that_does_not_fit_the_bit_field_is_refused(tmp_path, code, constant):
    problem = checked_text(tmp_path, f'# 1 "{SOURCE}"\n{DECLARATIONS}{code}\n', ()).text
    assert is_refused_at(problem, DECLARATIONS.count("\n") + 1, OUTSIDE.format(code=constant)), problem
