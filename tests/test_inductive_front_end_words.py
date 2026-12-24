from __future__ import annotations

import pytest
from inductive_build_support import INDUCTIVE_HARNESS, built, tally_context, tally_spec_data

from leanc.backends.cbmc.front_end_words import DIVERGENT_WORDS, FRONT_END_WORD_RULE_ID, FrontEndWords
from leanc.backends.inductive import build as inductive_build
from leanc.foundation.reasons import Reason
from leanc.foundation.status import Outcome

BELOW = ("tally_below",)
GENERIC_HARNESS = "generic_bound.c"
BOUND_LINE = 12


@pytest.mark.usefixtures("needs_cbmc")
def test_a_harness_bound_chosen_by_type_is_an_error_before_compiling(tmp_path):
    build = built(tally_context(tmp_path, harness=GENERIC_HARNESS, data=tally_spec_data(BELOW)))
    assert build.problem.outcome is Outcome.ERROR and build.problem.reason is Reason.TOOL_ERROR
    assert build.problem.summary == f"the inductive harness {INDUCTIVE_HARNESS} (verify build) {DIVERGENT_WORDS}"
    [found] = build.problem.diagnostics
    assert found.rule_id == FRONT_END_WORD_RULE_ID
    [detail] = build.problem.details
    assert detail.startswith(f"{INDUCTIVE_HARNESS}:{BOUND_LINE}: '_Generic'")
    assert not any(label.startswith("verify compile") for label in build.argv)


@pytest.mark.usefixtures("needs_cbmc")
def test_no_other_step_reports_the_bound_when_the_word_check_is_skipped(tmp_path, monkeypatch):
    monkeypatch.setattr(inductive_build, "front_end_words", lambda *args: FrontEndWords(()))
    build = built(tally_context(tmp_path, harness=GENERIC_HARNESS, data=tally_spec_data(BELOW)))
    assert build.built, build.problem
