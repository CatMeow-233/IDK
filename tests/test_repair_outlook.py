from __future__ import annotations

import random
import re
from collections import Counter
from collections.abc import Iterable
from pathlib import Path

import pytest
from inductive_repair_support import failure_code, stage_code

from leanc import backends
from leanc.foundation.models import FailureReport, ProviderInfo, StageResult, VerificationResult
from leanc.foundation.reasons import STAGE_REASON_CODES_DETAIL, Reason
from leanc.foundation.status import STATUS_OF_FAILED_STAGE, Outcome, Status, is_success, outcome_to_status, rank
from leanc.foundation.workspace import Workspace
from leanc.llm.base import RepairProposal
from leanc.pipeline import controller
from leanc.pipeline.controller import aggregate, is_skipped_for, verify
from leanc.pipeline.repair_loop import repair_loop
from leanc.pipeline.repair_outlook import RULED_OUT, certainly_rejected, ruled_out_gates
from leanc.pipeline.repair_progress import PROOF_GATES, is_improvement, proof_repairable
from leanc.specs.approval import approve_spec
from leanc.specs.loader import load_spec
from leanc.specs.model import GATE_ORDER, INDUCTIVE_GATE, Spec

FIRST_GATES = ("compile", "integrity")
GATES = (*FIRST_GATES, *(gate for gate in GATE_ORDER if gate not in FIRST_GATES))
GATES_WITHOUT_INTEGRITY = (*FIRST_GATES, "static_analysis")
OUTCOMES = (Outcome.PASS, Outcome.FAIL, Outcome.INCONCLUSIVE, Outcome.TIMEOUT, Outcome.ERROR)
OUTCOME_WEIGHTS = (6, 3, 3, 1, 1)
PAIRS = 4000
BACKENDS = Path(backends.__file__).parent
STATUS_OVERRIDE_RE = re.compile(r"status_override=Status\.(\w+)")
SOURCE = "src/safe_array.c"
HANGS = "/* hangs */\n"
STILL_FAILS_A_TEST = "/* fails a test */\n"


def _failure(gate: str, name: str, kind: str) -> FailureReport:
    return FailureReport(id=f"{gate}-{name}", kind=kind, tool=gate, description=name)


def _stage(gate: str, outcome: Outcome, names: Iterable[str] = (), kind: str = "counterexample") -> StageResult:
    failures = [_failure(gate, name, kind) for name in names]
    return StageResult(stage=gate, outcome=outcome, status=outcome_to_status(gate, outcome), failures=failures)


def _result(stages: list[StageResult]) -> VerificationResult:
    return VerificationResult(run_id="r", status=aggregate(stages, True)[0], stages=stages)


def _random_stage(rng: random.Random, gate: str, proofs_only: bool) -> StageResult:
    if proofs_only:
        outcome = rng.choice((Outcome.PASS, Outcome.INCONCLUSIVE)) if gate in PROOF_GATES else Outcome.PASS
    else:
        outcome = rng.choices(OUTCOMES, OUTCOME_WEIGHTS)[0]
    if outcome is Outcome.PASS:
        return _stage(gate, outcome)
    names = rng.sample("abcd", rng.choice((0, 1, 1, 2, 3)))
    kind = "unproved" if gate in PROOF_GATES else "counterexample" if outcome is Outcome.FAIL else "unwind"
    stage = _stage(gate, outcome, names, kind)
    if outcome is Outcome.FAIL and rng.random() < 0.3:
        stage.status, stage.details = rng.choice([(Status.COMPILE_ERROR, {}), (stage.status, {"tool_errors": ["crash"]})])
    if gate == INDUCTIVE_GATE:
        probes = [stage_code(Reason.VACUOUS_HARNESS, name) for name in rng.sample("xyz", rng.choice((0, 1, 2)))]
        stage.details[STAGE_REASON_CODES_DETAIL] = [*map(failure_code, stage.failures), *probes]
    return stage


def _random_result(
    rng: random.Random, gates: list[str], near: VerificationResult | None = None, proofs_only: bool = False
) -> VerificationResult:
    stages: list[StageResult] = []
    compiled = checked = True
    for gate in gates:
        if not compiled or (not checked and gate not in GATES_WITHOUT_INTEGRITY):
            stages.append(_stage(gate, Outcome.SKIPPED))
            continue
        same = near.stage(gate) if near is not None and rng.random() < 0.6 else None
        ran = same is not None and same.outcome is not Outcome.SKIPPED
        stages.append(same if ran else _random_stage(rng, gate, proofs_only))
        passed = stages[-1].outcome is Outcome.PASS
        compiled = compiled and (passed or gate != "compile")
        checked = checked and (passed or gate != "integrity")
    return _result(stages)


def _stopped(stages: list[StageResult], gates_left: list[str]) -> VerificationResult:
    return _result([*stages, *(_stage(gate, Outcome.SKIPPED) for gate in gates_left)])


def test_only_candidates_that_would_be_rejected_are_ruled_out():
    rng = random.Random(20261222)
    seen: Counter[str] = Counter()
    for _ in range(PAIRS):
        gates = [gate for gate in GATES if gate in FIRST_GATES or rng.random() < 0.75]
        before = _random_result(rng, gates, proofs_only=rng.random() < 0.5)
        if is_success(before.status):
            continue
        after = _random_result(rng, gates, near=before)
        accepted = is_improvement(before, after)
        seen["accepted"] += accepted
        for ran in range(len(FIRST_GATES), len(gates)):
            if certainly_rejected(lambda vr: is_improvement(before, vr), after.stages[:ran], gates[ran:]):
                seen["ruled out, proofs open" if proof_repairable(before) else "ruled out"] += 1
                assert not accepted
                assert not is_improvement(before, _stopped(after.stages[:ran], gates[ran:]))
                break
    assert min(seen["accepted"], seen["ruled out"], seen["ruled out, proofs open"]) > PAIRS // 40, seen


def test_a_backend_that_picks_the_status_of_its_failure_picks_the_worst_one():
    sources = [path.read_text(encoding="utf-8") for path in BACKENDS.rglob("*.py")]
    chosen = {Status[name] for source in sources for name in STATUS_OVERRIDE_RE.findall(source)}
    assert chosen == {Status.COMPILE_ERROR}
    assert all(rank(Status.COMPILE_ERROR) <= rank(STATUS_OF_FAILED_STAGE[gate]) for gate in GATES)


class _Provider:
    info = ProviderInfo(name="scripted-test", model=None, real_llm=False)

    def __init__(self, *answers: str):
        self.answers = answers
        self.shown_attempts: list[int | None] = []

    def propose_patch(self, req) -> RepairProposal:
        self.shown_attempts.append(None if req.last_attempt is None else req.last_attempt.round)
        return RepairProposal(root_cause="r", rationale="r", files={SOURCE: self.answers[req.round - 1]})


@pytest.fixture
def stub_gates(monkeypatch) -> list[str]:
    ran: list[str] = []

    def runner(gate: str):
        def run(ctx) -> StageResult:
            ran.append(gate)
            source = (ctx.snapshot_dir / SOURCE).read_text(encoding="utf-8")
            if gate == "sanitizer" and HANGS in source:
                return _stage(gate, Outcome.TIMEOUT)
            if gate == "sanitizer" or (gate == "cbmc" and STILL_FAILS_A_TEST not in source):
                return _stage(gate, Outcome.FAIL, ["bug"])
            return _stage(gate, Outcome.PASS)

        return run

    for gate in GATES:
        monkeypatch.setitem(controller._GATE_RUNNERS, gate, runner(gate))
    return ran


@pytest.fixture
def approved_example(example_copy, needs_toolchain, stub_gates) -> tuple[Path, Spec]:
    root: Path = example_copy("safe_array_get")
    spec = load_spec(root / "spec.yaml")
    approve_spec(spec, "spec.yaml", Workspace(root), approved_by="tester")
    return root, spec


@pytest.mark.parametrize(
    "failing, asked_after, why_cbmc_is_skipped",
    [
        ("compile", [], controller.COMPILATION_FAILED),
        ("integrity", ["integrity", "static_analysis"], controller.INTEGRITY_FAILED),
    ],
)
def test_a_gate_blocked_for_another_reason_keeps_that_reason(
    approved_example, tmp_path, monkeypatch, failing, asked_after, why_cbmc_is_skipped
):
    root, spec = approved_example
    monkeypatch.setitem(controller._GATE_RUNNERS, failing, lambda ctx: _stage(failing, Outcome.FAIL, ["bug"]))
    asked: list[str] = []

    def never_gives_up(stages: list[StageResult], gates_left: list[str]) -> None:
        asked.append(stages[-1].stage)

    result = verify(root / "spec.yaml", project_root=root, run_dir=tmp_path, spec=spec, give_up=never_gives_up)
    assert asked == asked_after
    assert is_skipped_for(result.stage("cbmc"), why_cbmc_is_skipped)


def test_a_ruled_out_candidate_skips_the_remaining_gates_and_an_open_one_does_not(approved_example, stub_gates, tmp_path):
    root, spec = approved_example
    source = (root / SOURCE).read_text(encoding="utf-8")
    initial = verify(root / "spec.yaml", project_root=root, run_dir=tmp_path / "init", spec=spec)
    assert stub_gates.count("cbmc") == 1 and ruled_out_gates(initial) == []
    provider = _Provider(source + HANGS, source + STILL_FAILS_A_TEST, source + STILL_FAILS_A_TEST)
    outcome = repair_loop(
        root / "spec.yaml", spec, root, provider, initial, run_dir=tmp_path / "rep", max_rounds=len(provider.answers)
    )
    hanging, still_open, _ = outcome.rounds
    assert stub_gates.count("sanitizer") == 3 and stub_gates.count("cbmc") == 2
    record = VerificationResult.model_validate_json((tmp_path / "rep" / hanging.verification_path).read_text())
    assert record.stage("cbmc").outcome is Outcome.SKIPPED and RULED_OUT in record.stage("cbmc").summary
    assert hanging.reverted and hanging.note.endswith("(not run, the candidate was already ruled out: cbmc)")
    assert "cbmc: FAIL" not in hanging.note
    assert not still_open.reverted and still_open.note.startswith("accepted")
    assert provider.shown_attempts == [None, 1, None], "an accepted candidate is not shown as rejected"
