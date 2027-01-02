from __future__ import annotations

import pytest
from inductive_repair_support import (
    DECREASES_FAILURE,
    STEP_FAILURE,
    WP_FAILURES,
    inductive_stage,
    residual_stage,
    stage_code,
    unproved,
    verification,
    wp_stage,
)

from leanc.backends.cbmc.execution import TIME_REMEDY
from leanc.backends.cbmc.native_replay import CHANGED_COPY, CHOSEN_BY_CBMC, CONTRADICTION_TEXT, DISAGREE, INVENTED_PROBE
from leanc.backends.inductive.build_result import InductiveBuild
from leanc.backends.inductive.findings import Finding, reason_codes
from leanc.backends.inductive.gate import ALSO
from leanc.backends.inductive.remedies import ALLOCATION_CHECKS, with_remedies
from leanc.foundation.models import FailureReport, ReasonCode, RepairRound, StageResult, VerificationResult
from leanc.foundation.reasons import WAY_OUT, Reason
from leanc.foundation.status import DEFINITE_FAILURES, Outcome, Status, outcome_to_status
from leanc.pipeline.attempt_feedback import reverted_note
from leanc.pipeline.controller import aggregate
from leanc.pipeline.repair_outlook import RULED_OUT
from leanc.pipeline.repair_progress import (
    PROOF_GATES,
    _reason_code_key,
    compare_key,
    diff_failures,
    is_improvement,
    judged_stages,
)
from leanc.specs.model import INDUCTIVE_GATE

COUNTEREXAMPLES = (unproved("find.bounds.1", "array bounds"), unproved("find.overflow.2", "overflow"))
OUTCOMES_WITHOUT_VERDICT = (Outcome.ERROR, Outcome.TIMEOUT, Outcome.SKIPPED)
UNWIND_FAILURE = FailureReport(id="cbmc:find.unwind.0", kind="unwind", tool="cbmc", description="unwinding assertion")


def _test_failure(case: str) -> FailureReport:
    return FailureReport(
        id=f"sanitizer:{case}", kind="test-oracle", tool="test-oracle", property_id="exit-code", description=case
    )


def _sanitizer(*cases: str) -> StageResult:
    return StageResult(
        stage="sanitizer", outcome=Outcome.FAIL if cases else Outcome.PASS, failures=[_test_failure(c) for c in cases]
    )


def _proof_stage(gate: str, outcome: Outcome, failures=()) -> StageResult:
    if gate == INDUCTIVE_GATE:
        return inductive_stage(outcome, failures)
    return StageResult(stage=gate, outcome=outcome, failures=list(failures))


def _with_counterexamples(*stages: StageResult, count: int = 2) -> VerificationResult:
    return verification(*stages, cbmc=Outcome.FAIL, cbmc_failures=COUNTEREXAMPLES[:count])


def _keys(*failures: FailureReport) -> list[str]:
    return sorted(compare_key(f) for f in failures)


@pytest.mark.parametrize("gate", PROOF_GATES)
@pytest.mark.parametrize("outcome", OUTCOMES_WITHOUT_VERDICT)
def test_a_proof_gate_that_no_longer_judges_is_not_progress(gate, outcome):
    before = _with_counterexamples(_proof_stage(gate, Outcome.INCONCLUSIVE, WP_FAILURES))
    after = _with_counterexamples(_proof_stage(gate, outcome))
    assert before.status is after.status and before.status in DEFINITE_FAILURES
    assert not is_improvement(before, after)
    assert diff_failures(before, after) == ([], [])


def test_an_inconclusive_proof_gate_that_lists_no_goal_is_not_progress():
    before, after = verification(wp_stage(Outcome.INCONCLUSIVE)), verification(wp_stage(Outcome.INCONCLUSIVE, []))
    assert not is_improvement(before, after)
    assert not is_improvement(
        _with_counterexamples(wp_stage(Outcome.INCONCLUSIVE)), _with_counterexamples(wp_stage(Outcome.INCONCLUSIVE, []))
    )
    assert diff_failures(before, after) == ([], [])


def _failing(gate: str, failures: list[FailureReport], status: Status | None = None, **details) -> VerificationResult:
    status = status or outcome_to_status(gate, Outcome.FAIL)
    stage = StageResult(stage=gate, outcome=Outcome.FAIL, status=status, failures=failures, details=details)
    return VerificationResult(run_id="r", status=aggregate([stage], approved=True)[0], stages=[stage])


@pytest.mark.parametrize(
    "gate, unchecked",
    [
        ("compile", {"timeouts": ["src/a.c"]}),
        ("integrity", {"problems": ["sections of src/a.c could not be checked"]}),
        ("static_analysis", {"timeouts": ["src/a.c"]}),
        ("static_analysis", {"tool_errors": ["src/a.c: clang crashed"]}),
        ("sanitizer", {"counts": {"errors": 1}}),
        ("sanitizer", {"status": Status.COMPILE_ERROR}),
        ("cbmc", {"properties_unresolved": 1}),
        ("cbmc", {"properties_unmodelled": 1}),
        ("lean", {"status": Status.COMPILE_ERROR}),
    ],
)
def test_a_failing_gate_that_left_something_unchecked_fixes_nothing(gate, unchecked):
    complete = {"timeouts": [], "tool_errors": [], "problems": [], "properties_unresolved": 0, "counts": {"errors": 0}}
    remaining, unseen = COUNTEREXAMPLES
    before = _failing(gate, [remaining, unseen], **complete)
    after = _failing(gate, [remaining], **unchecked)
    assert diff_failures(before, after) == ([], []) and not is_improvement(before, after)
    assert _reverted(before, after).endswith(f"(not re-checked: {gate}: FAIL -> FAIL (incomplete))")
    checked = _failing(gate, [remaining], **complete)
    assert diff_failures(before, checked) == (_keys(unseen), []) and is_improvement(before, checked)


def test_a_fixed_counterexample_counts_when_the_proof_gate_stopped_judging():
    before = _with_counterexamples(wp_stage(Outcome.INCONCLUSIVE))
    after = _with_counterexamples(wp_stage(Outcome.TIMEOUT, []), count=1)
    assert diff_failures(before, after) == (_keys(COUNTEREXAMPLES[1]), [])
    assert is_improvement(before, after)


@pytest.mark.parametrize("gate", PROOF_GATES)
def test_partial_proof_progress_is_recorded_and_accepted(gate):
    before = verification(_proof_stage(gate, Outcome.INCONCLUSIVE, [STEP_FAILURE, DECREASES_FAILURE]))
    after = verification(_proof_stage(gate, Outcome.INCONCLUSIVE, [STEP_FAILURE]))
    assert diff_failures(before, after) == (_keys(DECREASES_FAILURE), [])
    assert is_improvement(before, after)


def test_a_counterexample_is_not_fixed_by_an_inconclusive_bounded_run():
    after = verification(cbmc=Outcome.INCONCLUSIVE, cbmc_failures=[UNWIND_FAILURE])
    assert diff_failures(_with_counterexamples(), after) == ([], _keys(UNWIND_FAILURE))


def test_a_failure_that_an_unjudged_gate_still_reports_is_not_introduced():
    before = verification(_sanitizer("empty", "full"), cbmc=Outcome.INCONCLUSIVE, cbmc_failures=[UNWIND_FAILURE])
    after = verification(_sanitizer("full"), cbmc=Outcome.INCONCLUSIVE, cbmc_failures=[UNWIND_FAILURE])
    assert before.status is Status.RUNTIME_TEST_FAILED
    assert diff_failures(before, after) == (_keys(_test_failure("empty")), [])
    assert is_improvement(before, after)


def test_dropping_the_contracts_fixes_no_loop_property():
    before = verification(inductive_stage(Outcome.INCONCLUSIVE, [STEP_FAILURE, DECREASES_FAILURE]))
    assert INDUCTIVE_GATE not in judged_stages(verification(residual_stage()))
    assert diff_failures(before, verification(residual_stage())) == ([], [])


def _probes(outcome: Outcome, *names: str) -> StageResult:
    return inductive_stage(outcome, extra_codes=[stage_code(Reason.VACUOUS_HARNESS, name) for name in names])


def test_reaching_one_more_probe_is_progress_only_when_the_inductive_gate_ended_with_a_verdict():
    probes = ("claimed call never reached", "loop body never reached")
    before = verification(_probes(Outcome.INCONCLUSIVE, *probes))
    assert is_improvement(before, verification(_probes(Outcome.INCONCLUSIVE, *probes[:1])))
    timed_out = _with_counterexamples(_probes(Outcome.TIMEOUT, *probes))
    assert not is_improvement(timed_out, _with_counterexamples(_probes(Outcome.TIMEOUT, *probes[:1])))


def _with_ways_out(*failures: FailureReport) -> VerificationResult:
    findings = [Finding(Reason.PROPERTY_UNPROVED, f"{one.property_id}: {one.description}", one.location, one) for one in failures]
    codes = reason_codes(with_remedies(findings, InductiveBuild()))
    assert [WAY_OUT in code["detail"] for code in codes] == [True] + [False] * (len(failures) - 1)
    stage = inductive_stage(Outcome.INCONCLUSIVE, extra_codes=codes)
    return verification(stage.model_copy(update={"failures": list(failures)}))


def test_a_way_out_that_now_stands_behind_the_next_property_is_no_new_reason():
    freed, allocated = (unproved(f"total.assigns.{at}", text) for at, text in enumerate(ALLOCATION_CHECKS))
    assert is_improvement(_with_ways_out(freed, allocated), _with_ways_out(allocated))


def _keys_of(*details: str) -> set[str]:
    return {_reason_code_key(ReasonCode(code=Reason.GATE_INCONCLUSIVE, stage=INDUCTIVE_GATE, detail=detail)) for detail in details}


def test_a_way_out_changes_no_progress_key():
    stopped, also = "timed out after 4 s of CPU time (timeout scale 1); no verdict", f"{ALSO}property_unproved x1: overflow in f(x)"
    in_the_solver = f"{stopped}; {WAY_OUT}{TIME_REMEDY}"
    assert len(_keys_of(stopped, in_the_solver)) == 1 and len(_keys_of(stopped + also, in_the_solver + also)) == 1
    assert len(_keys_of(stopped, in_the_solver + also)) == 2
    assert len(_keys_of("overflow in f(x)", f"overflow in f(x) ({WAY_OUT}list n in the clause; or m)")) == 1


def test_the_input_that_shows_a_contradiction_changes_no_progress_key():
    values = ("n=3, nondet_int()=-5", "n=-12, nondet_int()=0, buf={1, 2, ...}, and 4 more")
    chosen = [form.format(values=value) for form in (CHOSEN_BY_CBMC, CHANGED_COPY) for value in values]
    ends = ("fails the check `total(a) == b` at tests/harness.c:9", "stops with `signed integer overflow: -7 + 1`")
    texts = [[CONTRADICTION_TEXT.format(conclusion=DISAGREE, inputs=inputs, finding=end) for inputs in chosen] for end in ends]
    assert [len(_keys_of(*of_one_end)) for of_one_end in texts] == [1, 1] and len(_keys_of(*texts[0], *texts[1])) == 2
    assert len(_keys_of(*(INVENTED_PROBE.format(place="tests/harness.c:9", values=value) for value in values))) == 1


def _reverted(before: VerificationResult, after: VerificationResult) -> str:
    fixed, introduced = diff_failures(before, after)
    record = RepairRound(round=1, provider="test", fixed_failures=fixed, introduced_failures=introduced)
    return reverted_note(record, before, after)


def test_the_reverted_note_names_the_gates_whose_failures_were_not_rechecked():
    without_a_failure = _proof_stage("lean", Outcome.INCONCLUSIVE), _proof_stage("lean", Outcome.ERROR)
    before = _with_counterexamples(wp_stage(Outcome.INCONCLUSIVE), without_a_failure[0])
    note = _reverted(before, _with_counterexamples(wp_stage(Outcome.ERROR, []), without_a_failure[1]))
    assert note.endswith("(not re-checked: wp: INCONCLUSIVE -> ERROR)") and "fixed" not in note


def test_the_reverted_note_does_not_quote_a_gate_that_was_not_run_as_proof_feedback():
    before = verification(inductive_stage(Outcome.INCONCLUSIVE, [STEP_FAILURE]))
    skipped = inductive_stage(Outcome.SKIPPED).model_copy(update={"summary": f"skipped: {RULED_OUT}"})
    note = _reverted(before, verification(skipped, cbmc=Outcome.TIMEOUT))
    assert note.endswith("(not run, the candidate was already ruled out: inductive)")
    assert "gate regression: cbmc: PASS -> TIMEOUT" in note and "not re-checked" not in note


def test_the_reverted_note_counts_failures_and_names_a_lost_verdict_once():
    before = _with_counterexamples(_sanitizer("empty"))
    after = verification(_sanitizer("full"), cbmc=Outcome.TIMEOUT)
    note = _reverted(before, after)
    assert "(fixed 1, introduced 1) (gate regression: cbmc: FAIL -> TIMEOUT)" in note
    assert "not re-checked" not in note
