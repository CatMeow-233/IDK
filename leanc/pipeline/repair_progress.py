from __future__ import annotations

import re
from collections import Counter

from leanc.backends.counterexample import fingerprint
from leanc.backends.wp.compile_flags import unapplied_compile_flags
from leanc.foundation.models import FailureReport, ReasonCode, StageResult, VerificationResult
from leanc.foundation.status import DEFINITE_FAILURES, Outcome, Status, is_success, rank
from leanc.pipeline.reason_codes import stage_reason_codes
from leanc.specs.model import INDUCTIVE_GATE

PROOF_GATES = ("wp", "lean", INDUCTIVE_GATE)
STAGES_PROGRESSING_BY_REASON_CODES = (INDUCTIVE_GATE,)
INCONCLUSIVE_FAILURE_KINDS = ("unwind", "vacuity")
_DEFINITE_OUTCOMES = (Outcome.PASS, Outcome.FAIL)
INTEGRITY_STAGE = "integrity"
_LINE_NUMBER_IN_FINGERPRINT_RE = re.compile(r"@(.*?):(?:\d+|\?):")
_NUMBER_RE = re.compile(r"\d+")
_NUMBER_PLACEHOLDER = "#"


def compare_key(failure: FailureReport) -> str:
    return _LINE_NUMBER_IN_FINGERPRINT_RE.sub(lambda m: f"@{m.group(1)}:", fingerprint(failure), count=1)


def _reason_code_key(code: ReasonCode) -> str:
    where = f"{code.location.file}:{code.location.function}" if code.location is not None else ""
    return f"{code.stage}:{code.code.value}@{where}:{_NUMBER_RE.sub(_NUMBER_PLACEHOLDER, code.detail)}"


def _reason_code_counter(vr: VerificationResult) -> Counter:
    return Counter(
        _reason_code_key(code)
        for stage in vr.stages
        if stage.stage in STAGES_PROGRESSING_BY_REASON_CODES
        for code in stage_reason_codes(stage)
    )


def _failure_counter(vr: VerificationResult) -> Counter:
    return Counter(compare_key(f) for f in vr.all_failures())


def _progress_counter(vr: VerificationResult) -> Counter:
    return _failure_counter(vr) + _reason_code_counter(vr)


def _diff(counted_before: Counter, counted_after: Counter) -> tuple[list[str], list[str]]:
    fixed = sorted((counted_before - counted_after).elements())
    introduced = sorted((counted_after - counted_before).elements())
    return fixed, introduced


def diff_failures(before: VerificationResult, after: VerificationResult) -> tuple[list[str], list[str]]:
    return _diff(_failure_counter(before), _failure_counter(after))


def _diff_progress(before: VerificationResult, after: VerificationResult) -> tuple[list[str], list[str]]:
    return _diff(_progress_counter(before), _progress_counter(after))


def _inconclusive_failure_counter(vr: VerificationResult) -> Counter:
    return Counter(compare_key(f) for f in vr.all_failures() if f.kind in INCONCLUSIVE_FAILURE_KINDS)


def stage_regressions(before: VerificationResult, after: VerificationResult) -> list[str]:
    regressions: list[str] = []
    for stage_before in before.stages:
        if stage_before.stage == "spec" or not stage_before.required or stage_before.outcome not in _DEFINITE_OUTCOMES:
            continue
        stage_after = after.stage(stage_before.stage)
        if stage_after is None or stage_after.outcome not in _DEFINITE_OUTCOMES:
            after_outcome = stage_after.outcome.value if stage_after else "missing"
            regressions.append(f"{stage_before.stage}: {stage_before.outcome.value} -> {after_outcome}")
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
    if not proof_repairable(after):
        return False
    fixed, introduced = _diff_progress(before, after)
    return bool(fixed) and not introduced


def _passes(vr: VerificationResult, stage: str) -> bool:
    result = vr.stage(stage)
    return result is not None and result.outcome is Outcome.PASS


def _stage_failure_counter(vr: VerificationResult, stages: frozenset[str]) -> Counter:
    return Counter(compare_key(f) for s in vr.stages if s.stage in stages for f in s.failures)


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
    fixed, introduced = _diff_progress(before, after)
    return bool(fixed) and not introduced and sum(_progress_counter(after).values()) < sum(
        _progress_counter(before).values()
    )
