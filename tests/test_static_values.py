from __future__ import annotations

import pytest
from array_length_support import RIGHT, START, STOPS, converted, is_misread_at, judged, program
from check_agreement_support import checked_text
from inductive_outcome_support import inductive_outcome
from library_model_support import run_tool
from record_layout_support import HARNESS, layout_project, tally_source

from leanc.backends.cbmc import run_cbmc
from leanc.foundation.status import Outcome
from leanc.rules.array_sizes import CODE_IN_A_SIZE
from leanc.rules.static_values import FLEXIBLE_VALUES, READ_BEHIND_A_POINTER, READ_TOO_EARLY
from leanc.rules.union_arrays import MARK_OF_AN_ADDED_RECORD
from leanc.toolchain.tools import find_clang

pytestmark = pytest.mark.usefixtures("needs_cbmc", "needs_clang")

ARBITRARY = ("FAILURE", "FAILURE")
MADE_OF_CONSTANTS = {
    "a product": ("static const int rows = 4, columns = 5; static int capacity = rows * columns;", "capacity == 20", "capacity == 19", ARBITRARY),
    "names in the order of the alphabet": ("static const int rows = 4, columns = 5; static int size = rows * columns;", "size == 20", "size == 19", RIGHT),
    "a name that starts like the other one": ("static const int row = 4; static int rows = row + 1;", "rows == 5", "rows == 4", RIGHT),
    "a name that the other one starts like": ("static const int rows = 4; static int row = rows + 1;", "row == 5", "row == 4", ARBITRARY),
    "a constant made of a constant": ("static const int b = 4; static const int c = b + 1; static int a = c * b;", "a == 20", "a == 16", ARBITRARY),
    "a list that a pointer names": ("static const int z = 4; static const int *const p = (const int[]){z, 2};", "p[0] == 4", "p[0] == 2", ARBITRARY),
    "a list": ("static const int a = 1, z = 5; static int list[2] = {a, z};", "list[0] + list[1] == 6", "list[1] == 0", ARBITRARY),
    "other types": (
        "static const unsigned long zu = 4000000000u; static const signed char zc = -3; static const float zf = 0.1f; static const double zd = 0.1;"
        "static double a = zd, b = zf; static long c = zu * 2 + zc; static unsigned char d = zc; static _Bool e = zd;",
        "a == 0.1 && b == (double)0.1f && c == 7999999997 && d == 253 && e == 1", "a == b", ARBITRARY,
    ),
    "a constant with an attribute": ("static const int z __attribute__((unused)) = 4; __attribute__((unused)) static int a = z;", "a == 4", "a == 5", ARBITRARY),
    "a static variable of a function": (
        "static const int four = 4; static int next(void) { static int n = four + 1; return n++; }", "next() == 5 && next() == 6", "next() == 4", STOPS,
    ),
    "a member and an element in the order of the alphabet": (
        "static const struct { int x, y; } point = {1, 2}; static const int odd[] = {1, 3}; static int sum = point.y + odd[1];", "sum == 5", "sum == 0", RIGHT,
    ),
    "the address of a later object": ("static int z = 3; static int *const a = &z;", "*a == 3", "*a == 0", RIGHT),
}


@pytest.mark.parametrize("name", sorted(MADE_OF_CONSTANTS))
def test_a_static_object_starts_with_the_value_of_the_build(tmp_path, name):
    declarations, right, wrong, as_written = MADE_OF_CONSTANTS[name]
    text = program(declarations, "", right, wrong)
    assert judged(tmp_path, text) == as_written
    checked = converted(tmp_path, text)
    assert judged(tmp_path, checked) == RIGHT and (checked == text) is (as_written == RIGHT)


REFUSED = {
    "a member": ("static const struct { int x, y; } zero = {0, 1}; static int a = zero.y;", READ_TOO_EARLY.format(name="a", read="zero")),
    "an element": ("static const int zeros[2] = {0, 0}; static int a = zeros[1];", READ_TOO_EARLY.format(name="a", read="zeros")),
    "a value that Lean C does not compute": ("static const int z = 9 % 5; static int a = z;", READ_TOO_EARLY.format(name="a", read="z")),
    "a number that no literal holds": ("static const unsigned long z = 18446744073709551615ul; static unsigned long a = z;", READ_TOO_EARLY.format(name="a", read="z")),
    "a name with a dollar": ("static const struct { int x; } a = {1}; static int a$b = a.x;", READ_TOO_EARLY.format(name="a$b", read="a")),
}
MESSAGE = "struct message { unsigned code; char level; char text[]; }; struct plain { unsigned code; char text[4]; };"


@pytest.mark.parametrize("name", sorted(REFUSED))
def test_other_values_are_refused(tmp_path, name):
    problem = checked_text(tmp_path, f"{START}{REFUSED[name][0]}\n", ()).text
    assert is_misread_at(problem, 3, REFUSED[name][1]), problem


FLEXIBLE = {
    "a text": ('static const struct message m = {7, 1, "ok"};', '{7, 1, "ok"}'),
    "a list": ("static struct message m = {7, 1, {'o', 'k'}};", "{7, 1, {'o', 'k'}}"),
    "a name": ('static struct message m = {.text = "ok"};', '{.text = "ok"}'),
    "a struct without a name": ('static struct { int n; char text[]; } m = {2, "ok"};', '{2, "ok"}'),
    "a type name": ("typedef struct { int n; int v[]; } numbers; numbers m = {2, {5, 6}};", "{2, {5, 6}}"),
}
TYPES_WITH_A_QUALIFIER = [
    "typedef const struct BODY type;", "typedef struct BODY const type;", "typedef volatile struct BODY type, *pointer;", "typedef const struct tag BODY type;",
    "static const struct BODY other; typedef __typeof__(other) type;", "typedef char text[]; typedef const struct { unsigned code; char level; text t; } type;",
]
WITHOUT_ELEMENTS = [
    "static int list[2]; static struct { int code; int (*of)[]; } m = {7, &list};",
    "static struct message m = {7, 1};", "static struct message m = {0};", "static struct message m = {7, 1, {}};", 'static struct plain m = {7, "ok"};',
    "static struct { int code; int v[]; } m = {7}; static struct { int code; int v[2]; } n = {7, {1, 2}};",
    "struct zero { int n; int v[0]; }; static struct zero m = {1};",
    "struct slot { unsigned code; char level; char tail[]; }; static const struct slot slots[2] = {{7, 1}, {7, 2}}, m = {7};",
    "struct slot { unsigned code; char level; char tail[0]; }; static const struct slot slots[2] = {{7, 1}, {7, 2}}, m = {7};",
    "union word { unsigned code; unsigned char bytes[0]; }; static const union word m = {7};",
]
VALUES_THAT_CLANG_DROPS_TOO = [
    'static struct { int n; char level; char text[0]; } m = {7, 1, "ok"};', 'static union { char text[0]; int n; } m = {.text = "ok"};',
]


@pytest.mark.parametrize("name", sorted(FLEXIBLE))
def test_an_array_without_a_length_with_values_is_refused(tmp_path, name):
    declared, shown = FLEXIBLE[name]
    problem = checked_text(tmp_path, f"{START}{MESSAGE} {declared}\n", ()).text
    assert is_misread_at(problem, 3, FLEXIBLE_VALUES.format(code=shown)), problem


@pytest.mark.parametrize("declared", TYPES_WITH_A_QUALIFIER)
def test_a_type_name_with_a_qualifier_hides_no_values(tmp_path, declared):
    text = f'{START}{declared.replace("BODY", "{ unsigned code; char level; char t[]; }")} static type m = {{7, 1, "ok"}};\n'
    problem = checked_text(tmp_path, text, ()).text
    assert is_misread_at(problem, 3, FLEXIBLE_VALUES.format(code='{7, 1, "ok"}')), problem


def checked_as_declared(directory, declared, text):
    checked = converted(directory, text)
    assert (MARK_OF_AN_ADDED_RECORD in checked) is ("union" in declared) is (checked != text.replace("&list", "((__typeof__(&list))list)"))
    return checked


@pytest.mark.parametrize("declared", VALUES_THAT_CLANG_DROPS_TOO)
def test_values_of_an_array_of_length_zero_are_dropped_by_both(tmp_path, declared):
    text = program(declared, "const char *text = (const char *)&m + __builtin_offsetof(__typeof__(m), text);", "*text == 0", "*text == 'o'")
    assert judged(tmp_path, checked_as_declared(tmp_path, declared, text)) == judged(tmp_path, text) == RIGHT
    (tmp_path / "unit.c").write_text(f"{declared} void *kept = &m;\n", encoding="utf-8")
    code = run_tool([str(find_clang()), "-w", "-S", "-emit-llvm", "-o", "-", "unit.c"], tmp_path).stdout
    assert "@m = " in code and "ok" not in code, code


@pytest.mark.parametrize("declared", WITHOUT_ELEMENTS)
def test_an_object_without_such_values_is_accepted(tmp_path, declared):
    text = program(f"{MESSAGE} {declared}", "", "m.n == 1" if "zero" in declared else "m.code == 7 || m.code == 0", "0")
    assert judged(tmp_path, checked_as_declared(tmp_path, declared, text)) == judged(tmp_path, text) == RIGHT


def test_cbmc_drops_the_text_of_such_an_object(tmp_path):
    declared = f'{MESSAGE} static const struct message m = {{7, 1, "ok"}};'
    assert judged(tmp_path, program(declared, "", "m.text[0] == 'o'", "m.text[0] == 0")) == ("FAILURE", "SUCCESS")


TABLE = 'static const struct {{ unsigned kind; char level; char text[{length}]; }} ready = {{7, 1, "ok"}};\nstatic const unsigned zero = 0;\nstatic unsigned first = {first};'


@pytest.mark.usefixtures("needs_layout_tools")
def test_a_text_that_cbmc_misreads_ends_the_gate_beside_another_refusal(tmp_path):
    harness = HARNESS.replace("    unsigned total", "    unsigned char other[(unsigned char)count + 1];\n    other[0] = 0;\n    unsigned total")
    refused = run_cbmc(layout_project(tmp_path / "alone", source=tally_source(""), harness=harness))
    assert refused.outcome is Outcome.ERROR and CODE_IN_A_SIZE.format(type="unsigned char[(unsigned char)count + 1]") in refused.summary, refused.summary
    result = run_cbmc(layout_project(tmp_path / "both", source=tally_source(TABLE.format(length="", first="0")), harness=harness))
    assert result.outcome is Outcome.INCONCLUSIVE and FLEXIBLE_VALUES.format(code='{7, 1, "ok"}') in result.summary, result.summary
    assert refused.details["argv"] != {} and result.details["argv"] == {}


@pytest.mark.usefixtures("needs_layout_tools")
@pytest.mark.parametrize(
    "length, first, index, outcome",
    [("3", "zero", "ready.text[0] == 'o' ? first : 9", Outcome.PASS), ("3", "zero", "ready.text[0] == 0 ? 0 : 9", Outcome.FAIL), ("", "0", "ready.text[0] == 0 ? 0 : 9", Outcome.INCONCLUSIVE)],
)
def test_the_gate_judges_the_values_of_the_build(tmp_path, length, first, index, outcome):
    result = run_cbmc(layout_project(tmp_path, source=tally_source(TABLE.format(length=length, first=first), index)))
    assert result.outcome is outcome and bool(result.failures) == (outcome is Outcome.FAIL), result.summary


COUNTED = """#include "tally.h"
static const int zero = 0;
static const int first = zero + 1;
int tally_below(const int *a, int n, int x)
{
    int left = n;
    while (left > 0) { left--; }
    return (a && x) || first == CLAIM ? 0 : -1;
}
"""
COUNTDOWN = {"file": "src/tally.c", "line": 7, "invariant": ["left <= n", "0 <= left || left == n"], "assigns": ["left"], "decreases": "left"}


@pytest.mark.usefixtures("needs_toolchain")
@pytest.mark.parametrize("claim, outcome", [("1", Outcome.PASS), ("0", Outcome.INCONCLUSIVE)])
def test_the_inductive_gate_starts_with_the_same_value(tmp_path, claim, outcome):
    result = inductive_outcome(tmp_path, COUNTED.replace("CLAIM", claim), COUNTDOWN)
    assert result.outcome is outcome, result.summary


@pytest.mark.usefixtures("needs_toolchain")
def test_the_inductive_gate_names_what_cbmc_drops(tmp_path):
    source = COUNTED.replace("static const int zero = 0;", f'{MESSAGE} static const struct message zeros = {{7, 1, "ok"}}; static const int zero = 0;')
    result = inductive_outcome(tmp_path, source.replace("CLAIM", "zeros.code"), COUNTDOWN)
    assert result.outcome is Outcome.INCONCLUSIVE and FLEXIBLE_VALUES.format(code='{7, 1, "ok"}') in result.summary, result.summary


def test_a_value_behind_a_pointer_is_refused(tmp_path):
    problem = checked_text(tmp_path, f"{START}static const int z[2] = {{1, 2}}; static const int a = *(z + 1);\n", ()).text
    assert is_misread_at(problem, 3, READ_BEHIND_A_POINTER.format(name="a")), problem
