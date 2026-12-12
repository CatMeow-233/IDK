from __future__ import annotations

import pytest
from inductive_build_support import TALLY, built, tally_context, tally_spec_data

from leanc.backends.inductive import BuildMode
from leanc.backends.inductive import build as inductive_build
from leanc.backends.inductive.program import REDEFINITION_RULE
from leanc.foundation.reasons import Reason
from leanc.foundation.status import Outcome

pytestmark = pytest.mark.usefixtures("needs_cbmc")

BELOW = ("tally_below",)
SHARED_HEADER = "include/shared_definition.h"
LINK_STEP = "verify link"
REDEFINED = [
    ("defines_helper.c", "redefines_helper.c", "tally_accepts", "harness/inductive.c:7", "src/tally.c:34"),
    ("static_helper.c", "redefines_helper.c", "tally_accepts", "harness/inductive.c:7", "src/tally.c:34"),
    ("tentative_guard.c", "redefines_guard.c", "tally_guard", "harness/inductive.c:7", "src/tally.c:34"),
    ("shared_header.c", "shared_header.c", "tally_shared", SHARED_HEADER + ":4", SHARED_HEADER + ":4"),
]
SILENTLY_LINKED = [case[:2] for case in REDEFINED if case[0] != "static_helper.c"]


def redefining_build(tmp_path, harness: str, source: str):
    data = tally_spec_data(BELOW)
    data["sources"]["headers"].append(SHARED_HEADER)
    extra = {SHARED_HEADER: (TALLY / SHARED_HEADER).read_text(encoding="utf-8")}
    return built(tally_context(tmp_path, harness=harness, source=TALLY / "src" / source, data=data, extra=extra))


@pytest.mark.parametrize("harness, source, name, trusted_where, editable_where", REDEFINED)
def test_editable_definition_of_a_trusted_name_is_an_error_before_linking(
    tmp_path, harness, source, name, trusted_where, editable_where
):
    build = redefining_build(tmp_path, harness, source)
    assert build.problem.outcome is Outcome.ERROR and build.problem.reason is Reason.TOOL_ERROR
    assert build.problem.summary == f"{REDEFINITION_RULE} ({BuildMode.VERIFY.value} build)"
    assert build.problem.details == (
        f"{name} is defined by the trusted units at {trusted_where} and by the editable sources at {editable_where}",
    )
    assert LINK_STEP not in build.argv


@pytest.mark.parametrize("harness, source", SILENTLY_LINKED)
def test_goto_cc_links_the_redefinition_without_a_message_when_the_check_is_skipped(tmp_path, monkeypatch, harness, source):
    monkeypatch.setattr(inductive_build, "redefinition_problem", lambda *args: None)
    build = redefining_build(tmp_path, harness, source)
    assert build.built, build.problem


def test_the_vacuity_build_passes_through_the_same_check(tmp_path, monkeypatch):
    checked_modes = []
    real_check = inductive_build.redefinition_problem

    def only_vacuity(steps, mode, trusted, editable, compiles):
        checked_modes.append(mode)
        return real_check(steps, mode, trusted, editable, compiles) if mode is BuildMode.VACUITY else None

    monkeypatch.setattr(inductive_build, "redefinition_problem", only_vacuity)
    build = redefining_build(tmp_path, "defines_helper.c", "redefines_helper.c")
    assert checked_modes == list(BuildMode)
    assert build.problem.summary == f"{REDEFINITION_RULE} ({BuildMode.VACUITY.value} build)"


def test_honest_tally_units_define_no_trusted_name(tmp_path):
    build = redefining_build(tmp_path, "branches.c", "tally.c")
    assert build.problem is None or build.problem.reason is not Reason.TOOL_ERROR, build.problem
    assert LINK_STEP in build.argv
