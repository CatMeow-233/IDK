from __future__ import annotations

import pytest
from contracted_loops_support import checked, function
from inductive_gate_support import codes
from inductive_soundness_support import only_codes

from leanc.backends.inductive import annotation, linking
from leanc.backends.inductive.bounded_look import REFUTED
from leanc.backends.inductive.linked_program import LOST_JUMP
from leanc.backends.inductive.loops import NO_CONTRACT_FOR_A_DO_LOOP
from leanc.foundation.reasons import Reason
from leanc.foundation.status import Outcome

COUNT = ("while (i < n)", ["0 <= i", "i <= n"], ["i"], "n - i")
FOR = ("for (; i < n; i++)", *COUNT[1:])
CALLS = "static int one(int k) { return k & 1; }\nstatic int two(int k) { return k & 3; }\n"
BRANCHES = {
    "if and else": ("", "int i = 0;\nif (x > 0) {\nwhile (i < n) { i++; }\n} else { i = -1; }\nreturn i;", [COUNT]),
    "if without braces": ("", "int i = 0;\nif (x > 0)\nwhile (i < n) { i++; }\nelse i = -1;\nreturn i;", [COUNT]),
    "else if": ("", "int i = 0;\nif (x > 5) i = n; else if (x > 0) {\nwhile (i < n) { i++; }\n} else i = -1;\nreturn i;", [COUNT]),
    "goto and a call through a pointer": (
        CALLS, "int i = 0;\nint (*op)(int) = x > 3 ? one : two;\nop(x);\nif (x <= 0) goto out;\nfor (; i < n; i++) { op(i); }\nreturn i;\nout: return -1;", [FOR],
    ),
    "a macro that runs once": ("#define SET(p, v) do { (p) = (v); } while (0)\n", "int i = 0;\nif (x > 0) SET(i, n); else i = -1;\nreturn i;", []),
    "two neighbouring loops": (
        "", "int i = 0, k = 0;\nif (x > 0) {\nwhile (i < n) { i++; }\nwhile (k < n) { k++; }\n} else k = -1;\nreturn k;",
        [COUNT, ("while (k < n)", ["0 <= k", "k <= n"], ["k"], "n - k")],
    ),
}


@pytest.mark.parametrize("name", BRANCHES)
def test_the_other_branch_of_a_loop_stays_in_the_proof(tmp_path, needs_cbmc, name):
    helpers, body, loops = BRANCHES[name]
    right, wrong = (checked(tmp_path / str(number), helpers + function(body), loops, claim) for number, claim in enumerate(["c == n || (c == -1 && x <= 0)", "c == n"]))
    assert right.outcome is Outcome.PASS, right.summary
    assert wrong.outcome is Outcome.INCONCLUSIVE and only_codes(wrong) == {Reason.PROPERTY_UNPROVED}, wrong.summary


WORDS = function(
    "int at = 0, count = 0;\nwhile (at < n) {\nwhile (at < n && a[at] == 0) { at++; }\nif (at < n) { count++; at++; }\n}\nreturn count;"
)


def test_a_loop_that_stands_first_in_a_loop_is_proved(tmp_path, needs_cbmc):
    limits = ["0 <= at", "at <= n", "0 <= count", "count <= at"]
    loops = [("while (at < n) {", limits, ["at", "count"], "n - at"), ("while (at < n && a", [*limits, "at >= __CPROVER_loop_entry(at)"], ["at"], "n - at")]
    result = checked(tmp_path, WORDS, loops, "0 <= c && c <= n")
    assert result.outcome is Outcome.PASS, result.summary


SIMPLE = BRANCHES["if and else"]
HARNESS_LOOP = """#include <assert.h>
#include "leanc.h"
#include "tally.h"
int main(void)
{
    int a[4] = {0}, n = nondet_int(), k = 0;
    LEANC_ASSUME(1 <= n && n <= 4);
    int c = tally_below(a, n, 1);
    if (n > 2) LOOP else k = 9;
    LEANC_REACH("end");
    assert(CLAIM);
    return 0;
}
"""
HARNESS_LOOPS = ["{ while (k < n) k++; }", "while (k < n) k++;", "do k++; while (k < n);", "{ do { k++; } while (k < n); }", "for (; k < n; ) if (k < 0) k = 0; else k++;"]


@pytest.mark.parametrize("loop", HARNESS_LOOPS)
def test_the_other_branch_of_a_loop_of_the_harness_stays_in_the_proof(tmp_path, needs_cbmc, loop):
    harness = HARNESS_LOOP.replace("LOOP", loop)
    right, wrong = (checked(tmp_path / str(at), function("return n;"), [], claim, harness=harness) for at, claim in enumerate(["c == n && (k == n || k == 9)", "c == n && k == n"]))
    assert right.outcome is Outcome.PASS, right.summary
    assert wrong.outcome is Outcome.INCONCLUSIVE and only_codes(wrong) == {Reason.PROPERTY_UNPROVED}, wrong.summary


def _without_the_declaration_in_front(monkeypatch) -> None:
    monkeypatch.setattr(annotation, "IN_FRONT_OF_A_LOOP", "{ ")


def test_a_loop_whose_jump_would_be_lost_gives_no_verdict(tmp_path, needs_cbmc, monkeypatch):
    _without_the_declaration_in_front(monkeypatch)
    result = checked(tmp_path, SIMPLE[0] + function(SIMPLE[1]), SIMPLE[2], "c == n")
    assert result.outcome is Outcome.INCONCLUSIVE and codes(result) == [Reason.GATE_INCONCLUSIVE]
    assert result.summary.startswith(LOST_JUMP) and "src/tally.c:6 in tally_below()" in result.summary
    assert [found.rule_id for found in result.diagnostics] == ["lost-jump"]


def test_the_run_without_the_contracts_takes_a_wrong_success_away(tmp_path, needs_cbmc, monkeypatch):
    _without_the_declaration_in_front(monkeypatch)
    monkeypatch.setattr(linking, "linked_program_problem", lambda *given: None)
    result = checked(tmp_path, SIMPLE[0] + function(SIMPLE[1]), SIMPLE[2], "c == n")
    assert result.outcome is Outcome.INCONCLUSIVE and codes(result) == [Reason.GATE_INCONCLUSIVE]
    assert REFUTED.format(unwind=6) + "assertion c == n at harness/inductive.c:" in result.summary
    assert result.details["native_contradiction"] in result.summary
    assert "refuted-without-contracts" in {found.rule_id for found in result.diagnostics}


def test_a_do_loop_of_the_editable_code_is_told_what_to_write(tmp_path, needs_cbmc):
    macro = "#define FIRST(p, v) do { if ((v) < 0) break; (p) = (v); } while (0)\n"
    result = checked(tmp_path, macro + function("int i = 0;\nFIRST(i, n);\ndo {\ni--;\n} while (i > 0);\nreturn i;"), [], "c <= n")
    assert result.outcome is Outcome.INCONCLUSIVE and codes(result) == [Reason.LOOP_WITHOUT_CONTRACT]
    assert result.summary.count(NO_CONTRACT_FOR_A_DO_LOOP) == 2, result.summary
