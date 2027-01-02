from __future__ import annotations

import pytest
from clang_tree_support import syntax_tree
from contracted_loops_support import FUNCTION, HARNESS, checked, function
from inductive_gate_support import codes

from leanc.backends.inductive.remedies import NOT_LISTED_AS_A_WHOLE
from leanc.foundation.reasons import Reason
from leanc.foundation.status import Outcome
from leanc.rules.bit_field_writes import written_with_their_structs
from leanc.rules.clang_nodes import Unit
from leanc.rules.clang_tree import wrapped

WHOLE = "({{ __auto_type lean_c_whole = {}); *lean_c_whole = *lean_c_whole; lean_c_whole; }})"
FIELDS = {
    "unsigned f : 4; unsigned rest : 8;": False,
    "unsigned front : 4; unsigned f : 4;": False,
    "unsigned front : 4; unsigned f : 5;": True,
    "unsigned front : 4; unsigned f : 8; unsigned rest : 20;": True,
    "unsigned front : 4; unsigned f : 28;": False,
    "unsigned front : 12; unsigned f : 12;": False,
    "unsigned front : 12; unsigned f : 5;": True,
    "unsigned front : 4; char other; unsigned f : 8;": False,
    "unsigned front : 4; unsigned : 0; unsigned f : 8;": False,
    "unsigned front : 4; unsigned : 3; unsigned f : 2;": True,
    "unsigned front : 7; _Bool f : 1;": False,
    "unsigned char front : 5; unsigned char f : 5;": True,
    "unsigned char f; unsigned front : 5;": False,
}


def written(tmp_path, members: str, body: str, *, run: tuple[str, ...] = ("g",), head: str = "struct s") -> str:
    text = f"{head} {{ {members} }};\nint next(void);\nvoid g({head} *p, {head} q, {head} *(*of)(int), int i)\n{{\n    {body}\n}}\n"
    wraps = written_with_their_structs(Unit("t.c", syntax_tree(tmp_path, text, "t.c")), run)
    return wrapped(text, wraps).split("{\n    ")[1].removesuffix("\n}\n")


@pytest.mark.parametrize("members", FIELDS)
def test_a_field_that_can_lie_in_one_more_byte_is_written_with_its_struct(tmp_path, members):
    assert written(tmp_path, members, "p->f = 1;") == (f"{WHOLE.format('&*(p')}->f = 1;" if FIELDS[members] else "p->f = 1;")


CROSSING = "unsigned front : 4; unsigned f : 8;"
WAYS = {
    "q.f++;": f"(*{WHOLE.format('&(q')}).f++;",
    "--(*p).f;": f"--(*{WHOLE.format('&((*p)')}).f;",
    "of(i)->f |= 3;": f"{WHOLE.format('&*(of(i)')}->f |= 3;",
    "(p[i++].f) = 1;": f"((*{WHOLE.format('&(p[i++]')}).f) = 1;",
    "__extension__ p->f += next();": f"__extension__ {WHOLE.format('&*(p')}->f += next();",
    "i = p->f + (int)sizeof(p->f = 1);": "i = p->f + (int)sizeof(p->f = 1);",
    "*p = q; p->front = 1;": "*p = q; p->front = 1;",
}


@pytest.mark.parametrize("body", WAYS)
def test_every_way_to_write_the_field_writes_the_struct(tmp_path, body):
    assert written(tmp_path, CROSSING, body) == WAYS[body]


def test_a_field_of_an_unnamed_member_is_written_with_the_named_struct_around_it(tmp_path):
    members = f"union {{ struct {{ {CROSSING} }}; unsigned raw; }}; int n;"
    assert written(tmp_path, members, "p->f = 1; q.f = 2;") == f"{WHOLE.format('&*(p')}->f = 1; (*{WHOLE.format('&(q')}).f = 2;"


def test_a_field_of_a_union_begins_a_byte(tmp_path):
    assert written(tmp_path, CROSSING, "p->f = 1;", head="union s") == "p->f = 1;"


def test_a_function_without_a_loop_that_no_loop_runs_stays(tmp_path):
    assert written(tmp_path, CROSSING, "p->f = 1;", run=()) == "p->f = 1;"
    assert WHOLE.format("&*(p") in written(tmp_path, CROSSING, "while (i--) p->f = 1;", run=())


STATE = "struct state { unsigned mode : 4; unsigned level : 8; unsigned rest : 20; };\nunion word { struct state s; unsigned char first; unsigned raw; };\nextern void (*hook)(union word *);\n"
RAISED = """union word w = {.raw = 0}, *p = &w;
for (int i = 0; i < n; i++) {
    if (a[i] == x && i > 2) CHANGE
}
return (int)w.s.level >> 4;"""
SETS = "static void set(union word *w) { w->s.level = 240; }\n"
TURNS = ("for (int i = 0", ["0 <= i", "i <= n"])
CHANGES = {"p->s.level = 240;": "", "w.s.level |= 240u;": "", "set(p);": SETS}


def _raised(tmp_path, change: str, entry: str, claim: str):
    return checked(tmp_path, CHANGES[change] + function(RAISED.replace("CHANGE", change)), [(*TURNS, ["i", entry], "n - i")], claim, header=STATE)


@pytest.mark.parametrize("change", CHANGES)
@pytest.mark.parametrize("entry", ["w.first", "__CPROVER_object_upto(p, 1)"])
def test_the_second_byte_of_a_bit_field_must_be_in_the_clause(tmp_path, needs_cbmc, change, entry):
    result = _raised(tmp_path, change, entry, "c == 0")
    assert result.outcome is Outcome.INCONCLUSIVE and codes(result) == [Reason.INDUCTIVE_STEP_FAILED]
    assert NOT_LISTED_AS_A_WHOLE in result.summary


@pytest.mark.parametrize("change", CHANGES)
def test_a_clause_with_every_byte_of_the_field_is_accepted(tmp_path, needs_cbmc, change):
    for at, entry in enumerate(["w.raw", "w", "p->s"]):
        result = _raised(tmp_path / str(at), change, entry, "0 <= c && c <= 15")
        assert result.outcome is Outcome.PASS, result.summary


def test_a_field_that_the_harness_writes_is_compared_too(tmp_path, needs_cbmc):
    source = "void (*hook)(union word *);\n" + function(RAISED.replace("CHANGE", "hook(p);"))
    harness = HARNESS.replace("int main(void)", f"{SETS}int main(void)").replace("    LEANC_ASSUME", "    hook = set;\n    LEANC_ASSUME")
    missing, complete = (
        checked(tmp_path / str(at), source, [(*TURNS, ["i", entry], "n - i")], claim, header=STATE, harness=harness)
        for at, (entry, claim) in enumerate([("w.first", "c == 0"), ("w", "0 <= c && c <= 15")])
    )
    assert missing.outcome is Outcome.INCONCLUSIVE and Reason.INDUCTIVE_STEP_FAILED in codes(missing), missing.summary
    assert complete.outcome is Outcome.PASS, complete.summary


DATES = f"""struct date {{ unsigned day : 5; unsigned month : 4; unsigned year : 23; int kept; }};
{FUNCTION}
{{
    struct date list[4] = {{{{0}}}};
    int k = 0;
    while (k < n) {{
        struct date *d = &list[k];
        d->day = (unsigned)a[k] & 31u;
        d->month = 3;
        d->month++;
        ++list[k].month;
        list[k++].month += 1u;
    }}
    return (int)list[0].month + (x - x);
}}
"""


@pytest.mark.parametrize("claim, outcome", [("0 <= c && c <= 15", Outcome.PASS), ("c == 6", Outcome.INCONCLUSIVE)])
def test_an_ordinary_loop_over_dates_is_proved(tmp_path, needs_cbmc, claim, outcome):
    loop = ("while (k < n)", ["0 <= k", "k <= n", "list[0].kept == 0"], ["k", "list"], "n - k")
    result = checked(tmp_path, DATES, [loop], claim)
    assert result.outcome is outcome, result.summary
