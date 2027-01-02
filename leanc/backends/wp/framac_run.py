from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from leanc.backends.cbmc.preprocess import pinned_build_time
from leanc.backends.termination import OUT_OF_MEMORY_SIGNALS, signal_name, trusted_tool_terminating_signal
from leanc.backends.wp.argv import MAX_PROVER_MEMORY_MB, build_wp_argv, prover_memory_limit_mb
from leanc.backends.wp.console import ConsoleSummary, contract_merge_warning, parse_console
from leanc.backends.wp.corrections import corrections_module
from leanc.backends.wp.entered_files import FRAMA_C_TEXT_DIR
from leanc.backends.wp.failures import located_error_diagnostics
from leanc.backends.wp.gate_state import STAGE, WpGate
from leanc.backends.wp.goals import GoalTally, is_goal_list, tally_goals
from leanc.backends.wp.installation import framac_share_dir
from leanc.backends.wp.verdict import MAX_LISTED, NO_OBLIGATION_RULE_ID, Verdict, excerpt
from leanc.foundation.redact import redact
from leanc.foundation.runner import ProcResult
from leanc.foundation.status import Outcome
from leanc.toolchain.framac import INSTALL_HINT

MAX_RECORDED_WARNINGS = 100
MAX_MERGE_RECORD_CHARS = 300
MAX_MERGE_SUMMARY_CHARS = 200
MAX_CONSOLE_TAIL = 400
SMOKE_TEST_PROVER_FAILURE = (
    "; a smoke test whose prover failed does not show that the hypotheses are free of contradictions: simplify the "
    "contract or drop the prover from wp.provers"
)
Z3_AND_FLOATS = (
    "; z3 4.8.12 needs more memory than that for WP's theory of float and double: take z3 out of wp.provers for such a program"
)

CACHED_PROOF_RULE_ID = "cached-proof"


def _rejected_contract_merge(merge: str) -> Verdict:
    return Verdict(
        Outcome.ERROR,
        "Frama-C merged a second ACSL contract into an approved one ("
        + merge.strip()[:MAX_MERGE_SUMMARY_CHARS]
        + "): editable code must not add contracts to the target or to header functions; no verdict",
        rule_ids=("contract-merge",),
    )


class FramaCRun:
    def __init__(self, gate: WpGate):
        self.gate = gate
        self.record: dict[str, Any] = gate.details
        self.name = STAGE
        self.work = gate.work
        self.report_key = "report_json"
        self.report_ref: str | None = None
        self.provers = list(gate.wp.provers)
        self.why3_conf = gate.why3_conf
        self.smoke_test_prover: str | None = None
        self.purpose = ""
        self.proc: ProcResult
        self.console = ConsoleSummary()
        self.goals: list[dict] = []
        self.tally = GoalTally()

    @property
    def report(self) -> Path:
        return self.gate.raw_root / f"{self.name}-report.json"

    @property
    def text_dir(self) -> Path:
        return self.work / FRAMA_C_TEXT_DIR

    def execute(self) -> Verdict | None:
        return (
            self._prepare_directories()
            or self._run()
            or self._check_process()
            or self._read_console()
            or self._check_framac_exit()
        )

    def read_report(self) -> Verdict | None:
        return self._load_report() or self._check_report() or self._tally_goals() or self._check_goal_consistency()

    def _prepare_directories(self) -> Verdict | None:
        try:
            for directory in (self.work / "session", self.work / "out", self.text_dir):
                directory.mkdir(parents=True, exist_ok=True)
            self.report.unlink(missing_ok=True)
        except OSError as exc:
            return Verdict(Outcome.ERROR, f"cannot prepare the Frama-C run: {exc}")
        return None

    def _run(self) -> Verdict | None:
        gate = self.gate
        argv = build_wp_argv(
            gate.ctx,
            gate.fc,
            report_json=self.report,
            work_dir=self.work,
            why3_conf=self.why3_conf,
            corrections=corrections_module(gate),
            enum_types=gate.enum_types,
            smoke_test_prover=self.smoke_test_prover,
        )
        env = {"TMPDIR": str(self.text_dir), **pinned_build_time(gate.ctx)}
        self.proc = gate.invoke(self.name, "frama-c", argv, gate.limits, env)
        return None

    def _console_text(self) -> str:
        return self.proc.stdout + "\n" + self.proc.stderr

    def _check_process(self) -> Verdict | None:
        proc = self.proc
        if proc.error:
            return Verdict(Outcome.ERROR, f"frama-c could not be started: {proc.error} ({INSTALL_HINT})")
        if proc.timed_out:
            return Verdict(
                Outcome.TIMEOUT,
                f"Frama-C/WP timed out after {self.gate.limits.timeout_s:g}s{self.purpose} "
                f"(wp.timeout_s={self.gate.wp.timeout_s:g}, timeout scale {self.gate.ctx.options.timeout_scale:g}; a busy "
                "machine needs longer: run again or raise wp.timeout_s); no verdict",
            )
        if proc.output_truncated:
            return Verdict(
                Outcome.ERROR, f"Frama-C output exceeded {self.gate.limits.max_output_bytes} bytes and was truncated"
            )
        return None

    def _read_console(self) -> Verdict | None:
        console_text = self._console_text()
        self.console = parse_console(console_text)
        merge = contract_merge_warning(console_text)
        if merge is not None:
            self.record["contract_merge"] = merge[:MAX_MERGE_RECORD_CHARS]
            return _rejected_contract_merge(merge)
        console = self.console
        self.record["console"] = {
            "proved": console.proved,
            "total": console.total,
            "categories": console.categories,
            "smoke": list(console.smoke),
        }
        self.record["warnings"] = console.warnings[:MAX_RECORDED_WARNINGS]
        return None

    def _check_framac_exit(self) -> Verdict | None:
        proc = self.proc
        sig = trusted_tool_terminating_signal(proc)
        if sig is not None:
            possibly_oom = sig in OUT_OF_MEMORY_SIGNALS
            hint = f" (possibly out of memory: wp.memory_mb={self.gate.wp.memory_mb})" if possibly_oom else ""
            return Verdict(Outcome.ERROR, f"Frama-C was killed by {signal_name(sig)}{hint}")
        if self.console.errors or proc.exit_code != 0:
            located = located_error_diagnostics(self.console.messages)
            self.gate.diagnostics += located
            errors = [f"{error.location.short()}: {error.message}" for error in located]
            errors += [error for error in self.console.errors if not located_error_diagnostics([error])]
            shown = excerpt(errors) or redact(self._console_text().strip())[-MAX_CONSOLE_TAIL:]
            return Verdict(
                Outcome.ERROR,
                f"Frama-C failed (exit code {proc.exit_code}): {shown} - the program or its ACSL annotations could "
                "not be parsed / type-checked, or a prover is not configured; no verdict",
            )
        if self.console.cached:
            return Verdict(
                Outcome.ERROR,
                f"WP reported cached proof results ({excerpt(self.console.cached)}) although the cache "
                "is disabled; a verdict must come from this run",
                rule_ids=(CACHED_PROOF_RULE_ID,),
            )
        return None

    def _load_report(self) -> Verdict | None:
        try:
            self.goals = json.loads(self.report.read_text(encoding="utf-8"))
        except FileNotFoundError:
            if not self.console.no_goals:
                return Verdict(Outcome.ERROR, "Frama-C/WP produced no JSON report (-wp-report-json); no verdict")
            self.goals = []
        except (OSError, ValueError) as exc:
            return Verdict(Outcome.ERROR, f"cannot parse the WP JSON report: {exc}")
        self.report_ref = self.gate.ctx.relrun(self.report) if self.report.is_file() else None
        self.gate.details["raw"][self.report_key] = self.report_ref
        return None

    def _check_report(self) -> Verdict | None:
        goals = self.goals
        if not is_goal_list(goals):
            return Verdict(Outcome.ERROR, "the WP JSON report has an unexpected structure; no verdict")
        cached = [goal["goal"] for goal in goals if goal.get("cached")]
        if cached:
            return Verdict(
                Outcome.ERROR,
                f"WP reported cached results for {len(cached)} goal(s) "
                f"({', '.join(cached[:MAX_LISTED])}); a verdict must come from this run",
                rule_ids=(CACHED_PROOF_RULE_ID,),
            )
        if self.console.total is None:
            if self.console.no_goals or not goals:
                return Verdict(Outcome.INCONCLUSIVE, "WP generated no proof obligation at all; nothing was verified", rule_ids=(NO_OBLIGATION_RULE_ID,))
            return Verdict(Outcome.ERROR, "the Frama-C output has no 'Proved goals: N / M' summary; no verdict")
        return None

    def _tally_goals(self) -> Verdict | None:
        tally = tally_goals(
            self.goals, target=self.gate.target, snapshot=str(self.gate.snapshot), share=framac_share_dir(self.gate.fc)
        )
        self.tally = tally
        self._record_goals()
        return None

    def _record_goals(self) -> None:
        tally = self.tally
        self.record["goals"] = tally.entries
        self.record["goals_by_verdict"] = tally.by_verdict
        smoke_tests = tally.smoke_total + len(self.console.unreachable_places)
        self.record["smoke_tests"] = {"passed": tally.smoke_passed, "total": smoke_tests}
        self.record["goals_total"] = self.console.total
        self.record["goals_proved"] = self.console.proved

    def judged_prover_failures(self) -> list[dict]:
        return self.tally.prover_failed

    def _check_goal_consistency(self) -> Verdict | None:
        console = self.console
        tally = self.tally
        if not self._goal_totals_agree():
            return Verdict(
                Outcome.ERROR,
                f"inconsistent WP output: {tally.passed}/{len(tally.entries)} goals of the JSON report passed "
                f"(+{console.goals_discharged_without_prover()} discharged without a prover, "
                f"{len(console.unreachable_places)} smoke tests failed on unreachable code) but the console reports "
                f"{console.proved}/{console.total}; no verdict",
            )
        if not self._smoke_counts_agree():
            return Verdict(
                Outcome.ERROR,
                f"inconsistent WP output: smoke tests {console.smoke[0]}/{console.smoke[1]} on the "
                f"console vs {tally.smoke_reported_passed}/{tally.smoke_total} in the JSON report; no verdict",
            )
        return self._prover_failure()

    def _goal_totals_agree(self) -> bool:
        console = self.console
        discharged = console.goals_discharged_without_prover()
        total = len(self.tally.entries) + discharged + len(console.unreachable_places)
        return (self.tally.passed + discharged, total) == (console.proved, console.total)

    def _smoke_counts_agree(self) -> bool:
        passed, total = self.console.smoke
        not_passed = self.tally.smoke_total - self.tally.smoke_reported_passed
        counted_per_refuting_prover = not_passed <= total - passed <= not_passed * len(self.provers)
        return passed == self.tally.smoke_reported_passed and counted_per_refuting_prover

    def _prover_failure(self) -> Verdict | None:
        failed = self.judged_prover_failures()
        if not failed:
            return None
        names = ", ".join(str(entry["goal"]) for entry in failed[:MAX_LISTED])
        on_smoke_test = SMOKE_TEST_PROVER_FAILURE if any(entry["smoke"] for entry in failed) else ""
        on_floats = Z3_AND_FLOATS if any(prover.startswith("z3") for prover in self.provers) else ""
        memory_mb = self.gate.wp.memory_mb
        return Verdict(
            Outcome.ERROR,
            f"prover failure on {len(failed)} goal(s) ({names}){self.purpose}: the prover crashed, ran out of memory "
            f"({prover_memory_limit_mb(memory_mb)} MB per prover: half of wp.memory_mb={memory_mb}, at most "
            f"{MAX_PROVER_MEMORY_MB}) or is not usable ({', '.join(self.provers)}){on_floats}{on_smoke_test}; no verdict",
        )
