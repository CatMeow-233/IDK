from __future__ import annotations

import pytest
from contracted_loops_support import FUNCTION, checked, function
from inductive_gate_support import codes
from inductive_soundness_support import only_codes

from leanc.foundation.reasons import Reason
from leanc.foundation.status import Outcome

TURNS = ("for (int i = 0; i < n; i++)", ["0 <= i", "i <= n"], ["i"], "n - i")
OTHER = "int other(const int *a, int n);\n"


def _turns(invariant: list[str], assigns: list[str]) -> tuple:
    return (TURNS[0], [*TURNS[1], *invariant], ["i", *assigns], TURNS[3])


@pytest.mark.parametrize("name", ["lean_c_front", "lean_c_any", "Lean_C_x"])
def test_a_name_of_the_inserted_code_is_refused_in_editable_code(tmp_path, needs_cbmc, name):
    body = f"int {name} = 0;\nfor (int i = 0; i < n; i++) {{\n    for (int j = 0; j < 2; j++) {{\n        if (a[i] == x) {name} = 1;\n    }}\n}}\nreturn {name};"
    loops = [_turns([f"{name} == 0"], [name]), ("for (int j = 0", ["0 <= j", "j <= 2"], ["j", name], "2 - j")]
    result = checked(tmp_path, function(body), [] if name.startswith("lean") else loops, "c == 0")
    assert result.outcome is Outcome.ERROR and f"src/tally.c:4: {name} uses the lean_c_ prefix reserved" in result.summary


WALKS = f"""static int walk(int n)
{{
    int i = 0;
    while (i < n) {{
        i++;
    }}
    return (int)sizeof(__func__);
}}
{FUNCTION} {{ return walk(n) + other(a, n); }}
"""
WALKS_TOO = "static int walk(int n) { return n - n; }\nint other(const int *a, int n) { return walk(n); }\n"


@pytest.mark.parametrize("claim, outcome", [("c == 5", Outcome.PASS), ("c != 5", Outcome.INCONCLUSIVE)])
def test_a_function_with_its_own_name_in_the_code_keeps_it(tmp_path, needs_cbmc, claim, outcome):
    result = checked(tmp_path, WALKS, [("while (i < n)", TURNS[1], ["i"], "n - i")], claim, header=OTHER, second=(WALKS_TOO, []))
    assert result.outcome is outcome, result.summary


BY_VALUE = "enum kind { WHOLE, REAL };\nstruct value { enum kind kind; union { int whole; float real; } as; };\nstruct value made(int n);\n"
TOTAL = f"""struct value made(int n) {{ struct value v = {{WHOLE, {{.whole = n}}}}; return v; }}
static int total(struct value v, int n)
{{
    int s = 0;
    for (int i = 0; i < n; i++) {{
        s += v.kind == WHOLE;
    }}
    return s;
}}
{FUNCTION} {{ return total(made(x), n); }}
"""
COUNTS = _turns(["0 <= s", "s <= i"], ["s"])


def test_a_struct_with_an_unnamed_member_that_a_header_shares_is_passed_by_value(tmp_path, needs_cbmc):
    right, wrong = (checked(tmp_path / str(at), TOTAL, [COUNTS], claim, header=BY_VALUE) for at, claim in enumerate(["0 <= c && c <= 4", "0 <= c && c <= 3"]))
    assert right.outcome is Outcome.PASS, right.summary
    assert only_codes(wrong) == {Reason.PROPERTY_UNPROVED}


A_TABLE = "struct value { int kind; union { int whole; float real; } as; };\nextern struct value list[4];\nint other(const int *a, int n);\n"
FILLED = f"""struct value list[4];
{FUNCTION}
{{
    for (int i = 0; i < n; i++) {{
        list[i].kind = a[i] & 1;
    }}
    return other(a, n);
}}
"""
READ = """int other(const int *a, int n)
{
    int s = 0;
    for (int i = 0; i < n; i++) {
        s += list[i].kind == 1;
    }
    return s;
}
"""


def test_an_object_with_an_unnamed_member_is_one_object_for_two_files(tmp_path, needs_cbmc):
    result = checked(tmp_path, FILLED, [_turns([], ["list"])], "0 <= c && c <= 4", header=A_TABLE, second=(READ, [COUNTS]))
    assert result.outcome is Outcome.PASS, result.summary


KEEPS = """{types}
{head}
{{
    struct list one = {{0}}, *p = &one;
    for (int i = 0; i < n; i++) {{
        p->last{last} = a[i] & {most};
    }}
    int own = p->last{last};
    return own{more};
}}
"""
MEANINGS = {
    "a type name": ("typedef int num;\nstruct list { num first, last; };", "typedef long num;\nstruct list { num first, last; };", ""),
    "a type name of an unnamed struct": (
        "typedef struct { int v; } node;\nstruct list { node *next, last; };", "typedef struct { short w; int v; } node;\nstruct list { node *next, last; };", ".v",
    ),
    "a tag and a type name": (
        "typedef struct node { int v; } node;\nstruct list { node *next, last; };", "typedef struct node { short w; int v; } node;\nstruct list { node *next, last; };", ".v",
    ),
    "a struct inside another one": ("struct in { int v; };\nstruct list { struct in last; };", "struct in { int v, w; };\nstruct list { struct in last; };", ".v"),
}


def _with_two_meanings(tmp_path, name: str, claim: str, more: str = ""):
    *types, last = MEANINGS[name]
    first, second = (
        KEEPS.format(types=types[at] + more, head=head, last=last, most=most, more=add)
        for at, (head, most, add) in enumerate([(FUNCTION, 7, " + other(a, n)"), ("int other(const int *a, int n)", 3, "")])
    )
    loops = [[_turns([f"0 <= p->last{last}", f"p->last{last} <= {most}"], [f"p->last{last}"])] for most in (7, 3)]
    return checked(tmp_path, first, loops[0], claim, header=OTHER, second=(second, loops[1]))


@pytest.mark.parametrize("name", MEANINGS)
def test_two_files_may_give_a_type_name_two_meanings(tmp_path, needs_cbmc, name):
    right, wrong = (_with_two_meanings(tmp_path / str(at), name, claim) for at, claim in enumerate(["0 <= c && c <= 10", "0 <= c && c <= 7"]))
    assert right.outcome is Outcome.PASS, right.summary
    assert only_codes(wrong) == {Reason.PROPERTY_UNPROVED}, wrong.summary


def test_a_type_name_that_is_also_another_name_is_told_with_the_way_out(tmp_path, needs_cbmc):
    result = _with_two_meanings(tmp_path, "a type name", "0 <= c && c <= 10", "\nstruct other { int num; };")
    assert result.outcome is Outcome.ERROR
    assert "src/second.c and another file use the type name num for two types" in result.summary and result.summary.endswith("rename the type in one of the files)")


IN_A_TYPEOF = f"""static int kept;
{FUNCTION}
{{
    __typeof__(kept) old = 3;
    kept = 0;
    for (int i = 0; i < n; i++) {{
        kept = a[i] & 7;
    }}
    return kept + old + (x - x);
}}
"""


def test_a_name_that_also_stands_in_a_typeof_stays(tmp_path, needs_cbmc):
    second = ("static int kept(int n) { return n; }\nint other(const int *a, int n) { return kept(n); }\n", [])
    result = checked(tmp_path, IN_A_TYPEOF, [_turns(["0 <= kept", "kept <= 7"], ["kept"])], "3 <= c && c <= 10", header=OTHER, second=second)
    assert result.outcome is Outcome.PASS, result.summary


RENAMED = f"""struct cell {{ int v; }};
static int kept;
static int walk(int n, const int *a)
{{
    static const int step[2] = {{1, 2}};
    struct cell c = {{0}}, *p = &c;
    for (int i = 0; i < n; i++) {{
        kept = a[i] & 7;
        p->v = step[i];
    }}
    return p->v;
}}
{FUNCTION} {{ return walk(n, a) + other(a, n); }}
"""
RENAMED_TOO = "struct cell { short w; };\nstatic struct cell one;\nstatic int kept = 2;\nstatic int walk(int n) { one.w = 1; return n + kept; }\nint other(const int *a, int n) { return walk(n); }\n"


def test_messages_name_what_the_code_names(tmp_path, needs_cbmc):
    loop = _turns(["kept >= 0 || kept < 0", "p->v >= 0 || p->v < 0"], ["p->v"])
    result = checked(tmp_path, RENAMED, [loop], "c == 0", header=OTHER, second=(RENAMED_TOO, []))
    assert result.outcome is Outcome.INCONCLUSIVE and Reason.INDUCTIVE_STEP_FAILED in codes(result)
    told = result.model_copy(update={"details": {key: value for key, value in result.details.items() if key not in ("argv", "raw")}}).model_dump_json(exclude={"invocations"})
    assert "_in_" not in told.replace("_in_source", "")
    assert "Check that kept is assignable" in result.summary
    in_the_file = [failure for failure in result.failures if failure.description == "Check that kept is assignable"]
    assert {(failure.location.function, failure.property_id.split(".")[0]) for failure in in_the_file} == {("walk", "walk")}


BUMPS = f"static int bump(int k, int *at) {{ *at = k; return k + 1; }}\n{FUNCTION} {{ int at = 0, r = bump(0, &at) - 1; return r + other(a, n); }}\n"
BUMPS_TOO = """static int bump(int k, int *at)
{
    int j = 2;
    while (j > 0) {
        *at = (*at + 1) % 10;
        if (k != 100) break;
        j--;
    }
    return k;
}
int other(const int *a, int n)
{
    int s = 0, at = 0;
    s = bump(100, &at) & 1;
    at = 0;
    for (int i = 0; i < n; i++) {
        s = bump(i, &at) & 1;
    }
    return at + (s - s);
}
"""


def test_a_renamed_function_that_a_loop_runs_compares_its_entries(tmp_path, needs_cbmc):
    of_the_function = ("while (j > 0)", ["0 <= j", "j <= 2", "0 <= *at", "*at <= 9"], ["j", "*at"], "j")
    results = [
        checked(tmp_path / str(at), BUMPS, [], claim, header=OTHER, second=(BUMPS_TOO, [of_the_function, _turns(["0 <= s", "s <= 1", *invariant], ["s", *assigns])]))
        for at, (claim, invariant, assigns) in enumerate([("c <= 1", [], []), ("0 <= c && c <= 9", ["0 <= at", "at <= 9"], ["at"])])
    ]
    assert results[0].outcome is Outcome.INCONCLUSIVE and "this loop lists *at, and the assigns clause of the loop around it, or of a loop that calls bump()" in results[0].summary
    assert results[1].outcome is Outcome.PASS, results[1].summary


TWICE = f"""static int kept[2];
{FUNCTION}
{{
    const int *p = kept;
    int i = 0, two;
    kept[1] = 5;
    while (i < n) {{
        p = kept + 1;
        i++;
    }}
    int one = *p;
    kept[n > 0] = 9;
    two = *p;
    return two - one;
}}
"""


def test_two_reads_beside_a_write_to_a_renamed_object_are_found(tmp_path, needs_cbmc):
    second = ("static int kept;\nint other(const int *a, int n) { kept = n; return kept; }\n", [])
    loop = ("while (i < n)", [*TURNS[1], "p == kept + (i > 0)", "kept[1] == 5"], ["i", "p"], "n - i")
    result = checked(tmp_path, TWICE, [loop], "c == 0", header=OTHER, second=second)
    assert result.outcome is Outcome.INCONCLUSIVE and "CBMC can answer two reads through a pointer" in result.summary
