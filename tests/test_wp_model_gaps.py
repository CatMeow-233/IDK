from __future__ import annotations

import pytest
from wp_support import PASS_CONSOLE, PASSING, fake_framac, fake_goal, variables_in_memory

from leanc.backends.wp import run_wp
from leanc.backends.wp.argv import FRAMA_C_LIBC_VARIABLES, PROPERTY_REPORT_FLAG
from leanc.backends.wp.frama_c_warnings import HARMLESS_WARNING_KEYS, HARMLESS_WP_MESSAGES, warning_gap
from leanc.foundation.models import VerificationResult
from leanc.foundation.status import Outcome, Status
from leanc.pipeline.repair_loop import proof_repairable

UNION_WARNING = (
    "[wp:union] {place}: Warning: \n  Accessing union fields with Typed model might be unsound.\n"
    "  Please refer to WP manual.\n"
)
WARNINGS_THAT_BLOCK_A_PROOF = {
    "wp:union": UNION_WARNING.format(place="src/impl.c:2"),
    "wp:hypothesis": "[wp:hypothesis] src/impl.c:2: Warning: 'bigger' relation must be well-founded\n",
    "unknown attribute": "[kernel:attrs:unknown] src/impl.c:2: Warning: Ignoring unknown attribute: ext_vector_type\n",
    "format string": "[kernel:typing:variadic:format:nonliteral] src/impl.c:2: Warning: Call to function printf\n",
    "memory hypotheses": "[wp] src/impl.c:2: Warning: \n  Memory model hypotheses for function 'add':\n  requires x;\n",
    "a new key": "[region:new] src/impl.c:2: Warning: something\n",
    "a new message": "[wp] src/impl.c:2: Warning: skipped\n",
    "a kernel message without a key": "[kernel] src/impl.c:2: Warning: Too many initializers for array t\n",
}
NOT_A_SYNTAX_TREE = {"kind": "FunctionDecl"}
def _verified(res) -> VerificationResult:
    return VerificationResult(spec_id="s", spec_hash="h", run_id="r", status=Status.UNKNOWN,
                              stages=[res.model_copy(update={"required": True})])


@pytest.mark.parametrize("warning", WARNINGS_THAT_BLOCK_A_PROOF.values(), ids=WARNINGS_THAT_BLOCK_A_PROOF)
def test_a_warning_not_known_to_be_harmless_blocks_the_proof_at_its_line(fake_framac, warning):
    res = run_wp(fake_framac(PASSING, warning * 2 + PASS_CONSOLE))
    assert res.outcome is Outcome.INCONCLUSIVE and "WP's model does not cover this code" in res.summary
    assert "6/6 goals proved" in res.summary and "src/impl.c:2: [" in res.summary
    (failure,) = res.failures
    assert (failure.kind, failure.property_id, failure.location.short()) == ("unproved", "model-gap", "src/impl.c:2")
    assert not any(PROPERTY_REPORT_FLAG in run.argv for run in res.invocations)


@pytest.mark.parametrize(("place", "repairable"), [("src/impl.c:2", True), ("include/add.h:4", False)])
def test_only_a_gap_in_editable_code_is_open_to_repair(fake_framac, place, repairable):
    res = run_wp(fake_framac(PASSING, UNION_WARNING.format(place=place) + PASS_CONSOLE))
    assert res.outcome is Outcome.INCONCLUSIVE and place in res.summary
    assert proof_repairable(_verified(res)) is repairable


def test_a_gap_without_a_place_is_named_and_not_open_to_repair(fake_framac):
    warning = "[wp] Warning: No definition for 'level' interpreted as reads nothing\n"
    res = run_wp(fake_framac(PASSING, warning + PASS_CONSOLE))
    assert res.outcome is Outcome.INCONCLUSIVE and "a reads clause or a definition in the protected header" in res.summary
    assert res.failures[0].location is None and not proof_repairable(_verified(res))


def test_a_gap_is_named_beside_an_unproved_goal(fake_framac):
    goals = [fake_goal("ensures", passed=False, verdict="timeout"), *PASSING[1:]]
    res = run_wp(fake_framac(goals, UNION_WARNING.format(place="src/impl.c:2") + PASS_CONSOLE.replace("6 / 6", "5 / 6")))
    assert res.outcome is Outcome.INCONCLUSIVE
    assert [failure.property_id for failure in res.failures] == ["typed_add_ensures", "model-gap"]


@pytest.mark.parametrize("key", sorted(HARMLESS_WARNING_KEYS))
def test_a_harmless_key_is_no_gap_and_a_longer_key_is(key):
    assert warning_gap(f"[{key}] src/impl.c:2: Warning: text") is None
    assert warning_gap(f"[{key}:more] src/impl.c:2: Warning: text") is not None


@pytest.mark.parametrize("message", HARMLESS_WP_MESSAGES)
def test_a_harmless_message_is_no_gap_only_when_wp_prints_it_first(message):
    assert warning_gap(f"[wp] src/impl.c:2: Warning: {message}") is None and warning_gap(f"[wp] Warning: {message}") is None
    assert warning_gap(f"[wp] src/impl.c:2: Warning: other {message}") is not None
    assert warning_gap(f"[kernel] src/impl.c:2: Warning: {message}") is not None


def test_a_line_with_a_warning_in_another_form_is_a_gap():
    gap = warning_gap("[wp] Goal typed_add_ensures: Warning: Target turned to False")
    assert gap is not None and gap.file is None and "Target turned to False" in gap.problem


def test_a_syntax_tree_that_cannot_be_read_is_an_error(fake_framac):
    res = run_wp(fake_framac(PASSING, PASS_CONSOLE, syntax_tree=NOT_A_SYNTAX_TREE))
    assert res.outcome is Outcome.ERROR and "syntax tree" in res.summary
