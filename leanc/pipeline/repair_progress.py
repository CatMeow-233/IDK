from __future__ import annotations

import re
from collections import Counter

from leanc.backends.cbmc.arbitrary_values import ARBITRARY_VALUES
from leanc.backends.cbmc.evaluation_order import EVALUATION_ORDER_DETAIL
from leanc.backends.cbmc.native_replay import CHOSEN_INPUT_RE, CONTRADICTION_DETAIL
from leanc.backends.cbmc.unknown_pointers import UNKNOWN_POINTERS_DETAIL
from leanc.backends.counterexample import fingerprint
from leanc.backends.inductive.gate import ALSO
from leanc.backends.inductive.loop_state import LOOP_STATE_DETAIL
from leanc.backends.wp.compile_flags import unapplied_compile_flags
from leanc.backends.wp.model_gaps import gaps_outside_editable_code
from leanc.foundation.models import FailureReport, ReasonCode, StageResult, VerificationResult
from leanc.foundation.reasons import WAY_OUT
from leanc.foundation.runner import CPU_TIME, WALL_CLOCK_TIME
from leanc.foundation.status import DEFINITE_FAILURES, Outcome, Status, is_success, rank
from leanc.pipeline.reason_codes import refused_library_calls, stage_reason_codes
from leanc.specs.model import INDUCTIVE_GATE

PROOF_GATES = ("wp", "lean", INDUCTIVE_GATE)
DETAILS_NO_CONTRACT_REPAIRS = (EVALUATION_ORDER_DETAIL, UNKNOWN_POINTERS_DETAIL, LOOP_STATE_DETAIL, CONTRADICTION_DETAIL, ARBITRARY_VALUES)
STAGES_PROGRESSING_BY_REASON_CODES = (INDUCTIVE_GATE,)
INCONCLUSIVE_FAILURE_KINDS = ("unwind", "vacuity")
_DEFINITE_OUTCOMES = (Outcome.PASS, Outcome.FAIL)
_OUTCOMES_WITHOUT_VERDICT = (Outcome.ERROR, Outcome.TIMEOUT, Outcome.SKIPPED)
INTEGRITY_STAGE = "integrity"
COMPILE_STAGE = "compile"
DETAILS_OF_UNCHECKED_PARTS = ("timeouts", "tool_errors", "problems", "properties_unresolved", "properties_unmodelled")
INCOMPLETE = " (incomplete)"
_LINE_NUMBER_IN_FINGERPRINT_RE = re.compile(r"@(.*?):(?:\d+|\?):")
_NUMBER_RE = re.compile(rf"\d+ (?:{CPU_TIME}|{WALL_CLOCK_TIME})|-?\d+")
_WAY_OUT_RE = re.compile(rf"(?:; | \(){WAY_OUT}.*?(?={re.escape(ALSO)}|\Z)", re.DOTALL)
CHOSEN_INPUT = "an input"
_NUMBER_PLACEHOLDER = "#"


def compare_key(failure: FailureReport) -> str:
    return _LINE_NUMBER_IN_FINGERPRINT_RE.sub(lambda m: f"@{m.group(1)}:", fingerprint(failure), count=1)


def _reason_code_key(code: ReasonCode) -> str:
    where = f"{code.location.file}:{code.location.function}" if code.location is not None else ""
    reason = CHOSEN_INPUT_RE.sub(CHOSEN_INPUT, _WAY_OUT_RE.sub("", code.detail))
    return f"{code.stage}:{code.code.value}@{where}:{_NUMBER_RE.sub(_NUMBER_PLACEHOLDER, reason)}"


def _lists_open_goals(stage: StageResult) -> bool:
    return stage.stage in PROOF_GATES and stage.outcome is Outcome.INCONCLUSIVE and bool(stage.failures)


def _definite_stages(vr: VerificationResult) -> frozenset[str]:
    return frozenset(s.stage for s in vr.stages if s.outcome in _DEFINITE_OUTCOMES)


def _build_failed(stage: StageResult) -> bool:
    return stage.stage != COMPILE_STAGE and stage.status is Status.COMPILE_ERROR


def _is_incomplete_failure(stage: StageResult) -> bool:
    if stage.outcome is not Outcome.FAIL:
        return False
    cases_without_verdict = stage.details.get("counts", {}).get("errors")
    return _build_failed(stage) or any((cases_without_verdict, *map(stage.details.get, DETAILS_OF_UNCHECKED_PARTS)))


def judged_stages(vr: VerificationResult) -> frozenset[str]:
    judged = _definite_stages(vr) | {s.stage for s in vr.stages if _lists_open_goals(s)}
    return judged - {s.stage for s in vr.stages if _is_incomplete_failure(s)}


def _reason_code_counter(vr: VerificationResult) -> Counter:
    return Counter(
        _reason_code_key(code)
        for stage in vr.stages
        if stage.stage in STAGES_PROGRESSING_BY_REASON_CODES
        for code in stage_reason_codes(stage)
    )


def _failure_counter(vr: VerificationResult) -> Counter:
    return Counter(compare_key(f) for f in vr.all_failures())


def _stage_failure_counter(vr: VerificationResult, stages: frozenset[str]) -> Counter:
    return Counter(compare_key(f) for s in vr.stages if s.stage in stages for f in s.failures)


def diff_failures(before: VerificationResult, after: VerificationResult) -> tuple[list[str], list[str]]:
    failing = _failure_counter(after)
    fixed = _stage_failure_counter(before, judged_stages(after)) - failing
    introduced = failing - _failure_counter(before)
    return sorted(fixed.elements()), sorted(introduced.elements())


def _reason_codes_are_a_verdict(vr: VerificationResult) -> bool:
    return not any(
        s.stage in STAGES_PROGRESSING_BY_REASON_CODES and s.outcome in _OUTCOMES_WITHOUT_VERDICT for s in vr.stages
    )


def _only_fixes(before: VerificationResult, after: VerificationResult) -> bool:
    fixed, introduced = diff_failures(before, after)
    codes_before, codes_after = _reason_code_counter(before), _reason_code_counter(after)
    if introduced or codes_after - codes_before:
        return False
    return bool(fixed) or (bool(codes_before - codes_after) and _reason_codes_are_a_verdict(after))


def _inconclusive_failure_counter(vr: VerificationResult) -> Counter:
    return Counter(compare_key(f) for f in vr.all_failures() if f.kind in INCONCLUSIVE_FAILURE_KINDS)


def _transition(stage_before: StageResult, after: VerificationResult) -> str:
    stage_after = after.stage(stage_before.stage)
    after_outcome = stage_after.outcome.value if stage_after else "missing"
    incomplete = INCOMPLETE if stage_after and _is_incomplete_failure(stage_after) else ""
    return f"{stage_before.stage}: {stage_before.outcome.value} -> {after_outcome}{incomplete}"


def _lost_verdicts(before: VerificationResult, after: VerificationResult) -> frozenset[str]:
    return _definite_stages(before) - _definite_stages(after)


def gates_not_rechecked(before: VerificationResult, after: VerificationResult) -> list[str]:
    settled = _lost_verdicts(before, after) | judged_stages(after)
    return [_transition(s, after) for s in _required_gates(before) if s.failures and s.stage not in settled]


def stage_regressions(before: VerificationResult, after: VerificationResult) -> list[str]:
    lost = _lost_verdicts(before, after)
    regressions = [_transition(s, after) for s in _required_gates(before) if s.stage in lost]
    introduced = _inconclusive_failure_counter(after) - _inconclusive_failure_counter(before)
    for key in introduced.elements():
        regressions.append(f"introduced inconclusive result {key}")
    return regressions


def _required_gates(vr: VerificationResult) -> list[StageResult]:
    return [s for s in vr.stages if s.required and s.stage != "spec"]


def all_gates_pass(vr: VerificationResult) -> bool:
    if vr.approval is not None and not vr.approval.approved:
        return False
    required = _required_gates(vr)
    return bool(required) and all(s.outcome is Outcome.PASS for s in required)


def goal_reached(vr: VerificationResult) -> bool:
    return is_success(vr.status) or all_gates_pass(vr)


def _proof_open_to_repair(stage: StageResult) -> bool:
    return (
        stage.stage in PROOF_GATES
        and stage.outcome is Outcome.INCONCLUSIVE
        and not unapplied_compile_flags(stage.details)
        and not gaps_outside_editable_code(stage.details)
        and not any(map(stage.details.get, DETAILS_NO_CONTRACT_REPAIRS))
        and not refused_library_calls(stage)
    )


def _open_gates(vr: VerificationResult) -> list[StageResult]:
    return [s for s in _required_gates(vr) if s.outcome is not Outcome.PASS]


def proof_repairable(vr: VerificationResult) -> bool:
    if vr.status is not Status.UNKNOWN:
        return False
    still_open = _open_gates(vr)
    return bool(still_open) and all(_proof_open_to_repair(s) for s in still_open)


def contracts_only_round(vr: VerificationResult) -> bool:
    return proof_repairable(vr) and any(s.stage == INDUCTIVE_GATE for s in _open_gates(vr))


def _is_proof_improvement(before: VerificationResult, after: VerificationResult) -> bool:
    return proof_repairable(after) and _only_fixes(before, after)


def _passes(vr: VerificationResult, stage: str) -> bool:
    result = vr.stage(stage)
    return result is not None and result.outcome is Outcome.PASS


def _gates_run_despite_integrity(vr: VerificationResult) -> frozenset[str]:
    return frozenset(s.stage for s in vr.stages if s.stage != INTEGRITY_STAGE and s.outcome is not Outcome.SKIPPED)


def _holds_ground(before: VerificationResult, after: VerificationResult, stages: frozenset[str]) -> bool:
    if any(_passes(before, stage) and not _passes(after, stage) for stage in stages):
        return False
    return not _stage_failure_counter(after, stages) - _stage_failure_counter(before, stages)


def _unblocks_integrity(before: VerificationResult, after: VerificationResult) -> bool:
    if _passes(before, INTEGRITY_STAGE) or not _passes(after, INTEGRITY_STAGE):
        return False
    return _holds_ground(before, after, _gates_run_despite_integrity(before))


def is_improvement(before: VerificationResult, after: VerificationResult) -> bool:
    if goal_reached(after):
        return True
    if proof_repairable(before):
        return _is_proof_improvement(before, after)
    if after.status not in DEFINITE_FAILURES:
        return False
    if stage_regressions(before, after):
        return False
    if _unblocks_integrity(before, after):
        return True
    if rank(after.status) > rank(before.status):
        return True
    if rank(after.status) < rank(before.status):
        return False
    return _only_fixes(before, after)
