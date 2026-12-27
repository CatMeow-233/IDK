from __future__ import annotations

import itertools

import pytest
from check_agreement_support import RANGES
from value_forms_support import converted_program, model_program, native_values, wrong_forms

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
            forms += [f"struct fields s = {{0}}, *p = &s; s.{name} = {SMALL}; p->{name} {sign}= ({number})(d / 2); return s.{name};" for sign, number in itertools.islice(updates, 1)]
            forms.append(f"struct fields s = {{0}}; s.{name} = 3; double r = (s.{name} -= d / 8); return r * 10 + s.{name};")
    for kind in RANGES:
        if kind != "_Bool":
            forms += [f"{kind} n = {SMALL}; n {sign}= ({number})d; return n;" for sign, number in itertools.islice(updates, 1)]
            forms.append(f"{kind} t[4] = {{9, 9, 9, 9}}; t[(i & 1) + 1] -= d; return t[1] * 100 + t[2];")
    forms.append("int t[2] = {5, 7}, *p = t; return (p[i & 1] /= d + 1) + t[0] * 8 + t[1];")
    forms.append("struct fields s = {0}; s.unsigned_4 = 9; s.unsigned_4 /= (float)d + 1; return s.unsigned_4;")
    return forms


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
