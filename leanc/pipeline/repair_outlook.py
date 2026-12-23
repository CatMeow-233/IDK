from __future__ import annotations

from collections.abc import Callable, Iterator, Sequence
from itertools import product

from leanc.foundation.models import StageResult, VerificationResult
from leanc.foundation.status import Outcome, outcome_to_status
from leanc.pipeline.controller import aggregate, is_skipped_for

RULED_OUT = "the repair loop had already ruled this candidate out: no result of the remaining gates makes it an improvement"
BEST_OUTCOMES_OF_A_GATE = (Outcome.PASS, Outcome.FAIL)


def _assumed(gate: str, outcome: Outcome) -> StageResult:
    return StageResult(stage=gate, outcome=outcome, status=outcome_to_status(gate, outcome))


def _best_completions(stages: Sequence[StageResult], gates_left: Sequence[str]) -> Iterator[VerificationResult]:
    for outcomes in product(BEST_OUTCOMES_OF_A_GATE, repeat=len(gates_left)):
        completed = [*stages, *map(_assumed, gates_left, outcomes)]
        status, _ = aggregate(completed, approved=True)
        yield VerificationResult(run_id="", status=status, stages=completed)


def certainly_rejected(
    accepts: Callable[[VerificationResult], bool], stages: Sequence[StageResult], gates_left: Sequence[str]
) -> bool:
    return not any(accepts(completion) for completion in _best_completions(stages, gates_left))


def ruled_out_gates(vr: VerificationResult) -> list[str]:
    return [stage.stage for stage in vr.stages if is_skipped_for(stage, RULED_OUT)]
