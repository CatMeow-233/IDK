from __future__ import annotations

import time
from collections.abc import Sequence
from dataclasses import dataclass, field
from itertools import chain
from typing import Any

from leanc.backends.approved_view import APPROVED_FILE_PROBLEMS
from leanc.backends.cbmc.arbitrary_values import ARBITRARY_VALUE_RULE_ID, ARBITRARY_VALUES, arbitrary_values, no_certain_answer
from leanc.backends.cbmc.assumptions import native_replay_statement
from leanc.backends.cbmc.cost import cost_figures
from leanc.backends.cbmc.evaluation_order import EVALUATION_ORDER_DETAIL, EVALUATION_ORDER_RULE_ID
from leanc.backends.cbmc.flag_effects import UNAPPLIED_FLAG_RULE_ID, static_flag_refusal
from leanc.backends.cbmc.harness_assertions import switched_off_in_the_harness
from leanc.backends.cbmc.insertions import PointerChecks
from leanc.backends.cbmc.known_objects import SecondRun
from leanc.backends.cbmc.library_models import BLOCK_SIZE_RULE_ID, BLOCKS_OF_BYTES_NOTE, WRONG_BLOCK_SIZE, beside_the_block_sizes
from leanc.backends.cbmc.native_replay import CONTRADICTION_DETAIL, DETAIL_KEY, CheckedHarness, replay_harness, start_replay_build
from leanc.backends.cbmc.output import PROPERTY_HOLDS
from leanc.backends.cbmc.properties import CLAIMS_DETAIL, tally_properties
from leanc.backends.cbmc.second_solver import how_it_ran, solver_name, solver_statements
from leanc.backends.cbmc.symbol_names import misread_names
from leanc.backends.cbmc.unknown_pointers import (
    UNKNOWN_POINTER_RULE_ID, UNKNOWN_POINTERS_DETAIL, Proof, pointers_made_from_integers, unknown_pointer_diagnostic,
)
from leanc.backends.counterexample.locations import location_from_cbmc
from leanc.backends.counterexample.trace import steps_of
from leanc.backends.inductive.bounded_look import LOOK_DETAIL, look_without_contracts, shown_refutations
from leanc.backends.inductive.build import build_inductive
from leanc.backends.inductive.build_result import InductiveBuild
from leanc.backends.inductive.checks import (
    claims_of_the_approved_files,
    harness_assertion_counts,
    harness_rule_problem,
    missing_assertions_problem,
    nothing_checked_problem,
    property_class_counts,
    undecided_problem,
    unmodelled_functions,
)
from leanc.backends.inductive.evidence import EvidencedLoop, loop_evidence
from leanc.backends.inductive.findings import (
    Finding,
    callee_findings,
    failures,
    not_holding,
    property_findings,
    reason_codes,
)
from leanc.backends.inductive.library_calls import allocators_left
from leanc.backends.inductive.lost_accesses import lost_access_problem
from leanc.backends.inductive.preprocess import approved_harness_problem
from leanc.backends.inductive.probes import expected_probes, is_probe, judge_probes
from leanc.backends.inductive.problems import STAGE, BuildProblem, of_the_tool, refused, unsupported
from leanc.backends.inductive.program import BuildMode
from leanc.backends.inductive.remedies import in_the_words_of_the_code, with_remedies
from leanc.backends.inductive.runs import (
    INDUCTIVE_CHECKS,
    CheckedRun,
    checked_run,
    inductive_unwind,
    listed_properties,
    probe_names,
    start_vacuity,
)
from leanc.backends.inductive.scope import ScopeInputs, no_claim_statements, scope_details, scope_statements
from leanc.backends.inductive.assigned_ranges import COMPLETENESS_CHECK, incomplete_ranges
from leanc.backends.inductive.steps import ToolSteps
from leanc.foundation.inductive_scope import SUBOBJECT_GAP_SHORT
from leanc.foundation.models import Diagnostic, StageResult, ToolInvocation
from leanc.foundation.reasons import STAGE_REASON_CODES_DETAIL, Reason
from leanc.foundation.status import Outcome, outcome_to_status
from leanc.rules.inserted_checks import KNOWN_OBJECT
from leanc.rules.pointer_bytes import copied_pointers
from leanc.rules.pointer_stores import LostStore
from leanc.toolchain.context import BackendContext

TOOL = "cbmc"
GENERIC_REASONS = {Outcome.ERROR: Reason.TOOL_ERROR, Outcome.TIMEOUT: Reason.GATE_TIMEOUT}
MAX_SUMMARY_DETAILS = 2
INCONCLUSIVE_HEAD = "inductive verdict inconclusive (no VERIFIED_INDUCTIVE): "
ALSO = ". Also found before the gate stopped: "
PASS_GAPS = (
    "known gaps: harness code other than LEANC_ASSUME narrows the covered states without being listed (review the "
    f"whole harness), {SUBOBJECT_GAP_SHORT}, and library string functions with loops fail closed"
)


@dataclass
class _Runs:
    unwind: int = 0
    version: str | None = None
    platform: str | None = None
    unwind_cut: bool = False
    counts: bool = False
    loops: dict[str, EvidencedLoop] = field(default_factory=dict)
    property_classes: dict[str, int] = field(default_factory=dict)
    checks: list[dict] = field(default_factory=list)
    probes: list[dict] = field(default_factory=list)
    refuted: list[dict] = field(default_factory=list)


@dataclass
class _Gate:
    ctx: BackendContext
    started: float
    build: InductiveBuild = field(default_factory=InductiveBuild)
    details: dict[str, Any] = field(default_factory=dict)
    invocations: list[ToolInvocation] = field(default_factory=list)
    diagnostics: list[Diagnostic] = field(default_factory=list)
    findings: list[Finding] = field(default_factory=list)
    runs: _Runs = field(default_factory=_Runs)
    misread_names: dict[str, list[Diagnostic]] = field(default_factory=dict)
    exact_stores: frozenset[LostStore] = frozenset()
    in_the_harness: list[str] = field(default_factory=list)

    def absorb_build(self, build: InductiveBuild) -> None:
        self.build = build
        self.invocations.extend(build.invocations)
        self.details.update(build.details())
        self.details.update(
            {
                "sandbox": self.ctx.sandbox.kind,
                "functions": list(self.ctx.spec.inductive.functions) if self.ctx.spec.inductive else [],
                "harness_assumptions": list(build.harness_assumptions),
                "check_classes": list(INDUCTIVE_CHECKS),
                CLAIMS_DETAIL: None,
                "raw": {},
                "cost": {},
                "solver": {},
                "notes": self.details.get("notes", []),
            }
        )

    def record_approved_file_problems(self, dependent: BuildProblem | None) -> None:
        harness = self.ctx.spec.inductive.harness
        in_the_harness = [call for call in self.build.refused_calls if call.location and call.location.file == harness]
        loops = self.build.problem.in_the_harness if self.build.problem else ()
        self.details[APPROVED_FILE_PROBLEMS] = [*(call.describe() for call in in_the_harness), *loops, *self.misread_names, *self.in_the_harness]
        harness_tree = self.build.trees[-1:] if self.details.get(UNKNOWN_POINTERS_DETAIL) else ()
        made = sorted(set(pointers_made_from_integers(harness_tree)))
        self.details[APPROVED_FILE_PROBLEMS] += [unknown_pointer_diagnostic(made).message] if made else []
        if dependent is not None:
            self.diagnostics.extend(dependent.diagnostics)
            self.details[APPROVED_FILE_PROBLEMS] += [found.message for found in dependent.diagnostics]

    def absorb_steps(self, steps: ToolSteps) -> None:
        self.invocations.extend(steps.invocations)
        self.details["argv"].update(steps.argv)

    def record(self, mode: BuildMode, checked: CheckedRun) -> None:
        self.details["raw"][mode.value] = checked.run.raw_ref
        self.details["cost"][mode.value] = cost_figures(checked.run.output)
        if not checked.run.proc.timed_out:
            self.details["solver"][mode.value] = solver_name(self.ctx, checked.run.proc)
        if checked.run.proc.earlier:
            self.details["notes"].append(f"CBMC ({checked.run.mode} run): {how_it_ran(self.ctx, checked.run.proc)}")
        self.diagnostics.extend(checked.diagnostics)
        self.runs.version = self.runs.version or checked.version
        self.runs.platform = self.runs.platform or checked.run.output.platform

    def finish(self, outcome: Outcome, summary: str) -> StageResult:
        self.details[STAGE_REASON_CODES_DETAIL] = [] if outcome is Outcome.PASS else reason_codes(self.findings)
        self.details["cbmc_version"] = self.runs.version
        self.details["unwind"] = self.runs.unwind or None
        inputs = ScopeInputs(self.runs.unwind, self.runs.version, self.runs.platform, self.runs.loops, self.details[CLAIMS_DETAIL])
        if self.ctx.spec.inductive is not None:
            self.details["scope"] = scope_details(self.ctx, self.build, inputs, self.runs.property_classes)
        if outcome is Outcome.PASS:
            statements = scope_statements(self.ctx, self.build, inputs)
            replayed = native_replay_statement(self.details[DETAIL_KEY])
            self.details["assumptions"] = [*statements, replayed, *solver_statements(self.details["solver"])]
        else:
            self.details["assumptions"] = no_claim_statements(outcome)
        result = StageResult(
            stage=STAGE,
            outcome=outcome,
            status=outcome_to_status(STAGE, outcome),
            summary=summary,
            diagnostics=[*chain.from_iterable(finding.diagnostics() for finding in self.findings), *self.diagnostics],
            failures=failures(self.findings),
            invocations=self.invocations,
            details=self.details,
            duration_s=round(time.monotonic() - self.started, 3),
        )
        return in_the_words_of_the_code(result, self.build.names)

    def stop(self, problem: BuildProblem, of_the_harness: BuildProblem | None = None) -> StageResult:
        earlier = list(self.findings)
        self.diagnostics += [found for found in problem.diagnostics if found not in self.diagnostics]
        if GENERIC_REASONS.get(problem.outcome) is not problem.reason:
            self.findings.insert(0, Finding(problem.reason, problem.describe(), problem.location))
        types = f" ({'; '.join(self.build.names.types_in_conflict)})" if self.build.names.types_in_conflict and problem.outcome is Outcome.ERROR else ""
        summary = problem.describe() + types + (ALSO + findings_summary(earlier) if earlier else "")
        summary += "" if of_the_harness is None else ALSO + of_the_harness.describe()
        return self.finish(problem.outcome, summary)

    def harness_text(self) -> str:
        harness = self.ctx.spec.inductive.harness
        return (self.ctx.snapshot_dir / harness).read_text(encoding="utf-8", errors="replace")

    def verify(self, steps: ToolSteps) -> BuildProblem | None:
        harness = self.ctx.spec.inductive.harness
        checked = checked_run(steps, BuildMode.VERIFY, self.build.verify.instrumented, self.runs.unwind)
        self.record(BuildMode.VERIFY, checked)
        if checked.problem is not None:
            return checked.problem
        allocators = allocators_left(steps, self.build.verify.instrumented, self.build.library, checked.results)
        if isinstance(allocators, BuildProblem):
            return allocators
        blocks_are_bytes = self.build.with_blocks_of_bytes is None
        results = beside_the_block_sizes(checked.results, allocators, blocks_are_bytes=blocks_are_bytes)
        if results is None:
            return refused(BLOCK_SIZE_RULE_ID, WRONG_BLOCK_SIZE)
        incomplete = incomplete_ranges(not_holding(results), self.build.contracts)
        if incomplete and not blocks_are_bytes:
            return refused("assigned-range", incomplete[0].detail)
        self.runs.counts = True
        self.runs.checks = results
        tally = tally_properties(results)
        self.runs.property_classes = property_class_counts(results)
        self.runs.unwind_cut = bool(tally.unwinding_failed)
        in_source, listed = harness_assertion_counts(results, self.harness_text(), harness)
        self.details["properties"] = {
            "total": tally.checked,
            "holding": tally.holding,
            "not_holding": len(not_holding(results)),
            "undecided": len(tally.undecided),
            "unwinding_assertions": tally.unwinding_total,
        }
        self.details[CLAIMS_DETAIL] = claims_of_the_approved_files(results, self.ctx.spec.sources.editable)
        self.details["harness_assertions"] = {"in_source": in_source, "cbmc_properties": listed}
        for problem in (
            undecided_problem(tally),
            harness_rule_problem(results),
            nothing_checked_problem(tally),
            missing_assertions_problem(in_source, listed, harness),
        ):
            if problem is not None:
                return problem
        evidence = loop_evidence(results, self.build.contracts, harness)
        if evidence.problem is not None and evidence.problem.outcome is Outcome.ERROR:
            return evidence.problem
        self.runs.loops = evidence.loops
        if evidence.problem is not None:
            self.findings.append(Finding(evidence.problem.reason, evidence.problem.describe()))
        unmodelled = unmodelled_functions(checked.run.output, self.build.bodiless)
        self.details["unmodelled_bodiless"] = unmodelled
        self.findings += incomplete
        failed = [result for result in not_holding(results) if result.get("property") != COMPLETENESS_CHECK]
        self.findings += with_remedies(property_findings(failed, frozenset(unmodelled), checked.run.raw_ref), self.build)
        self.findings += callee_findings(unmodelled)
        self.find_arbitrary_values(checked)
        return None

    def find_arbitrary_values(self, checked: CheckedRun) -> None:
        values = arbitrary_values(checked.run.output.messages)
        found = Finding(Reason.GATE_INCONCLUSIVE, no_certain_answer(values), values[0].location, rule_id=ARBITRARY_VALUE_RULE_ID) if values else None
        if found is not None and found not in self.findings:
            self.details[ARBITRARY_VALUES] = [value.describe() for value in values]
            self.findings.append(found)
            self.in_the_harness += [found.detail] * any(value.location and value.location.file == self.ctx.spec.inductive.harness for value in values)

    def vacuity(self, steps: ToolSteps) -> BuildProblem | None:
        build = self.build
        program, unwind = build.vacuity.instrumented, self.runs.unwind
        listed = listed_properties(steps, program, unwind)
        if isinstance(listed, BuildProblem):
            return listed
        checked = checked_run(steps, BuildMode.VACUITY, program, unwind, probe_names(listed))
        self.record(BuildMode.VACUITY, checked)
        if checked.problem is not None:
            return checked.problem
        self.runs.probes = [result for result in checked.results if is_probe(result)]
        expected = expected_probes(build.entries, build.contracts, build.claimed_calls)
        judgement = judge_probes(
            checked.run,
            self.harness_text(),
            self.ctx.spec.inductive.harness,
            expected,
            self.runs.unwind_cut,
            build.reach_sites,
        )
        self.details["vacuity"] = judgement.details
        self.details["notes"].extend(judgement.notes)
        if judgement.problem is not None:
            return judgement.problem
        self.findings += judgement.findings
        self.find_arbitrary_values(checked)
        return None

    def check(self, steps: ToolSteps) -> BuildProblem | None:
        if not self.build.built:
            raise ValueError("the inductive build reported no problem but produced no programs")
        self.details["timeout_s_per_run"] = steps.limits.timeout_s
        self.runs.unwind = inductive_unwind(self.ctx.spec, self.build.contracts)
        order = self.build.order
        self.details[EVALUATION_ORDER_DETAIL] = order.listed()
        self.findings += [Finding(Reason.GATE_INCONCLUSIVE, place.problem, place.location, rule_id=EVALUATION_ORDER_RULE_ID) for place in order.places]
        self.misread_names = misread_names(self.build.trees)
        misread = chain.from_iterable(self.misread_names.values())
        self.findings += [Finding(Reason.GATE_INCONCLUSIVE, item.message, item.location, rule_id=item.rule_id) for item in misread]
        made = sorted(set(pointers_made_from_integers(self.build.trees)))
        self.details[UNKNOWN_POINTERS_DETAIL] = made
        if made:
            self.findings.append(Finding(Reason.GATE_INCONCLUSIVE, unknown_pointer_diagnostic(made).message, rule_id=UNKNOWN_POINTER_RULE_ID))
        diagnostics = list(self.diagnostics)
        problem = self.check_programs(steps)
        failed = problem is not None and problem.outcome is Outcome.ERROR and not self.runs.counts
        if not failed or self.build.with_blocks_of_bytes is None:
            return problem
        self.ctx.pool.discard()
        self.diagnostics = diagnostics
        self.details["notes"].append(BLOCKS_OF_BYTES_NOTE)
        return self.build.with_blocks_of_bytes(steps) or self.check_programs(steps)

    def check_programs(self, steps: ToolSteps) -> BuildProblem | None:
        start_vacuity(steps, self.build.vacuity.instrumented, self.runs.unwind)
        if not self.findings:
            start_replay_build(
                self.ctx, STAGE, self.ctx.spec.inductive.harness, self.build.harness_view, self.build.reach_sites, self.build.limits
            )
        lost = self.lost_access(steps, self.build)
        if lost is not None and lost.lost_stores and not self.findings:
            lost = self.build_again(steps, PointerChecks.NONE, lost)
        copied = copied_pointers(self.build.trees)
        if lost is None and not copied.exist:
            return self.verify(steps) or self.vacuity(steps)
        refusal = lost or unsupported(UNKNOWN_POINTER_RULE_ID, unknown_pointer_diagnostic(copied.listed(), are_copied=True).message)
        if refusal.outcome is not Outcome.INCONCLUSIVE or refusal.lost_stores or self.findings:
            return refusal
        second = SecondRun.of(copied, is_refused=lost is not None, may_be_cut=not copied.names)
        diagnostics = list(self.diagnostics)
        for checks in second.ways:
            self.findings, self.diagnostics, self.runs = [], list(diagnostics), _Runs(self.runs.unwind)
            self.in_the_harness, self.details[ARBITRARY_VALUES] = [], []
            still_lost = self.build_again(steps, checks, refusal, are_checked=second.proof is not Proof.BESIDE_A_CUT_POINTER)
            if still_lost is None:
                problem = self.verify(steps)
                if problem is not None or checks is second.ways[-1] or all(map(_knows_the_object, self.runs.checks)):
                    return problem or self.vacuity(steps)
            elif still_lost.lost_stores:
                refusal = still_lost
        return refusal

    def build_again(self, steps: ToolSteps, checks: PointerChecks, lost: BuildProblem, *, are_checked: bool = False) -> BuildProblem | None:
        while True:
            self.exact_stores |= lost.lost_stores
            build = build_inductive(self.ctx, checks, self.exact_stores, blocks_of_bytes=BLOCKS_OF_BYTES_NOTE in self.details["notes"])
            found = self.lost_access(steps, build, are_checked=are_checked) if build.built else lost
            if found is None:
                self.absorb_build(build)
            if found is None or found.lost_stores <= self.exact_stores:
                return found
            lost = found

    def lost_access(self, steps: ToolSteps, build: InductiveBuild, *, are_checked: bool = False) -> BuildProblem | None:
        program, unwind = build.verify.instrumented, self.runs.unwind
        return lost_access_problem(
            steps, program, unwind, build.trees, build.tables, names=build.names, are_checked=are_checked, has_exact_stores=bool(self.exact_stores)
        )

    def look_without_the_contracts(self, steps: ToolSteps) -> None:
        unwind = self.ctx.spec.verification.unwind
        look = look_without_contracts(steps, self.build.verify.linked, unwind)
        self.details[LOOK_DETAIL] = {"unwind": unwind, "ended": look.ended}
        if look.refuted:
            shown = shown_refutations(look.refuted, unwind)
            self.details[CONTRADICTION_DETAIL] = shown
            place = location_from_cbmc(look.refuted[0].get("sourceLocation"))
            self.findings.append(Finding(Reason.GATE_INCONCLUSIVE, shown, place, rule_id="refuted-without-contracts"))
            self.runs.refuted = list(look.refuted)

    def replay_natively(self) -> None:
        harness = CheckedHarness(
            source=self.ctx.spec.inductive.harness,
            view=self.build.harness_view,
            checks=self.runs.checks,
            traces=[steps_of(probe["trace"]) for probe in self.runs.refuted or self.runs.probes if probe.get("trace")],
            probes=self.build.reach_sites,
            static_objects_are_open=True,
        )
        replayed = replay_harness(self.ctx, STAGE, harness, self.invocations, self.build.limits)
        if isinstance(replayed, Diagnostic):
            self.diagnostics.append(replayed)
            self.details[CONTRADICTION_DETAIL] = replayed.message
            self.findings.append(Finding(Reason.GATE_INCONCLUSIVE, replayed.message))
        else:
            self.details[DETAIL_KEY] = replayed.details

    def verdict(self) -> StageResult:
        if self.findings:
            return self.finish(Outcome.INCONCLUSIVE, INCONCLUSIVE_HEAD + findings_summary(self.findings))
        return self.finish(Outcome.PASS, self.pass_summary())

    def pass_summary(self) -> str:
        inductive = self.ctx.spec.inductive
        loops = ", ".join(item.contract.location for item in self.build.contracts) or "none"
        probes = sum(entry["reported"] for entry in self.details["vacuity"].get("inserted", {}).values())
        probes += len(self.details["vacuity"].get("properties", {}))
        return (
            f"inductive: all {self.details['properties']['total']} properties hold on every execution of main() of "
            f"{inductive.harness} as written (within its {len(self.build.harness_assumptions)} harness assumption(s), "
            "narrowed further by its other code), for the claimed "
            f"function(s) {', '.join(f'{name}()' for name in inductive.functions)} with one claimed call per path; "
            f"contracted loops proved by induction: {loops}; checks: {', '.join(INDUCTIVE_CHECKS)} only, plus the "
            f"harness assertions; all {probes} probe(s) reached; {PASS_GAPS}; VERIFIED_INDUCTIVE scope, not PROVED"
        )


def _knows_the_object(result: dict) -> bool:
    return result.get("description") != KNOWN_OBJECT or result.get("status") == PROPERTY_HOLDS


def _grouped(findings: Sequence[Finding]) -> dict[Reason, list[Finding]]:
    grouped: dict[Reason, list[Finding]] = {}
    for finding in findings:
        grouped.setdefault(finding.reason, []).append(finding)
    return grouped


def _shown(finding: Finding) -> str:
    where = f" at {finding.location.short()}" if finding.location and finding.location.file else ""
    return finding.detail + where


def findings_summary(findings: Sequence[Finding]) -> str:
    parts = []
    for reason, items in _grouped(findings).items():
        shown = "; ".join(_shown(item) for item in items[:MAX_SUMMARY_DETAILS])
        more = f" (+{len(items) - MAX_SUMMARY_DETAILS} more)" if len(items) > MAX_SUMMARY_DETAILS else ""
        parts.append(f"{reason.value} x{len(items)}: {shown}{more}")
    return " | ".join(parts)


def run_inductive(ctx: BackendContext) -> StageResult:
    gate = _Gate(ctx, time.monotonic())
    refusal = static_flag_refusal(ctx.spec)
    if refusal is not None:
        gate.absorb_build(gate.build)
        gate.findings.append(Finding(Reason.GATE_INCONCLUSIVE, refusal, rule_id=UNAPPLIED_FLAG_RULE_ID))
        return gate.verdict()
    build = build_inductive(ctx)
    gate.absorb_build(build)
    if build.problem is not None and not build.harness_unit:
        return gate.stop(build.problem)
    steps = ToolSteps.start(ctx, build.limits)
    problem = build.problem or gate.check(steps)
    harness = ctx.spec.inductive.harness
    dependent = approved_harness_problem(steps, harness, build.harness_unit)
    switched_off = switched_off_in_the_harness(ctx, steps.limits, STAGE, harness, steps.invocations)
    if dependent is None and switched_off is not None:
        dependent = of_the_tool(switched_off)
    if problem is None and dependent is None and not gate.findings:
        gate.look_without_the_contracts(steps)
    gate.absorb_steps(steps)
    gate.record_approved_file_problems(dependent)
    if problem is not None:
        return gate.stop(problem, dependent)
    if dependent is not None and not gate.findings:
        return gate.stop(dependent)
    if not gate.findings or CONTRADICTION_DETAIL in gate.details:
        gate.replay_natively()
    return gate.verdict()
