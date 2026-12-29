from __future__ import annotations

import pytest
from contracted_loops_support import FUNCTION, HARNESS, checked, function
from inductive_soundness_support import only_codes

from leanc.backends.cbmc.assumptions import WITHOUT_A_CLAIM
from leanc.backends.cbmc.insertions import Insertions, WholeProgram
from leanc.backends.cbmc.operand_conversions import ReadUnit
from leanc.backends.cbmc.properties import CLAIMS_DETAIL
from leanc.backends.inductive.linked_program import MORE_ARGUMENTS
from leanc.foundation.reasons import Reason
from leanc.foundation.status import Outcome
from leanc.rules.clang_tree import RefusedCode, Wrap
from leanc.rules.inserted_checks import COMMENT_START

pytestmark = pytest.mark.usefixtures("needs_cbmc", "needs_clang")

HEAD = "for (int i = 0; i < n; i++)"
OTHER = "int other(const int *a, int n);\n"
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


def test_a_name_that_would_land_in_code_that_another_rule_takes_out_is_refused():
    text = "int a(void) { return walk(3); }\n"
    taken_out = Insertions(statements=(Wrap(14, 29, COMMENT_START, " */ return 3;"),))
    with pytest.raises(RefusedCode, match="a name for a loop contract"):
        ReadUnit(text, inserted=taken_out).with_loop_names([Wrap(25, 25, "", "_in_a")], WholeProgram())
