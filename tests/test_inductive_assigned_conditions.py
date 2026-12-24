from __future__ import annotations

import pytest
from inductive_build_support import INDUCTIVE_HARNESS, TALLY, built, tally_context

from leanc.foundation.reasons import Reason
from leanc.foundation.status import Outcome

INDUCTIVE_BOUND = "LEANC_ASSUME(1 <= n && n <= 1000000)"
INDUCTIVE_CHECK = "assert(0 <= c && c <= n)"


@pytest.mark.usefixtures("needs_cbmc")
@pytest.mark.parametrize(
    "old, new, line",
    [
        (INDUCTIVE_BOUND, "LEANC_ASSUME(n = 8)", 10),
        (INDUCTIVE_BOUND, "__VERIFIER_assume(n = 8)", 10),
        (INDUCTIVE_CHECK, "assert(c = 1)", 17),
        (INDUCTIVE_CHECK, '__CPROVER_assert(c = 1, "count")', 17),
        (INDUCTIVE_CHECK, '__CPROVER_precondition(c = 1, "count")', 17),
        (INDUCTIVE_CHECK, '__CPROVER_postcondition(c = 1, "count")', 17),
        (INDUCTIVE_CHECK, "__CPROVER_cover(c = 1)", 17),
    ],
)
def test_an_assigning_condition_of_the_inductive_harness_is_an_error_before_compiling(tmp_path, old, new, line):
    text = (TALLY / "harness" / "branches.c").read_text(encoding="utf-8")
    build = built(tally_context(tmp_path, extra={INDUCTIVE_HARNESS: text.replace(old, new)}))
    assert build.problem.outcome is Outcome.ERROR and build.problem.reason is Reason.HARNESS_CONDITION_ASSIGNS
    assert (build.problem.location.file, build.problem.location.line) == (INDUCTIVE_HARNESS, line)
    assert "breaks the harness rules" in build.problem.summary
    assert not any("compile" in label for label in build.argv)


@pytest.mark.usefixtures("needs_cbmc")
def test_an_assigned_value_compared_in_the_inductive_harness_still_builds(tmp_path):
    text = (TALLY / "harness" / "branches.c").read_text(encoding="utf-8")
    build = built(tally_context(tmp_path, extra={INDUCTIVE_HARNESS: text.replace(INDUCTIVE_CHECK, "int d; assert((d = c) >= 0)")}))
    assert build.built, build.problem
