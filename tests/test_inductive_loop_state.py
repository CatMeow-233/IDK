from __future__ import annotations

import pytest
from inductive_build_support import TALLY_SOURCE
from inductive_gate_support import VERIFY_LABEL, codes
from inductive_soundness_support import below_contract, below_gate

from leanc.backends.inductive.loop_state import LOOP_STATE_DETAIL
from leanc.backends.inductive.lost_accesses import ACCESSES_LABEL, LOST_WRITE, PROGRAM_LABEL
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
    "name_of_a_wide_assertion_helper": (
        "static int last; static void _wassert(int k) { last = k; }", "_wassert(i);", "a contracted loop calls _wassert(), and CBMC does not check",
    ),
    "name_like_a_verifier_function": (
        "static int last; static void __VERIFIER_step(int k) { last = k; }", "__VERIFIER_step(i);",
        "a contracted loop calls __VERIFIER_step(), and CBMC does not check",
    ),
    "parameter_named_like_a_pointed_object": (
        "static int step(int k$object) { k$object++; return k$object; }", "step(i);", "CBMC does not check writes to k$object",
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
    assert [found.rule_id for found in result.diagnostics] == ["loop-state"]
    assert problem in result.summary and VERIFY_LABEL not in result.details["argv"]
    assert problem in result.details[LOOP_STATE_DETAIL][0]


@pytest.mark.parametrize("name", CHECKED)
def test_state_that_a_loop_cannot_change_is_no_problem(tmp_path, name):
    result = _gate(tmp_path, *CHECKED[name])
    assert result.outcome is Outcome.PASS and result.details[LOOP_STATE_DETAIL] == [], result.summary


def test_a_static_local_of_the_looping_function_itself_is_forgotten_by_cbmc(tmp_path):
    result = _gate(tmp_path, "", "last = i;", declared="; static int last")
    assert result.outcome is Outcome.PASS, result.summary


@pytest.mark.parametrize(
    ("step", "lost", "rule"),
    [
        ("*p = 0; p = p == &u ? &v : &u;", "a write through p", "lost-write"),
        ("u = *p; p += u; v = *p; p = &u;", "a read through p", "repeated-read"),
        ("c ^= *p; u = i; c ^= *p; p = p == &u ? &v : &u;", "a read through p", "repeated-read"),
    ],
)
def test_an_access_that_cbmc_can_lose_gives_no_verdict(tmp_path, step, lost, rule):
    result = _gate(tmp_path, "", step, assigns=("i", "c", "u", "v", "p"), declared=", u = 0, v = 0, *p = &u")
    assert result.outcome is Outcome.INCONCLUSIVE and codes(result) == [Reason.GATE_INCONCLUSIVE]
    assert [found.rule_id for found in result.diagnostics] == [rule]
    assert f"{TALLY_SOURCE}:10 in tally_below(): {lost}" in result.summary
    assert ACCESSES_LABEL in result.details["argv"] and VERIFY_LABEL not in result.details["argv"]


def test_a_branch_on_an_object_that_cbmc_does_not_know_is_no_lost_write(tmp_path):
    branch = "; const int *q; if (q != a + (n > 1)) return 0; if (*q == 1) c = 0; else c = 0"
    result = _gate(tmp_path, "", "", declared=branch)
    assert PROGRAM_LABEL in result.details["argv"] and VERIFY_LABEL in result.details["argv"], result.summary


def test_a_write_in_a_library_function_is_shown_once_at_its_call(tmp_path):
    step = "memset(p, 0, sizeof u); p = p == &u ? &v : &u;\n{ int after[2], *at = after;\n *at = i; }"
    result = _gate(tmp_path, "#include <string.h>", step, assigns=("i", "c", "u", "v", "p"), declared=", u = 0, v = 0, *p = &u")
    assert result.summary == f"{LOST_WRITE}: {TALLY_SOURCE}:10 in tally_below(): a write in memset()"
