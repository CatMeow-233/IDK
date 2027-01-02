from __future__ import annotations

import pytest
from contracted_loops_support import FUNCTION, HARNESS, checked, function
from inductive_gate_support import codes

from leanc.backends.inductive.harness_calls import MAIN_WITH_PARAMETERS
from leanc.backends.inductive.linked_program import MORE_ARGUMENTS
from leanc.backends.inductive.remedies import LOOPS_IN_THE_LIBRARY, NO_ALLOCATION
from leanc.backends.inductive.scope import LIBRARY_LOOP_MODELS
from leanc.foundation.reasons import Reason
from leanc.foundation.status import Outcome

COUNTED = ("for (int i = 0; i < n; i++)", ["0 <= i", "i <= n"], ["i"], "n - i")
TABLE = """static const int days[] = {1, 2, 4, 8};
static const int most = 8;
int total = 0;
for (int i = 0; i < n; i++) {
    total += days[i] < most ? days[i] : most;
}
return total + KEPT;"""
OF_THE_TABLE = (COUNTED[0], [*COUNTED[1], "0 <= total", "total <= 8 * i", "days[3] == 8", "most == 8"], ["i", "total"], "n - i")
KEEPS_THE_TABLE = "static int sum(const int *of) { return of[0] + of[3]; }\n"


@pytest.mark.parametrize("kept", ["0", "sum(days) - 9", "(int)sizeof(days) - 16"])
def test_a_constant_table_of_the_function_keeps_its_values_through_a_loop(tmp_path, needs_cbmc, kept):
    result = checked(tmp_path, KEEPS_THE_TABLE + function(TABLE.replace("KEPT", kept)), [OF_THE_TABLE], "0 <= c && c <= 32")
    assert result.outcome is Outcome.PASS, result.summary


def test_a_table_of_a_type_of_the_function_is_named_with_the_way_out(tmp_path, needs_cbmc):
    text = TABLE.replace("static const int days[] = {1, 2, 4, 8};", "struct day { int n; };\nstatic const struct day days[] = {{1}, {2}, {4}, {8}};").replace("days[i]", "days[i].n")
    loop = (OF_THE_TABLE[0], [text for text in OF_THE_TABLE[1] if "days" not in text], *OF_THE_TABLE[2:])
    result = checked(tmp_path, function(text.replace("KEPT", "0")), [loop], "0 <= c && c <= 32")
    assert result.outcome is Outcome.INCONCLUSIVE and "days at src/tally.c:5 included; declare days at file scope" in result.summary


KEEP = "static int kept;\n"
FIRST = KEEP + "static int walk(const int *a, int n)\n{\n    for (int i = 0; i < n; i++) {\n        kept = a[i] & 7;\n    }\n    return kept;\n}\n"
FIRST += function("kept = 0;\nint first = walk(a, n);\nreturn x > 0 ? first : other(a, n);")
SECOND = KEEP + "static int walk(const int *a, int n)\n{\n    int i = 0;\n    kept = 0;\n    while (i < n) {\n        kept = a[i] & 5;\n        i++;\n    }\n    return kept;\n}\nint other(const int *a, int n) { return walk(a, n); }\n"
OF_WALK = (COUNTED[0], [*COUNTED[1], "0 <= kept", "kept <= 7"], ["i", "kept"], "n - i")
OF_THE_OTHER = ("while (i < n)", [*COUNTED[1], "0 <= kept", "kept <= 5"], ["i", "kept"], "n - i")
OTHER = "int other(const int *a, int n);\n"


@pytest.mark.parametrize("second, loops", [(SECOND, [OF_THE_OTHER]), (KEEP + "static int walk(const int *a, int i) { kept = a[0] & 5; return kept + (i - i); }\nint other(const int *a, int n) { return walk(a, n); }\n", [])])
def test_static_names_that_two_files_share_are_kept_apart(tmp_path, needs_cbmc, second, loops):
    right, wrong = (checked(tmp_path / str(at), FIRST, [OF_WALK], claim, header=OTHER, second=(second, loops)) for at, claim in enumerate(["0 <= c && c <= (x > 0 ? 7 : 5)", "0 <= c && c <= 5"]))
    assert right.outcome is Outcome.PASS, right.summary
    assert wrong.outcome is Outcome.INCONCLUSIVE and codes(wrong) == [Reason.PROPERTY_UNPROVED]


NODES = [
    f"struct node {{ {members} }};\n{head}\n{{\n    struct node one = {{0}}, *p = &one;\n    for (int i = 0; i < n; i++) {{\n        p->len = a[i] & {mask};\n    }}\n{end}\n}}\n"
    for members, head, mask, end in (
        ("int len; int other;", FUNCTION, 7, "    int first = p->len;\n    return x > 0 ? first : other(a, n);"),
        ("short pad; int far; short len;", "int other(const int *a, int n)", 5, "    return p->len;"),
    )
]
OF_A_NODE = (COUNTED[0], [*COUNTED[1], "0 <= p->len", "p->len <= 7"], ["i", "p->len"], "n - i")


def test_structs_of_one_name_in_two_files_are_kept_apart(tmp_path, needs_cbmc):
    result = checked(tmp_path, NODES[0], [OF_A_NODE], "0 <= c && c <= 7", header=OTHER, second=(NODES[1], [OF_A_NODE]))
    assert result.outcome is Outcome.PASS, result.summary


def test_a_static_name_that_is_also_a_parameter_is_named_with_the_way_out(tmp_path, needs_cbmc):
    first, second = (text + f"int unused{at}(int kept) {{ return kept; }}\n" for at, text in enumerate([FIRST, SECOND]))
    result = checked(tmp_path, first, [OF_WALK], "0 <= c", header=OTHER, second=(second, [OF_THE_OTHER]))
    assert result.outcome is Outcome.INCONCLUSIVE
    assert "src/tally.c and src/second.c both have a function or an object named kept" in result.summary


LOOPS = {
    "a block of each turn": (
        "int last = 0;\nfor (int i = 0; i < n; i++) {\n    int *p = malloc(4);\n    if (p != NULL) { *p = a[i] & 7; last = *p; }\n    free(p);\n}\nreturn last;",
        (COUNTED[0], [*COUNTED[1], "0 <= last", "last <= 7"], ["i", "last"], "n - i"), "0 <= c && c <= 7", NO_ALLOCATION,
    ),
    "a bool": (
        "_Bool found = 0;\nfor (int i = 0; i < n; i++) { found = found || a[i] == x; }\nreturn found;", (*COUNTED[:2], ["i", "found"], "n - i"), "c == 0 || c == 1",
        "after the loop at src/tally.c:6 CBMC gives the _Bool found any value from 0 to 255; if the claim or an invariant needs a truth value, add "
        "`found == 0 || found == 1` to the invariant",
    ),
}


@pytest.mark.parametrize("name", LOOPS)
def test_a_loop_that_cbmc_cannot_prove_is_told_the_way_out(tmp_path, needs_cbmc, name):
    body, loop, claim, remedy = LOOPS[name]
    result = checked(tmp_path, "#include <stdlib.h>\n" + function(body), [loop], claim)
    assert result.outcome is Outcome.INCONCLUSIVE and result.summary.count(remedy) == 1


def test_a_bool_with_a_bound_is_proved(tmp_path, needs_cbmc):
    body, (head, invariant, *rest), claim, _ = LOOPS["a bool"]
    result = checked(tmp_path, function(body), [(head, [*invariant, "found == 0 || found == 1"], *rest)], claim)
    assert result.outcome is Outcome.PASS, result.summary


ON_THE_WAY_OUT = """int best = 0;
for (int i = 0; i < n; i++) {
    for (int j = 0; j < n; j++) {
        int rest = a[j] & 15;
        if (rest > i) { rest = rest - i; best = rest; break; }
    }
}
return best;"""


def test_a_variable_that_changes_on_the_way_out_of_an_inner_loop_is_named(tmp_path, needs_cbmc):
    loops = [
        (COUNTED[0], [*COUNTED[1], "0 <= best", "best <= 15"], ["i", "best"], "n - i"),
        ("for (int j = 0", ["0 <= j", "j <= n", "0 <= best", "best <= 15"], ["j", "best"], "n - j"),
    ]
    result = checked(tmp_path, function(ON_THE_WAY_OUT), loops, "0 <= c && c <= 15")
    assert result.outcome is Outcome.INCONCLUSIVE
    assert result.summary.count("rest is declared in the body of a contracted loop and changed after the test that leaves the loop") == 1


def test_a_function_that_calls_itself_from_a_loop_is_named(tmp_path, needs_cbmc):
    routes = "static int routes(int n, int depth)\n{\n    int ways = 0;\n    if (depth == 0) return 1;\n    for (int i = 0; i < n; i++) {\n        ways = (ways + routes(n, depth - 1)) & 63;\n    }\n    return ways;\n}\n"
    loop = (COUNTED[0], [*COUNTED[1], "0 <= ways", "ways <= 63"], ["i", "ways"], "n - i")
    constant = checked(tmp_path, routes + function("return routes(n, 2) + (x - x) + (a[0] - a[0]);"), [loop], "0 <= c && c <= 63")
    assert constant.outcome is Outcome.INCONCLUSIVE and Reason.SUSPECTED_NON_TERMINATION in codes(constant)
    assert "routes() may call itself from this loop" in constant.summary and "let the harness choose the depth" in constant.summary


MARK = "static void mark(int *seen, ...) { *seen = 1; }\n"
MARKS = "int seen = 0;\nfor (int i = 0; i < n; i++) { if (a[i] == x) CALL; }\nreturn seen;"
CALLS = {
    "a closing null": (MARK, "mark(&seen, (void *)0)"),
    "a zero": (MARK, "mark(&seen, 0L)"),
    "a number": (MARK, "mark(&seen, i)"),
    "a floating number": (MARK, "mark(&seen, 1.5)"),
    "a pointer to the function": (MARK + "static void (*const marker)(int *, ...) = mark;\n", "marker(&seen, (void *)0)"),
}


@pytest.mark.parametrize("name", CALLS)
def test_a_call_with_more_arguments_than_the_function_declares_gives_no_verdict(tmp_path, needs_cbmc, name):
    helpers, call = CALLS[name]
    for number, listed in enumerate((["i"], ["i", "seen"])):
        result = checked(tmp_path / str(number), helpers + function(MARKS.replace("CALL", call)), [(*COUNTED[:2], listed, "n - i")], "c == 0")
        assert result.outcome is Outcome.INCONCLUSIVE and codes(result) == [Reason.GATE_INCONCLUSIVE]
        assert result.summary.startswith(MORE_ARGUMENTS) and "tally_below() calls mark(), which declares 1" in result.summary


@pytest.mark.parametrize("call", ["mark(&seen)", "note(\"found\", i, (void *)0)"])
def test_a_call_whose_missing_list_changes_nothing_is_checked(tmp_path, needs_cbmc, call):
    note = "static void note(const char *format, ...) { (void)format; }\n"
    result = checked(tmp_path, note + MARK + function(MARKS.replace("CALL", call)), [(*COUNTED[:2], ["i", "seen"], "n - i")], "c <= 1 || c > 1")
    assert result.outcome is Outcome.PASS, result.summary


def test_a_main_with_parameters_is_told_what_to_write(tmp_path, needs_cbmc):
    harness = HARNESS.replace("int main(void)", "int main(int argc, char **argv)").replace("int a[4]", "(void)argc; (void)argv; int a[4]")
    result = checked(tmp_path, function("return n;"), [], "c == n", harness=harness)
    assert result.outcome is Outcome.ERROR and MAIN_WITH_PARAMETERS in result.summary


TEXTS = "#include <string.h>\n#include <strings.h>\nstatic const char name[4] = \"red\";\n"
OF_THE_LIBRARY = {"strlen": "strlen(name)", "strchr": "strchr(name, 'e')", "strrchr": "strrchr(name, 'e')", **{name: f"{name}(to, name, 3)" for name in ("strncpy", "strncat")}}
OF_THE_LIBRARY |= {name: f"{name}(name, name, 3)" for name in ("strncmp", "strncasecmp")} | {name: f"{name}(name, name)" for name in ("strcmp", "strcasecmp")}
OF_THE_LIBRARY |= {name: f"{name}(to, name)" for name in ("strcpy", "strcat")}


@pytest.mark.parametrize("name", LIBRARY_LOOP_MODELS)
def test_a_library_function_with_a_loop_never_passes_and_names_the_way_out(tmp_path, needs_cbmc, name):
    body = f"static char to[8];\nto[0] = 0;\nint seen = 0;\nfor (int i = 0; i < n; i++) {{ seen = {OF_THE_LIBRARY[name]} != 0; }}\nreturn seen;"
    result = checked(tmp_path, TEXTS + function(body), [(*COUNTED[:2], ["i", "seen", "to"], "n - i")], "c == 0 || c != 0")
    assert result.outcome is Outcome.INCONCLUSIVE and LOOPS_IN_THE_LIBRARY.format(function=name) in result.summary, result.summary


@pytest.mark.parametrize("claim, outcome", [("<= 32", Outcome.PASS), ("<= 31", Outcome.INCONCLUSIVE)])
def test_the_claimed_call_may_stand_inside_the_assertion(tmp_path, needs_cbmc, claim, outcome):
    harness = HARNESS.replace("int c = tally_below(a, n, x);", "").replace("assert(CLAIM)", f"assert(tally_below(a, n, x) {claim})")
    loop = (COUNTED[0], [*COUNTED[1], "0 <= total", "total <= 8 * i"], ["i", "total"], "n - i")
    body = "int total = 0;\nfor (int i = 0; i < n; i++) { total += a[i] < 0 ? 0 : a[i] > 8 ? 8 : a[i]; }\nreturn total;"
    result = checked(tmp_path, function(body), [loop], "", harness=harness)
    assert result.outcome is outcome, result.summary
    assert outcome is Outcome.PASS or codes(result) == [Reason.PROPERTY_UNPROVED]
