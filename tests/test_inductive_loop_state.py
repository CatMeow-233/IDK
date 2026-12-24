from __future__ import annotations

import pytest
from inductive_build_support import TALLY_SOURCE
from inductive_gate_support import VERIFY_LABEL, codes
from inductive_soundness_support import below_contract, below_gate

from leanc.backends.inductive.lost_writes import WRITES_LABEL
from leanc.foundation.reasons import Reason
from leanc.foundation.status import Outcome

pytestmark = pytest.mark.usefixtures("needs_cbmc")

SOURCE = """#include "tally.h"
{helper}
int tally_below(const int *a, int n, int x)
{{
    int c = 0{declared};
    for (int i = 0; i < n; i++) {{
        if (a[i] < x) {{
            c++;
        }}
        {step}
    }}
    return c;
}}
"""
STATIC_LOCAL = "static int seen(int k) { static int last; last = k; return last; }"
UNCHECKED = {
    "static_local": (STATIC_LOCAL, "seen(i);", f"{TALLY_SOURCE}:2: seen(), which a contracted loop calls, keeps the static local variable last"),
    "static_local_behind_another_call": (
        f"{STATIC_LOCAL} static int through(int k) {{ return seen(k); }}", "through(i);", "keeps the static local variable last",
    ),
    "static_local_behind_a_pointer": (
        f"{STATIC_LOCAL} static int (*const call)(int) = seen;", "call(i);", "keeps the static local variable last",
    ),
    "name_like_a_harness_input": (
        "static int last; static void nondeterministic(int k) { last = k; }", "nondeterministic(i);",
        f"{TALLY_SOURCE}:2: a contracted loop calls nondeterministic(), and CBMC does not check what a function writes",
    ),
    "name_of_an_assertion_helper": (
        "static int last; static void _assert(int k) { last = k; }", "_assert(i);", "a contracted loop calls _assert(), and CBMC does not check",
    ),
    "name_like_a_pointed_object": ("static int last$object;", "last$object = i;", "CBMC does not check writes to last$object"),
}
CHECKED = {
    "constant_table": ("static int seen(int k) { static const int table[2] = {1, 2}; return table[k & 1]; }", "seen(i);"),
    "static_local_not_called_in_the_loop": (f"{STATIC_LOCAL} int other(int k) {{ return seen(k); }}", ""),
    "constant_table_of_names": (
        'static int seen(int k) { static const char *const names[2] = {"a", "b"}; return names[k & 1][0]; }', "seen(i);",
    ),
}


def _gate(tmp_path, helper: str, step: str, *, assigns=("i", "c"), declared: str = ""):
    source = SOURCE.format(helper=helper, step=step, declared=declared)
    return below_gate(tmp_path, below_contract(6, assigns=list(assigns)), extra={TALLY_SOURCE: source})


@pytest.mark.parametrize("name", UNCHECKED)
def test_state_that_cbmc_does_not_check_in_a_contracted_loop_gives_no_verdict(tmp_path, name):
    helper, step, problem = UNCHECKED[name]
    result = _gate(tmp_path, helper, step)
    assert result.outcome is Outcome.INCONCLUSIVE and codes(result) == [Reason.GATE_INCONCLUSIVE]
    assert problem in result.summary and VERIFY_LABEL not in result.details["argv"]


@pytest.mark.parametrize("name", CHECKED)
def test_state_that_a_loop_cannot_change_is_no_problem(tmp_path, name):
    result = _gate(tmp_path, *CHECKED[name])
    assert result.outcome is Outcome.PASS, result.summary


def test_a_static_local_of_the_looping_function_itself_is_forgotten_by_cbmc(tmp_path):
    result = _gate(tmp_path, "", "last = i;", declared="; static int last")
    assert result.outcome is Outcome.PASS, result.summary


def test_a_write_through_a_pointer_that_the_contract_forgets_gives_no_verdict(tmp_path):
    result = _gate(tmp_path, "", "*p = 0; p = p == &u ? &v : &u;", assigns=("i", "c", "u", "v", "p"), declared=", u = 0, v = 0, *p = &u")
    assert result.outcome is Outcome.INCONCLUSIVE and codes(result) == [Reason.GATE_INCONCLUSIVE]
    assert "tally_below(): a write through p" in result.summary
    assert WRITES_LABEL in result.details["argv"] and VERIFY_LABEL not in result.details["argv"]
