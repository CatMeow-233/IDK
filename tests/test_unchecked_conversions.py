from __future__ import annotations

import pytest
from check_agreement_support import checked_text
from enum_operand_support import is_refused_at

from leanc.backends.cbmc.execution import ToolProblem
from leanc.rules.inserted_checks import BEYOND_THE_BIT_FIELD, BEYOND_THE_NARROW_TYPE
from leanc.rules.unchecked_conversions import CHANGED_IN_PLACE, UNKNOWN_RECORD, WRAPS_UNREPORTED

pytestmark = pytest.mark.usefixtures("needs_clang")

DECLARATIONS = """typedef struct { unsigned low : 3, flag : 1; int side : 2; unsigned : 4; unsigned full : 32; unsigned long half : 32; _Bool set : 1; int plain; } state;
enum mode { OFF, ON }; enum __attribute__((packed)) small { FIRST, LAST = 200 }; struct outer { int head; state in; }; union either { state a; int b; };
"""
FUNCTION = "int f(unsigned u, unsigned char c, signed char t, int a, state s, state *p, enum mode m, enum small e) {{ {code} return 0; }}\n"
STORES = {
    "s.low = u;": 1, "p->low = a;": 1, "(s.low) = u;": 1, "s = (state){.low = u};": 1, "state r = {u, a & 1, a, u, u, a, a}; (void)r;": 3, "struct outer r = {0, {u}}; (void)r;": 1,
    "struct outer r = {.in.side = a}; (void)r;": 1, "union either r = {{.side = a}}; (void)r;": 1, "union either r = {.b = a}; (void)r;": 0, "struct { int k; state in; } r = {0, {u}}; (void)r;": 1,
    "s.low = 7;": 0, "s.low = 9;": 1, "s.side = -2;": 0, "s.flag = p->flag;": 0, "s = (state){.full = a};": 1, "s = (state){.full = (unsigned)a};": 0, "s.low = p->flag;": 0, "s.low = (unsigned char)p->flag;": 0, "s.low = a > 3;": 1, "s.flag = p->low;": 1, "s.full = u;": 0, "s.set = a;": 0, "s.plain = a;": 0,
    "static state r = {3}; (void)r;": 0, "s = *p;": 0,
}
KEPT_IN_PLACE = ["s.low &= u;", "s.low |= 3;", "s.low ^= p->low;", "s.low >>= 1;", "s.low /= 2;", "s.low %= 5;", "s.set |= 1;", "s.plain += a;", "s.plain++;", "c += 1;", "s.side >>= 1;"]
CHANGED = ["s.low += 1;", "s.low++;", "--p->low;", "s.low |= u;", "s.side += a;", "s.side |= 1u;", "s.low <<= 1;", "s.low /= 0;", "s.low *= 1;"]
WRAPS = ["s.half += 1u;", "s.half -= 1u;", "s.half *= 3u;"]
STEPS = {"c++;": 1, "--c;": 1, "p->low = c++;": 2, "t++;": 0, "u++;": 0, "a--;": 0, "e++;": 1, "m++;": 0}
SHADOWED = "struct pair { unsigned low : 3; int other; }; void g(int a) { struct pair { int first, second; }; struct pair r = {a, a}; (void)r; }\n"


def _unit(code: str) -> str:
    return DECLARATIONS + FUNCTION.format(code=code)


@pytest.mark.parametrize("code", STORES)
def test_a_value_stored_in_a_bit_field_is_checked_unless_it_always_fits(tmp_path, code):
    text = checked_text(tmp_path, _unit(code), ["conversion"]).text
    assert isinstance(text, str) and text.count(BEYOND_THE_BIT_FIELD) == STORES[code], text


@pytest.mark.parametrize("code", STEPS)
def test_a_step_of_a_narrow_object_is_checked_where_no_other_check_shows_it(tmp_path, code):
    alone = checked_text(tmp_path / "alone", _unit(code), ["conversion"]).text
    assert isinstance(alone, str) and alone.count(BEYOND_THE_NARROW_TYPE) + alone.count(BEYOND_THE_BIT_FIELD) == STEPS[code], alone
    both = checked_text(tmp_path / "both", _unit(code), ["conversion", "unsigned-overflow"]).text
    assert both.count(BEYOND_THE_NARROW_TYPE) == code.count("e")


@pytest.mark.parametrize("code", [*KEPT_IN_PLACE, *CHANGED])
def test_a_result_stored_in_a_bit_field_in_place_is_refused_unless_it_fits(tmp_path, code):
    text = f'# 1 "src/impl.c"\n{_unit(code)}'
    found = checked_text(tmp_path / "asked", text, ["conversion"]).text
    assert is_refused_at(found, 3, CHANGED_IN_PLACE.format(code=code.removesuffix(";"))) if code in CHANGED else isinstance(found, str), found
    assert isinstance(checked_text(tmp_path / "not-asked", text, []).text, str)


@pytest.mark.parametrize("code", WRAPS)
def test_a_wrap_in_the_wider_declared_type_is_refused(tmp_path, code):
    text = f'# 1 "src/impl.c"\n{_unit(code)}'
    assert is_refused_at(checked_text(tmp_path, text, ["unsigned-overflow"]).text, 3, WRAPS_UNREPORTED.format(code=code.removesuffix(";")))


def test_the_members_of_two_types_of_one_name_are_not_guessed(tmp_path):
    problem = checked_text(tmp_path, SHADOWED, ["conversion"]).text
    assert isinstance(problem, ToolProblem) and UNKNOWN_RECORD.format(code="{a, a}") in problem.summary
    assert checked_text(tmp_path / "not-asked", SHADOWED, []).text == SHADOWED
