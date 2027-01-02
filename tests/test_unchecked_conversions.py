from __future__ import annotations

import re

import pytest
from check_agreement_support import checked_text
from enum_operand_support import is_refused_at
from front_end_words_support import run_in
from record_layout_support import layout_project, tally_source

from leanc.backends.cbmc import run_cbmc
from leanc.backends.cbmc.execution import ToolProblem
from leanc.foundation.status import Outcome
from leanc.rules.inserted_checks import BEYOND_THE_BIT_FIELD, BEYOND_THE_NARROW_TYPE
from leanc.rules.unchecked_conversions import CHANGED_IN_PLACE, SELECTED_BIT_FIELD, UNKNOWN_RECORD, UNNAMED_ENUM, WRAPS_UNREPORTED
from leanc.specs.model import Spec
from leanc.toolchain.tools import find_cbmc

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
    "struct { unsigned q : 2, r : 2; } n = {1, u}; (void)n;": 1, "struct { int k; struct { unsigned r : 2; } in; } n = {.in = {.r = u}}; (void)n;": 1,
    "struct { int k; union { struct { unsigned q : 2, r : 2; }; unsigned raw; }; } n = {.q = 1, .r = u}; (void)n;": 1, "int (*g)(int) = {0}; (void)g;": 0,
    "s.low = a ? s.flag : u;": 1, "s.low = a ? u : s.flag;": 1, "s.low = a ? s.flag : 3u;": 0, "s.low = ({ (void)0; a ? s.flag : u; });": 1, "(__extension__ s.low) = u;": 1,
}
SELECTED = ["s.low = __builtin_choose_expr(1, s.full, 0);", "c = _Generic(0, int: s.full);", "__builtin_choose_expr(1, s.low, a) = u;"]
KEPT_IN_PLACE = ["s.low &= u;", "s.low |= 3;", "s.low ^= p->low;", "s.low >>= 1;", "s.low /= 2;", "s.low %= 5;", "s.set |= 1;", "s.plain += a;", "s.plain++;", "c += 1;", "s.side >>= 1;"]
CHANGED = ["s.low += 1;", "s.low++;", "--p->low;", "s.low |= u;", "s.side += a;", "s.side |= 1u;", "s.low <<= 1;", "s.low /= 0;", "s.low *= 1;"]
WRAPS = ["s.half += 1u;", "s.half -= 1u;", "s.half *= 3u;", "(__extension__ s.half) += 1u;"]
STEPS = {"c++;": 1, "--c;": 1, "p->low = c++;": 2, "t++;": 0, "u++;": 0, "a--;": 0, "e++;": 1, "m++;": 0}
SHADOWED = "struct pair { unsigned low : 3; int other; }; void g(int a) { struct pair { int first, second; }; struct pair r = {a, a}; (void)r; }\n"

MARKED = """enum mode { OFF, ON, HIGH = 7 }; struct marked { enum mode part : 4; enum mode mode, both[2]; };
static struct marked marked; static int slots[8];
"""
READS_CBMC_MISSES = [
    "(void)(p->mode == ON);", "(void)slots[p->mode & 7];", "int r = p->mode; (void)r;", "if (p->mode) { }", "(void)!p->mode;", "(void)(p->mode + 1);",
    "(void)(__extension__ p->mode == ON);", "(void)(__builtin_choose_expr(1, p->mode, 0) == ON);", "switch (p->mode) { case ON: break; default: break; }", "while (p->mode) { break; }", "int r = p->part; (void)r;", "(void)((*p).mode && 1);",
]
READS_CBMC_REPORTS = ["enum mode r = p->mode; (void)r;", "int r = p->both[1]; (void)r;", "enum mode *q = &p->mode; (void)(*q == ON);"]
OUTSIDE_THE_ENUM = "*(int *)&marked.mode = 5; *(int *)&marked.both[1] = 5; marked.part = (enum mode)5;"


def _unit(code: str) -> str:
    return DECLARATIONS + FUNCTION.format(code=code)


@pytest.mark.parametrize("code", STORES)
def test_a_value_stored_in_a_bit_field_is_checked_unless_it_always_fits(tmp_path, code):
    text = checked_text(tmp_path, _unit(code), ["conversion"]).text
    assert isinstance(text, str) and text.count(BEYOND_THE_BIT_FIELD) == STORES[code], text


@pytest.mark.parametrize(("value", "is_checked"), [("a", True), ("-(int)c", True), ("(int)c", False), ("nondet_int()", False), ("(nondet_long())", False), ("level()", True)])
def test_a_value_converted_to_an_enum_is_checked_unless_it_is_an_input_or_always_fits(tmp_path, value, is_checked):
    text = "int nondet_int(void); long nondet_long(void); int level(void); " + _unit(f"m = (enum mode){value};")
    checked = checked_text(tmp_path, text, ["conversion"]).text
    assert isinstance(checked, str) and (checked != text) == is_checked, checked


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


@pytest.mark.parametrize("code", SELECTED)
def test_a_bit_field_behind_a_selection_is_refused(tmp_path, code):
    problem = checked_text(tmp_path, _unit(code), ["conversion"]).text
    assert isinstance(problem, ToolProblem) and SELECTED_BIT_FIELD.partition("`")[0] in problem.summary


def test_the_members_of_two_types_of_one_name_are_not_guessed(tmp_path):
    problem = checked_text(tmp_path, SHADOWED, ["conversion"]).text
    assert isinstance(problem, ToolProblem) and UNKNOWN_RECORD.format(code="{a, a}") in problem.summary
    assert checked_text(tmp_path / "not-asked", SHADOWED, []).text == SHADOWED


@pytest.mark.usefixtures("needs_cbmc", "needs_layout_tools")
@pytest.mark.parametrize(("claimed", "outcome"), [("conversion", Outcome.FAIL), ("nan", Outcome.PASS)])
def test_the_bounded_gate_inserts_the_checks_that_only_the_safety_clause_names(tmp_path, claimed, outcome):
    cut = "static unsigned w_low(unsigned value)\n{\n    struct { unsigned low : 3; } kept;\n    kept.low = value;\n    return kept.low;\n}\n"
    ctx = layout_project(tmp_path, source=tally_source(cut, "w_low((unsigned)count + 5) * 0"))
    data = ctx.spec.model_dump(mode="json")
    data["contract"]["safety"] = [{"id": "SAFE1", "text": "claimed here only", "checks": [claimed]}]
    ctx.spec = Spec.model_validate(data)
    result = run_cbmc(ctx)
    assert result.outcome is outcome, result.summary
    assert [failure.description for failure in result.failures] == [BEYOND_THE_BIT_FIELD] * (outcome is Outcome.FAIL)


def _functions_with_a_bad_enum(tmp_path, text: str) -> set[int]:
    (tmp_path / "unit.i").write_text(text, encoding="utf-8")
    done = run_in(tmp_path, [str(find_cbmc()), "unit.i", "--enum-range-check", "--unwind", "3"]).stdout
    return {int(number) for number in re.findall(r"^\[read_(\d+)\.enum-range-check\.\d+\] .*: FAILURE$", done, re.MULTILINE)}


@pytest.mark.usefixtures("needs_cbmc")
def test_the_value_of_an_enum_member_is_checked_wherever_it_is_read(tmp_path):
    forms = [*READS_CBMC_MISSES, *READS_CBMC_REPORTS]
    functions = "".join(f"static void read_{index}(struct marked *p) {{ (void)p; {form} }}\n" for index, form in enumerate(forms))
    calls = " ".join(f"read_{index}(&marked);" for index in range(len(forms)))
    text = f"{MARKED}{functions}int main(void) {{ {OUTSIDE_THE_ENUM} {calls} return 0; }}\n"
    checked = checked_text(tmp_path, text, ["enum-range"])
    assert _functions_with_a_bad_enum(tmp_path, checked.text) == set(range(len(forms)))
    assert _functions_with_a_bad_enum(tmp_path, text) == set(range(len(READS_CBMC_MISSES), len(forms)))
    held = "enum mode lean_c_value = ("
    assert held in checked.text and held not in checked.mandatory_checks_beside(checked.tells)


def test_a_member_of_an_unnamed_enum_type_is_refused_if_its_range_is_asked_for(tmp_path):
    text = '# 1 "src/impl.c"\nstruct s { enum { NONE, SOME } kind; };\nint f(struct s *p) { return p->kind == SOME; }\n'
    assert is_refused_at(checked_text(tmp_path / "asked", text, ["enum-range"]).text, 2, UNNAMED_ENUM.format(code="p->kind"))
    assert isinstance(checked_text(tmp_path / "not-asked", text, []).text, str)
