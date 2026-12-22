from __future__ import annotations

from collections import Counter

from leanc.backends.wp.annotation_pass import kept_annotation_pass
from leanc.backends.wp.argv import StepLimitedSmokeTests, step_run_wall_limit
from leanc.backends.wp.entered_files import frama_c_unit_files, kept_text, without_machdep_directory
from leanc.backends.wp.failures import SourceLines, failure_diagnostic, smoke_test_failure
from leanc.backends.wp.framac_run import FramaCRun
from leanc.backends.wp.gate_state import WpGate
from leanc.backends.wp.smoke_budgets import step_budget, step_run_provers
from leanc.backends.wp.verdict import MAX_LISTED, Verdict, first_stop
from leanc.foundation.status import Outcome

WALL_LIMIT_REACHED = "timeout"


class StepLimitedRun(FramaCRun):
    def __init__(self, gate: WpGate, index: int, prover: str):
        super().__init__(gate)
        budget = step_budget(prover)
        self.record = {
            "prover": prover,
            "version": budget.version,
            "steps": budget.steps,
            "wall_limit_s": step_run_wall_limit(gate.ctx),
        }
        self.name = f"wp-smoke-{index}"
        self.work = gate.work / self.name
        self.report_key = f"{self.name}_report_json"
        self.provers = [prover]
        self.step_run = StepLimitedSmokeTests(prover, budget.steps)
        self.purpose = f" while {prover} repeated the smoke tests with a step budget"

    def _record_goals(self) -> None:
        self.record["goals"] = self.tally.smoke_entries

    def judged_prover_failures(self) -> list[dict]:
        return [entry for entry in self.tally.prover_failed if entry["smoke"]]


def repeat_smoke_tests(gate: WpGate, proof: FramaCRun) -> Verdict | None:
    runs = [StepLimitedRun(gate, index, prover) for index, prover in enumerate(step_run_provers(gate.wp.provers))]
    gate.details["smoke_tests"]["step_runs"] = [run.record for run in runs]
    for run in runs:
        problem = first_stop(
            run.execute,
            lambda run=run: _other_text_problem(proof, run),
            run.read_report,
            lambda run=run: _other_goals_problem(proof, run),
        )
        if problem is None:
            _add_contradictions(proof, run)
            problem = _starved_problem(run)
        if problem is not None and not proof.tally.smoke_failed:
            return problem
    gate.details["smoke_tests"]["passed"] = proof.tally.smoke_passed
    return None


def _add_contradictions(proof: FramaCRun, run: StepLimitedRun) -> None:
    gate = run.gate
    lines = SourceLines(gate.snapshot)
    known = {entry["goal"] for entry in proof.tally.smoke_failed}
    for entry in run.tally.smoke_failed:
        if entry["goal"] not in known:
            proof.tally.smoke_failed.append(entry)
            failure = smoke_test_failure(entry, lines, gate.target, run.report_ref)
            gate.failures.append(failure)
            gate.diagnostics.append(failure_diagnostic(failure))


def _goals(run: FramaCRun) -> Counter[tuple[str, int]]:
    return Counter([*((entry["goal"], entry["smoke"]) for entry in run.tally.entries), *run.console.unreachable_places])


def _other_goals_problem(proof: FramaCRun, run: StepLimitedRun) -> Verdict | None:
    if _goals(run) == _goals(proof):
        return None
    return Verdict(
        Outcome.ERROR,
        f"the step-limited run of {run.provers[0]} covers other goals than the proof run, so it does not show that "
        "every smoke test was repeated; no verdict",
    )


def _unit_texts(run: FramaCRun) -> dict[str, tuple[str, str]]:
    return {
        unit: (
            without_machdep_directory(kept_text(path), run.text_dir),
            without_machdep_directory(kept_annotation_pass(path) or "", run.text_dir),
        )
        for unit, path in frama_c_unit_files(run.gate.ctx, run.text_dir).items()
    }


def _other_text_problem(proof: FramaCRun, run: StepLimitedRun) -> Verdict | None:
    if _unit_texts(run) == _unit_texts(proof):
        return None
    return Verdict(
        Outcome.ERROR,
        f"Frama-C read another text of the editable sources in the step-limited run of {run.provers[0]} than in the "
        "proof run, so its smoke tests are not about the proved program; no verdict",
    )


def _starved_problem(run: StepLimitedRun) -> Verdict | None:
    starved = [entry["goal"] for entry in run.tally.smoke_entries if entry["verdict"] == WALL_LIMIT_REACHED]
    if not starved:
        return None
    return Verdict(
        Outcome.TIMEOUT,
        f"every goal was proved, but {run.provers[0]} did not use its step budget within {run.record['wall_limit_s']} s "
        f"on {len(starved)} smoke test(s) ({', '.join(starved[:MAX_LISTED])}), so nothing that is independent of the "
        "machine's load shows that the approved contract is free of contradictions; run again on a less busy machine "
        "or with a larger --timeout-scale",
    )
