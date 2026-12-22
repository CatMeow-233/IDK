from __future__ import annotations

from collections import Counter

from leanc.backends.wp.annotation_pass import kept_annotation_pass
from leanc.backends.wp.cpu_limited_provers import SMOKE_TEST_CPU_LIMIT_S, cpu_limited_why3_config
from leanc.backends.wp.entered_files import frama_c_unit_files, kept_text, without_machdep_directory
from leanc.backends.wp.failures import SourceLines, failure_diagnostic, smoke_test_failure
from leanc.backends.wp.framac_run import FramaCRun
from leanc.backends.wp.gate_state import WpGate
from leanc.backends.wp.verdict import Verdict, first_stop
from leanc.foundation.status import Outcome


class CpuLimitedRun(FramaCRun):
    def __init__(self, gate: WpGate, index: int, prover: str):
        super().__init__(gate)
        self.record = {"prover": prover, "cpu_limit_s": SMOKE_TEST_CPU_LIMIT_S}
        self.name = f"wp-smoke-{index}"
        self.work = gate.work / self.name
        self.report_key = f"{self.name}_report_json"
        self.provers = [prover]
        self.smoke_test_prover = prover
        self.purpose = (
            f" after every goal was proved, while {prover} repeated each smoke test with {SMOKE_TEST_CPU_LIMIT_S} s of CPU "
            "time (a busy machine needs longer for it: run again or raise wp.timeout_s)"
        )

    def execute(self) -> Verdict | None:
        self.gate.start_time_allowance()
        return self._limit_provers() or super().execute()

    def _limit_provers(self) -> Verdict | None:
        if self.why3_conf is None:
            return Verdict(Outcome.ERROR, "why3 was not found next to frama-c, so the provers' CPU time cannot be limited")
        try:
            self.why3_conf = cpu_limited_why3_config(self.why3_conf, self.work / "provers")
        except OSError as exc:
            return Verdict(Outcome.ERROR, f"cannot prepare the CPU-limited provers: {exc}")
        return None

    def _record_goals(self) -> None:
        self.record["goals"] = self.tally.smoke_entries

    def judged_prover_failures(self) -> list[dict]:
        return [entry for entry in self.tally.prover_failed if entry["smoke"]]


def repeat_smoke_tests(gate: WpGate, proof: FramaCRun) -> Verdict | None:
    evidence = gate.details["smoke_tests"]
    evidence["cpu_limited_runs"] = []
    for index, prover in enumerate(gate.wp.provers):
        run = CpuLimitedRun(gate, index, prover)
        evidence["cpu_limited_runs"].append(run.record)
        problem = first_stop(
            run.execute,
            lambda run=run: _other_text_problem(proof, run),
            run.read_report,
            lambda run=run: _other_goals_problem(proof, run),
        )
        if problem is not None:
            return problem
        if run.tally.smoke_failed:
            _report_contradictions(proof, run)
            break
    evidence["passed"] = proof.tally.smoke_passed
    return None


def _report_contradictions(proof: FramaCRun, run: CpuLimitedRun) -> None:
    gate = run.gate
    lines = SourceLines(gate.snapshot)
    proof.tally.smoke_failed += run.tally.smoke_failed
    failures = [smoke_test_failure(entry, lines, gate.target, run.report_ref) for entry in run.tally.smoke_failed]
    gate.failures += failures
    gate.diagnostics += [failure_diagnostic(failure) for failure in failures]


def _goals(run: FramaCRun) -> Counter[tuple[str, int]]:
    return Counter([*((entry["goal"], entry["smoke"]) for entry in run.tally.entries), *run.console.unreachable_places])


def _other_goals_problem(proof: FramaCRun, run: CpuLimitedRun) -> Verdict | None:
    if _goals(run) == _goals(proof):
        return None
    return Verdict(
        Outcome.ERROR,
        f"the CPU-limited run of {run.provers[0]} covers other goals than the proof run, so it does not show that "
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


def _other_text_problem(proof: FramaCRun, run: CpuLimitedRun) -> Verdict | None:
    if _unit_texts(run) == _unit_texts(proof):
        return None
    return Verdict(
        Outcome.ERROR,
        f"Frama-C read another text of the editable sources in the CPU-limited run of {run.provers[0]} than in the "
        "proof run, so its smoke tests are not about the proved program; no verdict",
    )
