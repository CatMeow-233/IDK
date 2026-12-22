from __future__ import annotations

from dataclasses import replace
from pathlib import Path

from leanc.backends.cbmc.assertion_reach import HarnessUnit
from leanc.backends.cbmc.bodiless import split_violations, undecided_explained_by_unmodelled
from leanc.backends.cbmc.coverage import coverage_by_file, unreached_code
from leanc.backends.cbmc.execution import TOOL, CbmcRun, ToolProblem, messages_excerpt, ran_out_of_memory
from leanc.backends.cbmc.findings import (
    ViolationFindings,
    counterexample_verdict,
    insufficient_unwind_text,
    model_gap_reasons,
    record_dependent_violations,
    report_counterexamples,
    report_unwind_failures,
    undecided_verdict,
)
from leanc.backends.cbmc.gate_state import CbmcGate, HeldProblemKind
from leanc.backends.cbmc.harness import count_harness_assertions
from leanc.backends.cbmc.harness_definitions import unshadowed_harness_symbols
from leanc.backends.cbmc.implicit_int import check_implicit_int
from leanc.backends.cbmc.program_inputs import cprover_declaration_problem, prepare_inputs
from leanc.backends.cbmc.properties import (
    PropertyTally,
    count_listed_harness_assertions,
    tally_properties,
)
from leanc.backends.cbmc.record_layouts import check_record_layouts
from leanc.backends.cbmc.vacuity_stage import check_vacuity, vacuity_run_wanted
from leanc.foundation.models import Diagnostic, Location, StageResult
from leanc.foundation.runner import Limits
from leanc.foundation.status import Outcome
from leanc.toolchain.context import BackendContext

VERDICT_EXIT_CODES = (0, 10)
UNREACHED_CODE_MIN_TIMEOUT_S = 10.0

CBMC_NOT_FOUND = (
    "cbmc executable not found (install CBMC, e.g. `apt-get install cbmc`, or set LEANC_CBMC); "
    "formal verification was not performed"
)
NO_LOCATION_GOAL = "CBMC (coverage run) reported no location of the editable sources"
NOTHING_CHECKED = "CBMC generated no property to check for this harness and code; nothing was verified"
RECORD_LAYOUT_PROBLEM = "record_layout_problem"
NO_PASS_WITHOUT_LAYOUT_AGREEMENT = "the record layouts of clang and CBMC are not shown to agree, so this gate cannot pass"
LAYOUT_AGREEMENT = HeldProblemKind(detail_key=RECORD_LAYOUT_PROBLEM, consequence=NO_PASS_WITHOUT_LAYOUT_AGREEMENT)


def _missing_inputs(ctx: BackendContext) -> list[str]:
    inputs = [*ctx.spec.sources.editable, ctx.spec.verification.harness]
    return [path for path in inputs if not (ctx.snapshot_dir / path).is_file()]


def _reject_neutralised_harness_assertions(gate: CbmcGate, results: list[dict], harness_text: str) -> StageResult | None:
    harness = gate.ctx.spec.verification.harness
    in_source = count_harness_assertions(harness_text)
    listed = count_listed_harness_assertions(results, harness)
    gate.details["harness_assertions"] = {"in_source": in_source, "cbmc_properties": listed}
    if listed >= in_source:
        return None
    gate.diagnostics.append(
        Diagnostic(
            tool=TOOL,
            rule_id="missing-assertions",
            severity="error",
            message=(
                f"the harness main() contains {in_source} assertion(s) but CBMC lists only "
                f"{listed} assertion property(ies) for it"
            ),
            location=Location(file=harness, function="main"),
        )
    )
    return gate.finish(
        Outcome.ERROR,
        "harness assertions missing from CBMC's property list (assert machinery overridden?): "
        f"{harness} main() contains {in_source} assertion(s), CBMC checked {listed}; "
        "no verdict is possible",
    )


def _record_tally(gate: CbmcGate, tally: PropertyTally, verify_run: CbmcRun) -> None:
    gate.details["properties_total"] = tally.checked
    gate.details["properties_passed"] = tally.holding
    gate.details["properties_unresolved"] = len(tally.undecided)
    gate.details["unwinding_assertions_total"] = tally.unwinding_total
    gate.details["cprover_status"] = verify_run.output.cprover_status
    if verify_run.proc.exit_code not in VERDICT_EXIT_CODES:
        gate.note(f"unexpected CBMC exit code {verify_run.proc.exit_code} for the verify run")


def _target_without_body(gate: CbmcGate, tally: PropertyTally) -> StageResult:
    target = gate.ctx.spec.target.function
    gate.details["properties_unmodelled"] = len(tally.violated)
    gate.note(
        f"{len(tally.violated)} reported violation(s) discarded: they depend on arbitrary return values of the "
        f"undefined {target}()"
    )
    return gate.finish(
        Outcome.INCONCLUSIVE,
        f"the function under verification {target}() has no definition in the editable sources; "
        "CBMC treats it as returning arbitrary values, so no verdict is possible",
    )


def _coverage_limits(gate: CbmcGate, verify_run: CbmcRun) -> Limits:
    if gate.ctx.spec.verification.coverage:
        return gate.limits
    cap_s = max(UNREACHED_CODE_MIN_TIMEOUT_S, verify_run.proc.duration_s)
    return replace(gate.limits, timeout_s=min(gate.limits.timeout_s, cap_s))


def _undetermined_coverage(run: CbmcRun, problem: ToolProblem | None, coverage: dict[str, dict]) -> str:
    if problem is not None:
        return problem.summary
    if run.output.errors:
        return f"CBMC (coverage run) reported errors: {messages_excerpt(run.output, run.proc.stderr)}"
    return "" if any(stats["goals"] for stats in coverage.values()) else NO_LOCATION_GOAL


def _record_unreached_code(gate: CbmcGate, verify_run: CbmcRun) -> None:
    editable = list(gate.ctx.spec.sources.editable)
    run, problem = gate.execute_checked("coverage", _coverage_limits(gate, verify_run))
    goals = run.output.goals or []
    coverage = coverage_by_file(goals, editable)
    undetermined = _undetermined_coverage(run, problem, coverage)
    if undetermined:
        gate.details["unreached_code"] = {"not_determined": undetermined}
        gate.note(f"coverage run failed (non-blocking): {undetermined}")
        return
    gate.details["unreached_code"] = {"files": unreached_code(goals, editable)}
    if gate.ctx.spec.verification.coverage:
        _record_coverage(gate, coverage)


def _record_coverage(gate: CbmcGate, coverage: dict[str, dict]) -> None:
    gate.details["coverage"] = coverage
    for file, stats in coverage.items():
        never_reached = stats["uncovered_lines"]
        gate.note(
            f"coverage (non-blocking) {file}: {stats['covered']}/{stats['goals']} basic block(s) reachable by the harness"
            + (f"; never reached: lines {', '.join(map(str, never_reached))}" if never_reached else "")
        )


def _pass_summary(gate: CbmcGate, tally: PropertyTally) -> str:
    verification = gate.ctx.spec.verification
    probe_count = len(gate.details["vacuity"].get("properties", {}))
    return (
        f"CBMC: all {tally.checked} properties hold for the approved harness within unwind {verification.unwind} "
        f"(all loops fully unwound; all {probe_count} vacuity probe(s) reachable; "
        f"checks: {', '.join(gate.ctx.spec.effective_cbmc_checks())})"
    )


def run_cbmc(ctx: BackendContext) -> StageResult:
    gate = CbmcGate.start(ctx)
    verification = ctx.spec.verification
    if not ctx.tools.cbmc:
        return gate.finish(Outcome.ERROR, CBMC_NOT_FOUND)
    missing = _missing_inputs(ctx)
    if missing:
        return gate.finish(Outcome.ERROR, f"cannot run CBMC: missing input file(s) in the snapshot: {', '.join(missing)}")
    harness_text = (ctx.snapshot_dir / verification.harness).read_text(encoding="utf-8", errors="replace")
    inputs = prepare_inputs(ctx, gate.limits, gate.invocations, with_vacuity=vacuity_run_wanted(verification, harness_text))
    if isinstance(inputs, ToolProblem):
        return gate.stopped(inputs)
    gate.inputs = inputs
    verify_run, problem = gate.execute_checked("verify")
    if problem:
        return gate.stopped(problem)
    declared = cprover_declaration_problem(ctx, gate.limits, inputs, gate.invocations)
    if declared is not None:
        return gate.stopped(declared)
    layouts = check_record_layouts(ctx, gate.limits, inputs, gate.invocations)
    if isinstance(layouts, ToolProblem):
        gate.hold_problem(LAYOUT_AGREEMENT, layouts)
    else:
        gate.details["record_layouts"] = layouts.details()
    harness_symbols = unshadowed_harness_symbols(ctx, gate.limits, inputs, gate.invocations)
    if isinstance(harness_symbols, ToolProblem):
        return gate.stopped(harness_symbols)
    implicit = check_implicit_int(ctx, gate.limits, inputs, gate.invocations)
    if isinstance(implicit, ToolProblem):
        return gate.stopped(implicit)
    gate.details["implicit_int_check"] = implicit.details()
    gate.implicit_int.extend(implicit.findings)
    gate.gap_reasons.extend(implicit.gap_reasons())
    gate.diagnostics.extend(implicit.diagnostics())
    gate.record_warnings(verify_run)
    results = verify_run.output.results or []
    no_body_callers = gate.record_no_body_properties(results)
    rejected = _reject_neutralised_harness_assertions(gate, results, harness_text)
    if rejected is not None:
        return rejected
    tally = tally_properties(results)
    _record_tally(gate, tally, verify_run)
    if ctx.spec.target.function in gate.bodiless_functions:
        return _target_without_body(gate, tally)

    unmodelled_set = frozenset(gate.unmodelled_functions())
    split = split_violations(tally.violated, unmodelled_set)
    record_dependent_violations(gate, split.dependent)
    counterexamples = report_counterexamples(gate, split.real, verify_run)
    unwind_reports = report_unwind_failures(gate, tally, verify_run)
    unwind_text = insufficient_unwind_text(unwind_reports, verification.unwind)
    if counterexamples:
        return counterexample_verdict(gate, ViolationFindings(counterexamples, split, unwind_text), tally, verify_run)
    if tally.undecided:
        unexplained = ran_out_of_memory(verify_run) or any(
            not undecided_explained_by_unmodelled(item, unmodelled_set, no_body_callers) for item in tally.undecided
        )
        if unexplained:
            return undecided_verdict(gate, tally, verify_run)

    checked_harness = Path(inputs.verify[-1]).read_text(encoding="utf-8")
    unit = HarnessUnit.build(verification.harness, ctx.spec.sources.headers, harness_symbols, checked_harness)
    vacuity_problem, vacuity_reasons = check_vacuity(gate, harness_text, unit, results, unwind_insufficient=bool(unwind_reports))
    inconclusive = model_gap_reasons(gate, split) + ([unwind_text] if unwind_text else []) + vacuity_reasons
    if vacuity_problem is not None:
        also = ". Also: " + "; ".join(inconclusive) if inconclusive else ""
        return gate.fail_with(vacuity_problem, vacuity_problem.summary + also)
    if tally.checked == 0 and not inconclusive:
        inconclusive.append(NOTHING_CHECKED)
    if inconclusive:
        return gate.finish(Outcome.INCONCLUSIVE, "CBMC verdict inconclusive: " + "; ".join(inconclusive))
    if gate.held_problems:
        return gate.fail_with(gate.held_problems[0])
    _record_unreached_code(gate, verify_run)
    return gate.finish(Outcome.PASS, _pass_summary(gate, tally))
