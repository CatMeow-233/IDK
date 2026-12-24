from __future__ import annotations

import pytest
from inductive_soundness_support import only_codes, ring_gate

from leanc.backends.cbmc.program_inputs import CPROVER_DECLARATION_RULE_ID
from leanc.backends.cbmc.symbol_table import CPROVER_DECLARATION_RULE
from leanc.backends.inductive import build as inductive_build
from leanc.backends.inductive.cbmc_only_words import WORD_RULE
from leanc.foundation.reasons import Reason
from leanc.foundation.status import Outcome, Status

pytestmark = pytest.mark.usefixtures("needs_cbmc")

SHADOWING_HARNESSES = {
    "shadow_keep_param.c": "keep::__CPROVER_assert",
    "shadow_keep_local.c": "keep::1::__CPROVER_assert",
    "shadow_keep_function_param.c": "keep::__CPROVER_assert",
    "shadow_probe.c": "arm::__CPROVER_assert",
    "shadow_probe_local.c": "arm::1::__CPROVER_assert",
    "shadow_probe_function_param.c": "arm::__CPROVER_assert",
}
FUNCTION_PARAMETER_SUFFIX = "_function_param.c"
OBJECT_SHADOWS = sorted(name for name in SHADOWING_HARNESSES if not name.endswith(FUNCTION_PARAMETER_SUFFIX))
FUNCTION_PARAMETER_SHADOWS = sorted(name for name in SHADOWING_HARNESSES if name.endswith(FUNCTION_PARAMETER_SUFFIX))


def test_the_unshadowed_helper_assumption_fails_the_dynamic_check(tmp_path):
    result = ring_gate(tmp_path, "keep_after.c")
    assert result.outcome is Outcome.ERROR and result.status is Status.TOOL_ERROR, result.summary
    assert "leanc_assume_after_claimed_call is FAILURE" in result.summary


@pytest.mark.parametrize("harness, symbol", sorted(SHADOWING_HARNESSES.items()), ids=lambda value: str(value))
def test_a_harness_that_declares_a_cprover_name_is_an_error_of_the_linked_table(tmp_path, monkeypatch, harness, symbol):
    monkeypatch.setattr(inductive_build, "cbmc_only_word_problems", lambda *args: [])
    result = ring_gate(tmp_path, harness)
    assert result.outcome is Outcome.ERROR and result.status is Status.TOOL_ERROR, result.summary
    assert only_codes(result) == {Reason.TOOL_ERROR}
    assert [found.rule_id for found in result.diagnostics] == [CPROVER_DECLARATION_RULE_ID]
    assert f"the linked verify program {CPROVER_DECLARATION_RULE}" in result.summary
    assert "harness/inductive.c:" in result.summary and symbol in result.summary


@pytest.mark.parametrize("harness", OBJECT_SHADOWS)
def test_a_parameter_or_local_named_like_a_built_in_is_stopped_by_the_word_check_first(tmp_path, harness):
    result = ring_gate(tmp_path, harness)
    assert result.outcome is Outcome.ERROR and result.status is Status.TOOL_ERROR, result.summary
    assert WORD_RULE in result.summary and "__CPROVER_assert" in result.summary


@pytest.mark.parametrize("harness", FUNCTION_PARAMETER_SHADOWS)
def test_a_function_typed_parameter_named_like_a_built_in_reaches_the_linked_table_check(tmp_path, harness):
    result = ring_gate(tmp_path, harness)
    assert result.outcome is Outcome.ERROR and result.status is Status.TOOL_ERROR, result.summary
    assert f"the linked verify program {CPROVER_DECLARATION_RULE}" in result.summary
