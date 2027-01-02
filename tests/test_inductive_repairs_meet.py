from __future__ import annotations

import pytest
from contracted_loops_support import FUNCTION, HARNESS, checked, function
from inductive_soundness_support import only_codes

from leanc.backends.cbmc.assumptions import WITHOUT_A_CLAIM
from leanc.backends.cbmc.findings import WAYS_OUT
from leanc.backends.cbmc.insertions import Insertions, WholeProgram
from leanc.backends.cbmc.operand_conversions import ReadUnit
from leanc.backends.cbmc.properties import CLAIMS_DETAIL
from leanc.backends.inductive.linked_program import MORE_ARGUMENTS
from leanc.foundation.reasons import Reason
from leanc.foundation.status import Outcome
from leanc.rules.clang_tree import RefusedCode, Wrap
from leanc.rules.inserted_checks import COMMENT_START, MISSING_RETURN

pytestmark = pytest.mark.usefixtures("needs_cbmc", "needs_clang")

HEAD = "for (int i = 0; i < n; i++)"
OTHER = "int other(const int *a, int n);\n"
IN_THE_HEADER = "#define NDEBUG\n#include <assert.h>\n"
FIVE = "int five[2] = {5, x}, *q = n > 9 ? five : 0;"


def _turns(assigns: list[str], *invariant: str) -> tuple:
    return (HEAD, ["0 <= i", "i <= n", *invariant], ["i", *assigns], "n - i")


def _loop(body: str) -> str:
    return f"    for (int i = 0; i < n; i++) {{\n        {body}\n    }}\n"


BEHIND_A_WRITTEN_POINTER = {
    "a table of the function": (
        function(f"    {FIVE}\n    static const int steps[] = {{1, 2}};\n    int s = 0;\n{_loop('s += steps[a[i] & 1];')}    return s + (q != 0);"),
        _turns(["s"], "0 <= s", "s <= 2 * i"), None, "0 <= c && c <= 8", "0 <= c && c <= 7",
    ),
    "a bit-field in two bytes": (
        "struct f { unsigned a : 5, b : 6, c : 9; };\n"
        + function(f"    struct f f = {{1, 2, 3}};\n    {FIVE}\n{_loop('f.b = (unsigned)i;')}    return (int)f.c + (q != 0);"),
        _turns(["f"], "f.c == 3"), None, "c == 3", "c != 3",
    ),
    "a private function of two files": (
        f"static int walk(int n, int x)\n{{\n    {FIVE}\n    int s = 0;\n{_loop('s += 1;')}    return s + (q != 0);\n}}\n{FUNCTION} {{ return walk(n, x) + other(a, n); }}\n",
        _turns(["s"], "s == i"), "static int walk(int n) { return n - n; }\nint other(const int *a, int n) { return walk(n); }\n", "c == n", "c != 4",
    ),
}


@pytest.mark.parametrize("name", BEHIND_A_WRITTEN_POINTER)
def test_a_name_for_a_loop_stands_behind_an_array_that_has_become_a_pointer(tmp_path, name):
    text, turns, second, *claims = BEHIND_A_WRITTEN_POINTER[name]
    header, other = ("", None) if second is None else (OTHER, (second, []))
    right, wrong = (checked(tmp_path / str(at), text, [turns], claim, header=header, second=other) for at, claim in enumerate(claims))
    assert right.outcome is Outcome.PASS, right.summary
    assert only_codes(wrong) == {Reason.PROPERTY_UNPROVED}, wrong.summary


MARKS = """static int marks[4];
{head}
{{
    marks[0] = marks[1] = marks[2] = marks[3] = 0;
{loop}    int own = marks[n - 1] * 0;
    return own + other(a, n);
}}
"""
WRITES = {
    "a division in place": "marks[a[i] & 3] /= 1.5f;",
    "an array beside a null pointer": "(n > 0 ? marks : 0)[a[i] & 3] = 7;",
    "a step": "marks[a[i] & 3] &= 7; marks[i] = 0; marks[i]++;",
}


@pytest.mark.parametrize("name", WRITES)
def test_code_that_is_written_again_has_the_new_name_of_a_private_object(tmp_path, name):
    second = "static int marks[4];\nint other(const int *a, int n) { marks[a[0] & 3] = n; return marks[a[0] & 3]; }\n"
    text = MARKS.format(head=FUNCTION, loop=_loop(WRITES[name]))
    result = checked(tmp_path, text, [_turns(["marks"])], "c == n", header=OTHER, second=(second, []))
    assert result.outcome is Outcome.PASS, result.summary


@pytest.mark.parametrize("kind, step", [("short", "seen++"), ("signed char", "seen--"), ("short", "++seen"), ("int", "seen+=0.5f")])
def test_a_step_directly_behind_the_new_name_of_a_private_object_is_kept(tmp_path, kind, step):
    second = f"static {kind} seen;\nint other(const int *a, int n) {{ seen = ({kind})(a[0] & 7); return seen; }}\n"
    text = f"static {kind} seen;\n" + function(f"    seen = 0;\n{_loop(f'{step};')}    int own = seen;\n    return own + other(a, n) * 0;")
    turns = _turns(["seen"], "-i <= seen", "seen <= i")
    right, wrong = (checked(tmp_path / str(at), text, [turns], claim, header=OTHER, second=(second, [])) for at, claim in enumerate(["-n <= c && c <= n", "c == 9"]))
    assert right.outcome is Outcome.PASS, right.summary
    assert only_codes(wrong) == {Reason.PROPERTY_UNPROVED}, wrong.summary


FIELDS = "struct f { unsigned a : 5, b : 6, c : 9; };\nstatic struct f kept;\n"
COPIED = """union word { int *p; double d; };
static int marks[4];
static int *copied(int *from, int *other) { union word a, b; a.p = from; b.p = other; b.d = a.d; return b.p; }
"""
TOGETHER = {
    "a private record with a field in two bytes": (
        FIELDS + function(f"    kept = (struct f){{1, 2, 3}};\n{_loop('kept.b = (unsigned)a[i] & 63; kept.b /= 2.0f;')}    int more = other(a, n);\n    return more + (kept.c == 3);"),
        _turns(["kept"], "kept.c == 3"), "struct g { int v; };\nstatic struct g kept;\nint other(const int *a, int n) { kept.v = n; return kept.v; }\n", "c == n + 1", "c == n",
    ),
    "a copied pointer into a private array": (
        COPIED + function(
            "    int *at = x == 7 ? copied(&marks[2], &marks[1]) : &marks[1];\n    marks[0] = marks[1] = marks[2] = marks[3] = 0;\n"
            f"{_loop('marks[i & 1] = 2;')}    *at = 5;\n    int more = other(a, n);\n    return more + (marks[x == 7 ? 2 : 1] == 5);"
        ),
        _turns(["marks"]), "static int marks[4];\nint other(const int *a, int n) { marks[n & 3] = a[0] * 0; return marks[n & 3] + n; }\n", "c == n + 1", "c == n",
    ),
    "a private name that two other files share": (
        "typedef unsigned level;\n" + function(f"    level s = 0;\n{_loop('s += (x ? a : 0) == 0 ? 1 : 1;')}    int seen = other(a, n);\n    return (int)s + seen;"),
        _turns(["s"], "s == (unsigned)i"), "int level;\nint third(void);\nint other(const int *a, int n) { level = a[0] & 1; return third() - level + (n > 9); }\n", "c == n", "c != 4",
    ),
}


@pytest.mark.parametrize("name", TOGETHER)
def test_names_of_their_own_stand_beside_the_other_insertions(tmp_path, name):
    text, turns, second, *claims = TOGETHER[name]
    shares = {"src/z.c": "extern int level;\nint third(void);\nint third(void) { return level; }\n"} if "level" in second else {}
    right, wrong = (checked(tmp_path / str(at), text, [turns], claim, header=OTHER, second=(second, []), more=shares) for at, claim in enumerate(claims))
    assert right.outcome is Outcome.PASS, right.summary
    assert only_codes(wrong) == {Reason.PROPERTY_UNPROVED}, wrong.summary


def test_a_name_that_would_land_in_code_that_another_rule_takes_out_is_refused():
    text = "int a(void) { return walk(3); }\n"
    taken_out = Insertions(statements=(Wrap(14, 29, COMMENT_START, " */ return 3;"),))
    with pytest.raises(RefusedCode, match="a name for a loop contract"):
        ReadUnit(text, inserted=taken_out).with_loop_names([Wrap(25, 25, "", "_in_a")], WholeProgram())


NODE = "struct node { int v; struct node *next; };\nint total(struct node *first);\n"
TOTAL = "#include \"tally.h\"\nint total(struct node *first) { return first->v + first->next->v; }\n"
OTHER_NODE = "struct node { short w, v; };\nint third(int n) { struct node m = {1, 2}; return m.w + m.v + n; }\n"
COUNTED = function(f"    struct node last = {{x & 7, 0}}, first = {{1, &last}};\n    int s = 0;\n{_loop('s += 1;')}    return s + total(&first);")


def test_a_struct_of_the_header_stays_one_type_beside_a_file_with_its_own_struct_of_that_name(tmp_path):
    files = {"src/b.c": TOTAL, "src/c.c": OTHER_NODE}
    right, wrong = (
        checked(tmp_path / str(at), COUNTED, [_turns(["s"], "s == i")], claim, header=NODE, more=files) for at, claim in enumerate(["1 <= c - n && c - n <= 8", "c - n <= 7"])
    )
    assert right.outcome is Outcome.PASS, right.summary
    assert only_codes(wrong) == {Reason.PROPERTY_UNPROVED}, wrong.summary


def test_a_struct_that_two_files_share_with_two_meanings_is_still_refused(tmp_path):
    text = f"struct node {{ int v, w; }};\nint both(struct node *n);\n{COUNTED.replace('last', 'more').replace('&more', '3').replace('total(', 'both(')}".replace("struct node more = {x & 7, 0}, ", "struct node ")
    result = checked(tmp_path, text, [_turns(["s"], "s == i")], "c - n == 3", more={"src/b.c": "struct node { int w, v; };\nint both(struct node *n) { return n->v; }\n"})
    assert result.outcome is Outcome.ERROR and "the members of struct node are not the same" in result.summary, result.summary


TABLE = "struct table { struct { int key, value; } items[4]; union { int whole; short half[2]; } marks[2]; int n; };\n"
IN_A_TABLE = function(f"    struct table t = {{0}};\n    t.n = n;\n{_loop('t.items[i].key = i; t.items[i].value = a[i] & 7;')}    return x > 0 ? t.n : 0;")


def test_a_struct_without_a_name_in_an_array_of_the_header_is_known_to_both_gates(tmp_path):
    turns = _turns(["t.items"], "t.n == n")
    right, wrong = (checked(tmp_path / str(at), IN_A_TABLE, [turns], claim, header=TABLE) for at, claim in enumerate(["0 <= c && c <= n", "c == n"]))
    assert right.outcome is Outcome.PASS, right.summary
    assert only_codes(wrong) == {Reason.PROPERTY_UNPROVED}, wrong.summary
    behind = IN_A_TABLE.replace("t.items[i].key = i;", "__typeof__(t.items[0]) *at = &t.items[i]; at->key = i;")
    assert checked(tmp_path / "behind", behind, [turns], "0 <= c && c <= n", header=TABLE).outcome is Outcome.PASS


PICKS = "struct two { int a, b; };\nstatic int pick(int n, ...) { return n & 1; }\n"


@pytest.mark.parametrize("argument, outcome", [
    ("0", Outcome.PASS), ("(void *)0", Outcome.PASS), ("a", Outcome.PASS), ("x > 3", Outcome.PASS),
    ("1.0f", Outcome.INCONCLUSIVE), ("t", Outcome.INCONCLUSIVE), ("(float)x, 0", Outcome.INCONCLUSIVE),
])
def test_an_argument_that_no_list_of_objects_can_replace_is_named(tmp_path, argument, outcome):
    text = PICKS + function(f"    struct two t = {{1, 2}};\n    int s = 0, p = pick(x, {argument});\n{_loop('s += t.a;')}    return s + p;")
    result = checked(tmp_path, text, [_turns(["s"], "s == i")], "n <= c && c <= n + 1")
    assert result.outcome is outcome and (outcome is Outcome.PASS or result.summary.startswith(MORE_ARGUMENTS)), result.summary


PLAIN = function(f"    int s = 0;\n{_loop('s += 1;')}    return s;")
ENDS = {
    "an assertion": ("    assert(CLAIM);\n    return 0;", 1),
    "the status of main": ("    return !(CLAIM);", 1),
    "a printed text": ('    if (!(CLAIM)) printf("wrong\\n");\n    return 0;', 0),
}


@pytest.mark.parametrize("name", ENDS)
def test_the_scope_says_whether_the_inductive_harness_claims_anything(tmp_path, name):
    end, claims = ENDS[name]
    harness = HARNESS.replace("    assert(CLAIM);\n    return 0;", end).replace("int main", "int printf(const char *, ...);\nint main")
    right, wrong = (checked(tmp_path / str(at), PLAIN, [_turns(["s"], "s == i")], claim, harness=harness) for at, claim in enumerate(["c == n", "c != 4"]))
    assert right.outcome is Outcome.PASS and right.details[CLAIMS_DETAIL] == claims, right.summary
    [stated] = [text for text in right.details["assumptions"] if text.startswith("checked property classes")]
    assert (WITHOUT_A_CLAIM in stated) == (claims == 0) != ("every assertion of the inductive harness" in stated)
    assert only_codes(wrong) == {Reason.PROPERTY_UNPROVED} if claims else wrong.outcome is Outcome.PASS, wrong.summary


def test_a_way_out_stands_beside_what_the_gate_found(tmp_path):
    without = checked(tmp_path / "return", PLAIN.replace("return s;", "if (s < 4) return s;"), [_turns(["s"], "s == i")], "1")
    assert only_codes(without) == {Reason.PROPERTY_UNPROVED} and WAYS_OUT[MISSING_RETURN] in without.summary, without.summary
    off = checked(tmp_path / "off", PLAIN, [_turns(["s"], "s == i")], "c == 7", harness=HARNESS.replace("#include <assert.h>\n", ""), header=IN_THE_HEADER)
    assert off.outcome is Outcome.ERROR and "a project file defines NDEBUG" in off.summary, off.summary
