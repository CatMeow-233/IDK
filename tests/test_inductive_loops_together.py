from __future__ import annotations

import pytest
from contracted_loops_support import FUNCTION, checked
from inductive_gate_support import codes

from leanc.foundation.reasons import Reason
from leanc.foundation.status import Outcome

EVERYTHING = f"""static int marks[4];
union word {{ int *p; double d; }};
struct pair {{ unsigned first, second; }};
#define SET(p, v) do {{ (p) = (v); }} while (0)
static int *copied(int *from, int *other) {{ union word a, b; a.p = from; b.p = other; b.d = a.d; return b.p; }}
{FUNCTION}
{{
    static const int steps[] = {{1, 2}};
    struct wide {{ unsigned long id; unsigned low, rest; }} w = {{1, 2, 3}};
    struct pair p = {{(unsigned)x, 5}};
    int is_second = x == 7, *at = is_second ? copied(&marks[2], &marks[1]) : &marks[1], sum = 0;
    marks[1] = marks[2] = 0;
    *(struct pair *)((char *)&w + 4) = p;
    for (int i = 0; i < n; i++) {{
        for (int j = 0; j < i; j++) {{
            sum += steps[a[j] & 1];
        }}
    }}
    if (sum > 0) SET(*at, 1); else *at = 2;
    return w.id >> 32 == (unsigned)x && w.low == 5 && w.rest == 3 && RESULT ? sum : -1;
}}
"""
LOOPS = [
    ("for (int i = 0", ["0 <= i", "i <= n", "0 <= sum", "sum <= 8 * i"], ["i", "sum"], "n - i"),
    ("for (int j = 0", ["0 <= j", "j <= i", "0 <= sum", "sum <= 8 * i + 2 * j"], ["j", "sum"], "i - j"),
]


@pytest.mark.parametrize("result, is_right", [("marks[is_second ? 2 : 1] != 0 && marks[is_second ? 1 : 2] == 0", True), ("marks[2] == 0", False), ("sum < 3", False)])
def test_the_texts_for_loops_stand_beside_a_copied_pointer_and_a_store_across_members(tmp_path, needs_cbmc, result, is_right):
    found = checked(tmp_path, EVERYTHING.replace("RESULT", result), LOOPS, "0 <= c && c <= 32")
    built = {name.split("/")[-3] for name in found.details["argv"]["verify link"] if name.endswith("/verify/editable_00.i")}
    assert built == {"inductive_pointers_stores"}
    if is_right:
        assert found.outcome is Outcome.PASS, found.summary
    else:
        assert found.outcome is Outcome.INCONCLUSIVE and codes(found) == [Reason.PROPERTY_UNPROVED], found.summary


WITHOUT_A_CONDITION = f"""{FUNCTION}
{{
    int count = 0;
    for (int i = 0;; i++) {{
        if (i >= n) break;
        int j = 0;
        for (;;) {{
            if (j >= i) break;
            count += a[j] == x;
            j++;
        }}
    }}
    return count;
}}
"""


@pytest.mark.parametrize("claim, is_right", [("0 <= c && c <= 16", True), ("0 <= c && c <= 5", False)])
def test_loops_without_a_condition_are_proved(tmp_path, needs_cbmc, claim, is_right):
    loops = [
        ("for (int i = 0;;", ["0 <= i", "i <= n", "0 <= count", "count <= 4 * i"], ["i", "count"], "n - i"),
        ("for (;;)", ["0 <= j", "j <= i", "0 <= count", "count <= 4 * i + j"], ["j", "count"], "i - j"),
    ]
    found = checked(tmp_path, WITHOUT_A_CONDITION, loops, claim)
    assert found.outcome is (Outcome.PASS if is_right else Outcome.INCONCLUSIVE), found.summary


HEAP = f"""#include <stdlib.h>
struct cell {{ int value; char kept; }};
{FUNCTION}
{{
    struct cell *cells = malloc((size_t)n * sizeof *cells);
    int last = 0;
    if (cells == NULL) return 0;
    for (int i = 0; i < n; i++) {{
        cells[i].value = i;
        for (int j = 0; j <= i; j++) {{
            cells[j].kept = 1;
        }}
        last = cells[i].kept;
    }}
    free(cells);
    return last + (x - x) + (a[0] - a[0]);
}}
"""


def test_two_loops_write_one_block_of_the_heap(tmp_path, needs_cbmc):
    loops = [
        ("for (int i = 0", ["0 <= i", "i <= n", "-128 <= last", "last <= 127"], ["i", "last", "__CPROVER_object_whole(cells)"], "n - i"),
        ("for (int j = 0", ["0 <= j", "j <= i + 1"], ["j", "__CPROVER_object_whole(cells)"], "i + 1 - j"),
    ]
    found = checked(tmp_path, HEAP, loops, "-128 <= c && c <= 127")
    assert found.outcome is Outcome.PASS, found.summary
