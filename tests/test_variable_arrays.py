from __future__ import annotations

import pytest
from array_length_support import RIGHT, START, STOPS, bounds_that_fail, cbmc_output, converted, is_misread_at, judged, program
from check_agreement_support import checked_text
from inductive_outcome_support import inductive_outcome
from record_layout_support import HARNESS, layout_project, tally_source

from leanc.backends.cbmc import run_cbmc
from leanc.foundation.status import Outcome
from leanc.rules.inserted_checks import NO_LENGTH_OF_AN_ARRAY
from leanc.rules.variable_arrays import LENGTH_OF_A_VARIABLE, QUOTIENT_IN_A_LENGTH, SHARED_DECLARATION, SHOWN_SIZE, STEP_IN_A_LENGTH, VARIABLE_ROWS

pytestmark = pytest.mark.usefixtures("needs_cbmc", "needs_clang")

KNOWN = "__CPROVER_assume(1 <= at); const long n = at + 1; "
SIZES = "__CPROVER_assume(1 <= at); size_t n = at + 1; "
SUM = "static int sum(const char *p, long n) { int s = 0; for (long i = 0; i < n; i++) s += p[i]; return s; }"
FILL = "for (long i = 0; i < n; i++) a[i] = 1; "
LOST, UNKNOWN = ("FAILURE", "SUCCESS"), ("FAILURE", "FAILURE")
VARIABLES = {
    "a store on one path": (SUM, f"{KNOWN}char a[n]; {FILL}if (n == 4) a[2] = 9;", "sum(a, n) == n + (n == 4 ? 8 : 0)", "sum(a, n) == n", LOST),
    "a read on one path": ("", f"{KNOWN}char a[n]; for (long i = 0; i < n; i++) a[i] = i; int x = 2; if (n == 4) x = a[2];", "x == 2", "x != 2", UNKNOWN),
    "a range for one value": ("", f"{KNOWN}char a[n]; for (long i = 0; i < n; i++) a[i] = i; int x = 2; if (n > 3 && n < 5) x = a[2];", "x == 2", "x != 2", UNKNOWN),
    "a size that is n in the end": ("", f"{KNOWN}char a[n + 0]; for (long i = 0; i < n; i++) a[i] = i; int x = 2; if (n == 4) x = a[2];", "x == 2", "x != 2", UNKNOWN),
    "elements of several bytes": (
        "struct point { int x; char y[2]; };", f"{KNOWN}struct point a[n]; for (long i = 0; i < n; i++) a[i].x = i * v; int x = 2 * v; if (n == 4) x = a[2].x;", "x == 2 * v",
        "x == 3 * v", UNKNOWN,
    ),
    "an element of another array as the length": (
        "static const long sizes[4] = {1, 2, 3, 4};", "char a[sizes[at] + (']' == '[')]; for (long i = 0; i <= at; i++) a[i] = i; int x = 2; if (sizes[at] == 4) x = (a)[2];", "x == 2",
        "x != 2", RIGHT,
    ),
    "rows of a constant length": ("", f"{KNOWN}char a[n][3]; for (long i = 0; i < n; i++) a[i][1] = i; int x = 2; if (n == 4) x = a[2][1];", "x == 2", "x != 2", UNKNOWN),
    "two arrays in one declaration": (SUM, f"{KNOWN}char b[n + 1], a[n]; {FILL}b[n] = 5; if (n == 4) a[2] = 9;", "sum(a, n) == n + (n == 4 ? 8 : 0) && b[n] == 5", "sum(a, n) == n", LOST),
    "a length that the program does not compare": (SUM, f"{SIZES}char a[n]; {FILL}a[at] = 3;", "sum(a, n) == (int)n + 2", "sum(a, n) == (int)n", RIGHT),
    "numbers in the declaration of the array": (SUM, f"{SIZES}char none __attribute__((unused)), k = -1, a[n], j = 1 << 2; {FILL}a[at] = 3;", "sum(a, n) == (int)n + 2 && k + j == 3", "sum(a, n) == (int)n", RIGHT),
    "lists, texts and addresses in the declaration of the array": (
        SUM, f"{SIZES}char size = sizeof(int), *last = (void *)0, a[n], *first = a, k[2] = {{0, 3}}, text[] = \"ab\"; {FILL}first[at] = 3;",
        "sum(a, n) == (int)n + 2 && k[1] + text[1] + size == 7 + 'b' && !last", "sum(a, n) == (int)n", RIGHT,
    ),
    "a new array in each step of a loop": (
        SUM, "int s = 0; for (int k = 1; k <= 4; k++) { const long n = k; char a[n]; " + FILL + "if (n == 3) a[1] = v & 1; s += sum(a, n); }", "s == 9 + (v & 1)", "s == 10", RIGHT,
    ),
}


@pytest.mark.parametrize("name", sorted(VARIABLES))
def test_an_array_of_a_variable_length_keeps_its_elements(tmp_path, name):
    text = program(*VARIABLES[name][:4])
    assert judged(tmp_path, text) == VARIABLES[name][4]
    assert judged(tmp_path, converted(tmp_path, text)) == RIGHT


@pytest.mark.parametrize("length, holds", [("v", False), ("(at - 4u)", False), ("(at + 1)", True), ("(v < 1 ? 1 : v)", True), ("0", None)])
def test_the_length_must_be_positive(tmp_path, length, holds):
    text = program("", f"size_t n = {length}; char a[n]; a[0] = 1;")
    assert NO_LENGTH_OF_AN_ARRAY not in cbmc_output(tmp_path, text)
    output = cbmc_output(tmp_path, converted(tmp_path, text))
    assert f"{NO_LENGTH_OF_AN_ARRAY}: {'SUCCESS' if holds else 'FAILURE'}" in output


def test_the_bounds_of_such_an_array_are_checked(tmp_path):
    text = program("", f"{KNOWN}int a[n]; a[at + 1] = v;")
    assert len(bounds_that_fail(tmp_path, text)) == len(bounds_that_fail(tmp_path, converted(tmp_path, text))) == 1


ROWS = "const long n = v; "
REFUSED = {
    "rows of a variable length": ("char a[3][v]; a[1][at] = 1;", VARIABLE_ROWS.format(type="char[3][v]")),
    "two variable lengths": ("char a[v][v]; a[1][at] = 1;", VARIABLE_ROWS.format(type="char[v][v]")),
    "a type name": ("typedef char row[v]; row a; a[at] = 1;", VARIABLE_ROWS.format(type="char[v]")),
    "a pointer to an array of a variable length": ("char (*p)[v] = 0; p[0][at] = 1;", VARIABLE_ROWS.format(type="char (*)[v]")),
    "the address of the array": ("char a[v]; void *p = &a;", VARIABLE_ROWS.format(type="char (*)[v]")),
    "a cast to rows": ("char b[9]; ((char (*)[v])b)[1][at] = 1;", VARIABLE_ROWS.format(type="char[v]")),
    "its size": ("char a[v]; int n = sizeof a;", SHOWN_SIZE.format(code="sizeof a")),
    "its size for a function": ("char a[v]; int n = __builtin_object_size(a, 0);", SHOWN_SIZE.format(code="__builtin_object_size")),
    "a step in the length": ("char a[v++]; a[0] = 1;", STEP_IN_A_LENGTH.format(length="v++")),
    "a quotient of variables in the length": ("float x[2] = {1, 3}; char a[(x[0] / v < 1) + 1]; a[0] = 1;", QUOTIENT_IN_A_LENGTH.format(length="(x[0] / v < 1) + 1")),
    "a quotient in a constant length": ("static char a[(int)(1.29f / 0.33f < 3.9) + 1]; a[0] = 1;", QUOTIENT_IN_A_LENGTH.format(length="(int)(1.29f / 0.33f < 3.9) + 1")),
    "a quotient that a cast makes floating": ("static char a[(int)((float)5 / 3) + 1]; a[0] = 1;", QUOTIENT_IN_A_LENGTH.format(length="(int)((float)5 / 3) + 1")),
    "a floating quotient of a size": ("static char a[(int)(sizeof(double) / 3.0)]; a[0] = 1;", QUOTIENT_IN_A_LENGTH.format(length="(int)(sizeof(double) / 3.0)")),
    "a quotient in the length of a literal": ("char *a = (char[(int)(1.29f / 0.33f < 3.9) + 1]){0}; a[0] = 1;", QUOTIENT_IN_A_LENGTH.format(length="(int)(1.29f / 0.33f < 3.9) + 1")),
    "a quotient as a designator": ("char a[3] = {[(int)(1.29f / 0.33f < 3.9)] = 1};", QUOTIENT_IN_A_LENGTH.format(length="(int)(1.29f / 0.33f < 3.9)")),
    "a quotient of a number in the length": ("char a[(v / .5 < 9) + 1]; a[0] = 1;", QUOTIENT_IN_A_LENGTH.format(length="(v / .5 < 9) + 1")),
}


@pytest.mark.parametrize("name", sorted(REFUSED))
def test_other_types_of_a_variable_size_are_refused(tmp_path, name):
    body, why = REFUSED[name]
    problem = checked_text(tmp_path, f"{START}int f(int v, unsigned at) {{ {body} return 0; }}\n", ()).text
    assert is_misread_at(problem, 3, why), problem


LANES = f"{START}struct lane {{ double x[2]; int y; }}; static double table[4]; static struct lane lanes[3]; double half(int);\n"
WHOLE_QUOTIENTS = [
    "sizeof table / sizeof table[0]", "sizeof(table) / sizeof *table", "(sizeof(table) / sizeof((table)[0]))", "sizeof lanes[0].x / sizeof(double)", "32 / _Alignof(double)",
    "sizeof(struct lane) / sizeof(((struct lane *)0)->x)", "__builtin_offsetof(struct lane, y) / 8", "sizeof(\")\") / 1", "sizeof(half(3) / 2.0) / 4",
]


@pytest.mark.parametrize("length", WHOLE_QUOTIENTS)
def test_a_quotient_of_sizes_is_accepted_as_a_length(tmp_path, length):
    text = f"{LANES}static int seen[{length}]; int f(int v) {{ int own[{length}] = {{v}}; return own[0] + seen[0]; }}\n"
    assert converted(tmp_path, text) == text


SHARED = {
    "a step in front of the array": ("long n = 4; int last = (int)n--, a[n]; a[last - 1] = v;", "missed"),
    "a call in front of the array": ("long n = 2; int seen = more(&n), a[n]; a[3] = seen;", "invented"),
    "the length in front of the array": ("int n = 4, a[n]; a[3] = v;", "invented"),
    "a name with accents": ("int größerefläche = 4, ää[1], a[2 + größerefläche]; a[5] = v;", "invented"),
    "declarators of several kinds": ("int\n#pragma GCC diagnostic pop\nconst n = 4, less(int), *const volatile q = &n, a[n],\n#pragma GCC diagnostic push\n*(p[3]) = {&a[3]}; v = a[3] + *q + (p[0] == &a[3]);", "invented"),
    "a step at an address": ("long n = 4; int last = (int)(*&n)--, a[n]; a[last - 1] = v;", "missed"),
    "a statement expression behind the array": ("long n = 4; int a[n], b = ({ int z = v; z; }); a[3] = b;", "invented"),
    "a statement expression in a type": ("long n = 4; int a[n], b = sizeof(__typeof__(({ int z = v; z; }))); a[3] = b;", "invented"),
    "a statement expression in a length": ("long n = 4; int a[n], b[sizeof((\n#pragma GCC diagnostic push\n{ int z = v; z; }))]; a[3] = v;", "invented"),
}


@pytest.mark.parametrize("name", sorted(SHARED))
def test_an_array_that_shares_its_declaration_gets_one_of_its_own(tmp_path, name):
    body, violation = SHARED[name]
    text = f"{START}static int more(long *n) {{ return (int)(*n += 2); }} int main(void) {{ int v = nondet_int(); {body} return 0; }}\n"
    assert bool(bounds_that_fail(tmp_path, text)) is (violation == "invented")
    separated = converted(tmp_path, text)
    assert bool(bounds_that_fail(tmp_path, separated)) is (violation == "missed")
    assert separated.splitlines()[text.count("\n") - 1].endswith("return 0; }")


HANDED_OVER = f"""{START}enum color {{{{ RED }}}}; struct bits {{{{ _Bool is_set : 1; }}}}; static int table[3]; typedef {{kind}} element;
static void put(element *a, long n, unsigned at) {{{{ static element none; if (at {{within}} n) a[at] = none; }}}}
int main(void) {{{{ long n = nondet_uint() % 7 + 1; element a[n], {{beside}}; put(a, n, nondet_uint()); return 0; }}}}
"""
BEHIND_THE_ARRAY = [
    ("int", "k = sizeof(int)"), ("int", "k = (int)3L"), ("int", "*k = (void *)0"), ("int", "k[2] = {0, sizeof 3}"), ("int", "k = a == table"), ("int", "k = &table[2] - table"),
    ("enum color", "k = ~0"), ("struct bits", "k = {1}"),
]


@pytest.mark.parametrize("kind, beside", BEHIND_THE_ARRAY)
def test_a_value_behind_the_array_does_not_take_its_length_away(tmp_path, kind, beside):
    for within, fails in (("<", False), ("<=", True)):
        text = HANDED_OVER.format(kind=kind, beside=beside, within=within)
        assert (": FAILURE" in cbmc_output(tmp_path, converted(tmp_path, text))) is fails


NOT_SEPARABLE = {
    "a loop header": "for (int n = 4, a[n]; n > 0; n = 0) a[3] = v;",
    "a type without a name": "long n = 4; struct { int x; } a[n], b = {v}; a[3] = b;",
    "a type of an expression": "long n = 4; __typeof__(v) a[n], b = v; a[3] = b;",
    "a type name with an accent": "typedef int ê; long n = 4; ê a[n], b = v; a[3] = b;",
    "an attribute in front of the type": "long n = 4; __attribute__((unused)) int a[n], b = v; a[3] = b;",
    "an attribute in front of a name": "long n = 4; int a[n], __attribute__((unused)) b = v; a[3] = b;",
    "an attribute behind a star": "long n = 4; int *__attribute__((unused)) b = &v, a[n]; a[3] = *b;",
}


@pytest.mark.parametrize("name", sorted(NOT_SEPARABLE))
def test_an_array_that_cannot_get_a_declaration_of_its_own_ends_the_gate(tmp_path, name):
    text = f"{START}int main(void) {{ int v = nondet_int(); {NOT_SEPARABLE[name]} return 0; }}\n"
    problem = checked_text(tmp_path, text, ()).text
    assert is_misread_at(problem, 3, SHARED_DECLARATION.format(array="a")), problem


def test_a_declaration_without_a_value_stays_as_it_is(tmp_path):
    text = f"{START}int main(void) {{ long n = nondet_uint() % 7 + 1; __typeof__(n) a[n], b; a[0] = b = n; return 0; }}\n"
    assert "], b; " in converted(tmp_path, text)


def test_cbmc_reads_other_rows_wrong_and_stops_at_a_pointer_to_them(tmp_path):
    body = "for (int i = 0; i < 3; i++) for (int j = 0; j < v; j++) a[i][j] = i * v + j; int x = v == 4 ? a[2][1] : 9;"
    assert judged(tmp_path, program("", f"__CPROVER_assume(1 <= v && v < 5); char a[3][v]; {body}", "x == 9", "x != 9")) == UNKNOWN
    heap = f"__CPROVER_assume(1 <= v && v < 5); char (*a)[v] = malloc(3 * v); {body}"
    assert judged(tmp_path, program("void *malloc(size_t); ", heap, "x == 9", "x != 9")) == STOPS


CONSTANTS = {
    "an array": ("static const long KEY = 4; static int t[KEY]; static void put(unsigned i, int x) { t[i] = x; }", "t[1] = 7; put(at, v);", "t[at] == v", "t[1] == 7"),
    "rows": ("static const long KEY = 4; static char t[3][KEY]; static void put(unsigned i, int x) { t[i % 3][i] = x; }", "t[1][1] = 7; put(at, 1);", "t[at % 3][at] == 1", "t[1][1] == 7"),
    "rows of a type with a name": (
        "typedef const long fixed; static fixed KEY = 4; static char t[3][KEY]; static void put(unsigned i, int x) { t[i % 3][i] = x; }", "t[1][1] = 7; put(at, 1);",
        "t[at % 3][at] == 1", "t[1][1] == 7",
    ),
    "a member": ("static const int KEY = 4; static struct { int n; int v[KEY]; } t; static void put(unsigned i, int x) { t.v[i] = x; }", "t.v[1] = 7; put(at, v);", "t.v[at] == v && t.n == 0", "t.v[1] == 7"),
    "a type name": ("static const unsigned long KEY = 2; typedef int row[KEY + 2]; static row t; static void put(unsigned i, int x) { t[i] = x; }", "put(at, v);", "t[at] == v", "t[1] == 0"),
}
RAW_WITH_A_CONSTANT = {
    ("an array", "count"): RIGHT, ("an array", "zcount"): STOPS, ("rows", "count"): ("FAILURE", "SUCCESS"), ("rows", "zcount"): STOPS,
    ("rows of a type with a name", "count"): ("FAILURE", "SUCCESS"),
    ("a member", "count"): STOPS, ("a member", "zcount"): STOPS, ("a type name", "count"): STOPS, ("a type name", "zcount"): STOPS,
}


@pytest.mark.parametrize("name, constant", sorted(RAW_WITH_A_CONSTANT))
def test_the_value_of_a_constant_variable_is_written_as_the_length(tmp_path, name, constant):
    text = program(*CONSTANTS[name]).replace("KEY", constant)
    assert judged(tmp_path, text) == RAW_WITH_A_CONSTANT[name, constant]
    assert judged(tmp_path, converted(tmp_path, text)) == RIGHT


def test_only_a_length_that_names_a_constant_variable_is_changed(tmp_path):
    text = f"{START}static const int count = 3; enum {{ MANY = 4 }}; int t[MANY], u[2][sizeof count * 2], w[MANY + 1][2]; int f(int count) {{ return t[count]; }}\n"
    assert converted(tmp_path, text) == text
    problem = checked_text(tmp_path, f"{START}static const long count = 3; static int (*rows)[count];\n", ()).text
    assert is_misread_at(problem, 3, LENGTH_OF_A_VARIABLE.format(name="count")), problem


CALLED, TEXT = "    unsigned total = w_tally(", "    const long length = count;\n    LEANC_ASSUME(length > 0);\n    char text[length];\n    for (long i = 0; i < length; i++) {\n        text[i] = 1;\n    }\n"
CLAIMS = {
    "right": ("    if (length == 4) {\n        text[2] = 5;\n    }\n    for (long i = 0; i < length; i++) {\n        assert(text[i] == (length == 4 && i == 2 ? 5 : 1));\n    }\n", Outcome.PASS),
    "wrong": ("    if (length == 4) {\n        text[2] = 5;\n    }\n    for (long i = 0; i < length; i++) {\n        assert(text[i] == 1);\n    }\n", Outcome.FAIL),
    "its size": ("    assert(sizeof text == (size_t)length);\n", Outcome.INCONCLUSIVE),
}


@pytest.mark.usefixtures("needs_layout_tools")
@pytest.mark.parametrize("claim", sorted(CLAIMS))
def test_the_gate_judges_a_harness_with_a_variable_length(tmp_path, claim):
    claimed, outcome = CLAIMS[claim]
    result = run_cbmc(layout_project(tmp_path, source=tally_source(""), harness=HARNESS.replace(CALLED, f"{TEXT}{claimed}{CALLED}")))
    assert result.outcome is outcome, result.summary
    assert (SHOWN_SIZE.format(code="sizeof text") in result.summary) is (outcome is Outcome.INCONCLUSIVE)


IN_A_LOOP = "    for (int length = 3, text[length]; length > 0; length = 0) {\n        text[2] = 5;\n        assert(text[2] == 5);\n    }\n"


@pytest.mark.usefixtures("needs_layout_tools")
@pytest.mark.parametrize("declared, outcome", [
    ("    int length = 3, text[length];\n    text[2] = 5;\n    assert(text[2] == 5);\n", Outcome.PASS),
    ("    long length = 3;\n    int last = length--, text[length];\n    text[2] = 5;\n    assert(last == 3);\n", Outcome.FAIL),
    (IN_A_LOOP, Outcome.INCONCLUSIVE),
])
def test_the_gate_judges_an_array_that_shares_its_declaration(tmp_path, declared, outcome):
    result = run_cbmc(layout_project(tmp_path, source=tally_source(""), harness=HARNESS.replace(CALLED, f"{declared}{CALLED}")))
    assert result.outcome is outcome and bool(result.failures) is (outcome is Outcome.FAIL), result.summary
    assert (SHARED_DECLARATION.format(array="text") in result.summary) is (outcome is Outcome.INCONCLUSIVE)


COUNTDOWN_SOURCE = """#include "tally.h"
int tally_below(const int *a, int n, int x)
{
    int left = n;
    while (left > 0) { left--; }
    return a && x ? 0 : 1;
}
"""
COUNTDOWN = {"file": "src/tally.c", "line": 5, "invariant": ["left <= n", "0 <= left || left == n"], "assigns": ["left"], "decreases": "left"}
TEXT_IN_THE_HARNESS = "const long length = nondet_int();\nLEANC_ASSUME(length > 1 && length < 9);\nchar text[length];\ntext[1] = nondet_int();\nchar was = text[1];\n"


@pytest.mark.usefixtures("needs_toolchain")
@pytest.mark.parametrize("kind, outcome", [("int", Outcome.PASS), ("__typeof__(0)", Outcome.INCONCLUSIVE)])
def test_the_inductive_gate_judges_an_array_that_shares_its_declaration(tmp_path, kind, outcome):
    result = inductive_outcome(tmp_path, COUNTDOWN_SOURCE, COUNTDOWN, in_the_harness=f"{kind} length = 3, text[length];\ntext[2] = 1;\n")
    assert result.outcome is outcome, result.summary
    assert (SHARED_DECLARATION.format(array="text") in result.summary) is (outcome is Outcome.INCONCLUSIVE)


@pytest.mark.usefixtures("needs_toolchain")
@pytest.mark.parametrize("claim, outcome", [("text[1] == was", Outcome.PASS), ("text[1] == 1", Outcome.INCONCLUSIVE)])
def test_the_inductive_gate_reads_the_element_that_was_stored(tmp_path, claim, outcome):
    in_the_harness = f"{TEXT_IN_THE_HARNESS}if (length == 4) {{ assert({claim}); }}\n"
    result = inductive_outcome(tmp_path, COUNTDOWN_SOURCE, COUNTDOWN, in_the_harness=in_the_harness)
    assert result.outcome is outcome, result.summary
