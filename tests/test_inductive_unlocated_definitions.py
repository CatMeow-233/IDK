from __future__ import annotations

import pytest
from inductive_build_support import INDUCTIVE_HARNESS, TALLY, built, skip_harness_text_comparison, tally_context, tally_spec_data

from leanc.backends.inductive import BuildMode
from leanc.backends.inductive import build as inductive_build
from leanc.backends.inductive import program as inductive_program
from leanc.backends.inductive.line_markers import LINE_MARKER_RULE
from leanc.backends.inductive.program import TRUSTED_HARNESS_STEM
from leanc.backends.inductive.symbols import UNLOCATED_RULE
from leanc.foundation.reasons import Reason
from leanc.foundation.status import Outcome

pytestmark = pytest.mark.usefixtures("needs_cbmc")

BELOW = ("tally_below",)
PSEUDO_FILE_TOKEN = "PSEUDO_FILE"
LINK_STEP = "verify link"
EDITABLE_STEM = "editable_00"
VERIFY_UNIT_TABLES = 3
FORGED_BUILTINS = [
    ("forged_cprover_havoc.c", ("__CPROVER_havoc_slice is defined at <built-in-additions>:1",)),
    (
        "forged_cprover_parameter.c",
        ("tally_check::__CPROVER_assert is declared at <built-in-additions>:1",),
    ),
]
HIDDEN_HELPER = [
    ("<reference>", "tally_accepts is defined at <reference>:1"),
    ("<built-in-additions>", "tally_accepts is defined at <built-in-additions>:1"),
    ("", "tally_accepts is defined at no location"),
    ("\\074q>", "tally_accepts is defined at <q>:1"),
]
WRITTEN_MARKER = {"<reference>": "<reference>", "<built-in-additions>": "<built-in-additions>", "": "", "\\074q>": "<q>"}
HELPER_TEXT = "int tally_accepts(int c) { return c >= 0; }"
COMPILE_STEP_PREFIX = "verify compile"


@pytest.fixture
def symbol_rule_alone(monkeypatch):
    monkeypatch.setattr(inductive_build, "line_marker_problems", lambda pp: [])
    skip_harness_text_comparison(monkeypatch)


def hiding_harness(pseudo_file: str) -> str:
    template = (TALLY / "harness" / "line_directive_helper.c").read_text(encoding="utf-8")
    assert template.count(PSEUDO_FILE_TOKEN) == 1
    return template.replace(PSEUDO_FILE_TOKEN, pseudo_file)


def hiding_build(tmp_path, pseudo_file: str, source: str = "redefines_helper.c"):
    extra = {INDUCTIVE_HARNESS: hiding_harness(pseudo_file)}
    return built(tally_context(tmp_path, source=TALLY / "src" / source, data=tally_spec_data(BELOW), extra=extra))


@pytest.mark.parametrize("pseudo_file", [case[0] for case in HIDDEN_HELPER])
def test_a_harness_definition_under_a_marker_naming_no_file_is_an_error_before_compiling(tmp_path, pseudo_file):
    build = hiding_build(tmp_path, pseudo_file)
    assert build.problem.outcome is Outcome.ERROR and build.problem.reason is Reason.TOOL_ERROR
    assert build.problem.summary == f"the inductive harness {INDUCTIVE_HARNESS} ({BuildMode.VERIFY.value} build) {LINE_MARKER_RULE}"
    assert len(build.problem.details) == 1
    assert build.problem.details[0].endswith(f'text under # 1 "{WRITTEN_MARKER[pseudo_file]}": {HELPER_TEXT}')
    assert not any(label.startswith(COMPILE_STEP_PREFIX) for label in build.argv)


@pytest.mark.usefixtures("symbol_rule_alone")
@pytest.mark.parametrize("pseudo_file, detail", HIDDEN_HELPER)
def test_a_harness_definition_at_a_location_naming_no_file_is_an_error_before_linking(tmp_path, pseudo_file, detail):
    build = hiding_build(tmp_path, pseudo_file)
    assert build.problem.outcome is Outcome.ERROR and build.problem.reason is Reason.TOOL_ERROR
    assert build.problem.summary == f"the trusted unit {TRUSTED_HARNESS_STEM} {UNLOCATED_RULE} ({BuildMode.VERIFY.value} build)"
    assert [found.rule_id for found in build.problem.diagnostics] == ["unlocated-definition"]
    assert build.problem.details == (detail,)
    assert LINK_STEP not in build.argv


@pytest.mark.usefixtures("symbol_rule_alone")
@pytest.mark.parametrize("pseudo_file", [case[0] for case in HIDDEN_HELPER])
def test_goto_cc_links_the_editable_body_over_the_hidden_helper_when_the_checks_are_skipped(tmp_path, monkeypatch, pseudo_file):
    monkeypatch.setattr(inductive_program, "unlocated_definitions", lambda table: [])
    build = hiding_build(tmp_path, pseudo_file)
    assert build.built, build.problem


def test_the_same_helper_at_a_real_file_is_an_error_before_compiling(tmp_path):
    build = hiding_build(tmp_path, "harness/reference.c")
    assert build.problem.outcome is Outcome.ERROR and "sets line markers" in build.problem.summary
    assert not any(label.startswith(COMPILE_STEP_PREFIX) for label in build.argv)


def test_the_same_helper_at_a_real_file_is_a_redefinition_when_the_text_comparison_is_skipped(tmp_path, monkeypatch):
    skip_harness_text_comparison(monkeypatch)
    build = hiding_build(tmp_path, "harness/reference.c")
    assert build.problem.outcome is Outcome.ERROR
    assert build.problem.details == (
        "tally_accepts is defined by the trusted units at harness/reference.c:1 and by the editable sources at src/tally.c:34",
    )


def test_an_editable_definition_under_a_marker_naming_no_file_is_an_error_before_compiling(tmp_path):
    source = TALLY / "src" / "line_directive_source.c"
    build = built(tally_context(tmp_path, source=source, data=tally_spec_data(BELOW)))
    assert build.problem.outcome is Outcome.ERROR and build.problem.reason is Reason.TOOL_ERROR
    assert build.problem.summary == f"editable code or a header it includes {LINE_MARKER_RULE}"
    assert len(build.problem.details) == 1
    assert build.problem.details[0].startswith("src/tally.c: preprocessed line ")
    assert build.problem.details[0].endswith('text under # 1 "<reference>": int tally_spare(int c) { return c; }')
    assert not any(label.startswith(COMPILE_STEP_PREFIX) for label in build.argv)


@pytest.mark.usefixtures("symbol_rule_alone")
def test_an_editable_definition_at_a_location_naming_no_file_is_an_error_before_linking(tmp_path):
    source = TALLY / "src" / "line_directive_source.c"
    build = built(tally_context(tmp_path, source=source, data=tally_spec_data(BELOW)))
    assert build.problem.outcome is Outcome.ERROR and build.problem.reason is Reason.TOOL_ERROR
    assert build.problem.summary == f"the editable unit {EDITABLE_STEM} {UNLOCATED_RULE} ({BuildMode.VERIFY.value} build)"
    assert [found.rule_id for found in build.problem.diagnostics] == ["unlocated-definition"]
    assert build.problem.details == ("tally_spare is defined at <reference>:1",)
    assert LINK_STEP not in build.argv


@pytest.mark.usefixtures("symbol_rule_alone")
def test_the_vacuity_build_reads_its_units_through_the_same_check(tmp_path, monkeypatch):
    seen = []
    real_check = inductive_program.unlocated_definitions

    def only_vacuity(table):
        seen.append(len(seen))
        return real_check(table) if len(seen) > VERIFY_UNIT_TABLES else []

    monkeypatch.setattr(inductive_program, "unlocated_definitions", only_vacuity)
    build = hiding_build(tmp_path, "<reference>", source="tally.c")
    assert build.problem.summary == f"the trusted unit {TRUSTED_HARNESS_STEM} {UNLOCATED_RULE} ({BuildMode.VACUITY.value} build)"


@pytest.mark.parametrize("harness", [case[0] for case in FORGED_BUILTINS])
def test_harness_code_under_cbmc_s_own_pseudo_file_marker_is_an_error_before_compiling(tmp_path, harness):
    build = built(tally_context(tmp_path, harness=harness, data=tally_spec_data(BELOW)))
    assert build.problem.outcome is Outcome.ERROR and build.problem.reason is Reason.TOOL_ERROR
    assert build.problem.summary == f"the inductive harness {INDUCTIVE_HARNESS} ({BuildMode.VERIFY.value} build) {LINE_MARKER_RULE}"
    assert not any(label.startswith(COMPILE_STEP_PREFIX) for label in build.argv)


@pytest.mark.usefixtures("symbol_rule_alone")
@pytest.mark.parametrize("harness, details", FORGED_BUILTINS)
def test_harness_code_named_like_a_cbmc_built_in_at_cbmc_s_own_pseudo_file_is_an_error(tmp_path, harness, details):
    build = built(tally_context(tmp_path, harness=harness, data=tally_spec_data(BELOW)))
    assert build.problem.outcome is Outcome.ERROR and build.problem.reason is Reason.TOOL_ERROR
    assert build.problem.summary == f"the trusted unit {TRUSTED_HARNESS_STEM} {UNLOCATED_RULE} ({BuildMode.VERIFY.value} build)"
    assert [found.rule_id for found in build.problem.diagnostics] == ["unlocated-definition"]
    assert build.problem.details == details
    assert LINK_STEP not in build.argv


@pytest.mark.usefixtures("symbol_rule_alone")
@pytest.mark.parametrize("harness", [case[0] for case in FORGED_BUILTINS])
def test_no_other_check_sees_the_forged_built_in(tmp_path, monkeypatch, harness):
    monkeypatch.setattr(inductive_program, "unlocated_definitions", lambda table: [])
    build = built(tally_context(tmp_path, harness=harness, data=tally_spec_data(BELOW)))
    assert build.built, build.problem
