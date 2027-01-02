from __future__ import annotations

from dataclasses import dataclass, replace
from functools import partial

from leanc.backends.cbmc.argv import Mode
from leanc.backends.cbmc.block_size_search import cpu_s_of_the_first_try, limits_of_the_first_try
from leanc.backends.cbmc.bodiless import split_violations, undecided_explained_by_unmodelled
from leanc.backends.cbmc.bounded_runs import shown_bounds
from leanc.backends.cbmc.compile_flags import normalize_host_architecture, platform_architecture
from leanc.backends.cbmc.constant_agreement import NO_CONSTANT_AGREEMENT, check_constants
from leanc.backends.cbmc.cost import stopped_in_the_solver
from leanc.backends.cbmc.coverage import coverage_by_file, entered_functions, unreached_code
from leanc.backends.cbmc.exact_stores import run_with_exact_stores, use_blocks_that_hold_every_store
from leanc.backends.cbmc.execution import STAGE, TOOL, CbmcRun, ToolProblem, messages_excerpt, ran_out_of_memory
from leanc.backends.cbmc.findings import (
    DECLARED_TYPES,
    OPERAND_AGREEMENT,
    UNAPPLIED_FLAGS,
    ViolationFindings,
    compare_with_the_compiled_program,
    counterexample_verdict,
    ends_at_a_limit,
    insufficient_unwind_text,
    misreading_problems,
    model_gap_reasons,
    record_dependent_violations,
    report_counterexamples,
    report_unwind_failures,
    unapplied_flags_reasons,
    undecided_verdict,
    without_limits_of_cbmc,
    without_uncertain_violations,
)
from leanc.backends.cbmc.flag_effects import unapplied_flags, unapplied_flags_problem
from leanc.backends.cbmc.front_end_words import FrontEndWords, check_front_end_words
from leanc.backends.cbmc.gate_state import CbmcGate, HeldProblemKind
from leanc.backends.cbmc.harness import count_harness_assertions
from leanc.backends.cbmc.harness_assertions import switched_off_in_the_harness
from leanc.backends.cbmc.harness_definitions import (
    constant_object_problem,
    incompatible_declaration_problem,
    linked_program_problem,
    misread_union_problem,
    shadowed_definition_problem,
    shared_definition_problem,
    split_name_problem,
    unit_symbol_tables,
)
from leanc.backends.cbmc.implicit_int import ImplicitIntCheck, check_implicit_int
from leanc.backends.cbmc.known_objects import run_with_known_objects
from leanc.backends.cbmc.known_zeros import keep_the_zeros
from leanc.backends.cbmc.link_order import contested_names, link_order
from leanc.backends.cbmc.native_paths import missing_native_run
from leanc.backends.cbmc.native_replay import reason_not_to_replay, replay_natively, start_replay_build
from leanc.backends.cbmc.program_inputs import (
    ProgramInputs,
    approved_harness_problem,
    cprover_declaration_problem,
    linked_in_order,
    prepare_inputs,
)
from leanc.backends.cbmc.properties import (
    CLAIMS_DETAIL,
    PropertyTally,
    count_claims,
    count_listed_harness_assertions,
    tally_properties,
)
from leanc.backends.cbmc.record_layouts import RecordLayouts, check_record_layouts
from leanc.backends.cbmc.shared_definitions import UnitTable
from leanc.backends.cbmc.static_state import editable_static_objects
from leanc.backends.cbmc.symbol_names import misread_names
from leanc.backends.cbmc.target_entry import read_the_calls, record_the_target
from leanc.backends.cbmc.vacuity_stage import check_vacuity, start_vacuity, vacuity_run_wanted
from leanc.backends.cbmc.verdict_runs import run_for_the_verdict
from leanc.foundation.models import Diagnostic, Location, StageResult
from leanc.foundation.runner import MIB, Limits
from leanc.foundation.status import Outcome
from leanc.toolchain.context import BackendContext

VERDICT_EXIT_CODES = (0, 10)
UNREACHED_CODE_MIN_TIMEOUT_S = 3.0
MAX_PATHS_BYTES = 64 * MIB
LINKED_PROGRAM = "linked program"

CBMC_NOT_FOUND = (
    "cbmc executable not found (install CBMC, e.g. `apt-get install cbmc`, or set LEANC_CBMC); "
    "formal verification was not performed"
)
NO_LOCATION_GOAL = "CBMC (coverage run) reported no location of the editable sources"
COVERAGE_RUN_CAPPED = (
    "stopped after {limit}, the limit of this extra run (the CPU time of the verify run, at least "
    f"{UNREACHED_CODE_MIN_TIMEOUT_S:g} s); verification.coverage: true gives it the full time limit"
)
NOTHING_CHECKED = "CBMC generated no property to check for this harness and code; nothing was verified"
NOTHING_CHECKED_RULE_ID = "nothing-checked"
TARGET_WITHOUT_BODY_RULE_ID = "target-without-body"
RECORD_LAYOUT_PROBLEM = "record_layout_problem"
NO_PASS_WITHOUT_LAYOUT_AGREEMENT = "the record layouts of clang and CBMC are not shown to agree, so this gate cannot pass"
CONSTANT_AGREEMENT = HeldProblemKind(detail_key="constant_problem", consequence=NO_CONSTANT_AGREEMENT)
LAYOUT_AGREEMENT = HeldProblemKind(detail_key=RECORD_LAYOUT_PROBLEM, consequence=NO_PASS_WITHOUT_LAYOUT_AGREEMENT)
SHARED_MEANING = HeldProblemKind(
    detail_key="shared_definition_problem",
    consequence="CBMC keeps one body for a definition that several files compile, so this gate cannot pass",
)
CONSTANT_OBJECTS = HeldProblemKind(
    detail_key="constant_object_problem",
    consequence="CBMC performs a store that the build does not survive, so this gate cannot pass",
)
SWITCHED_OFF = HeldProblemKind(
    detail_key="switched_off_assertion", consequence="an assertion of the approved files is no part of the program that CBMC checks, so this gate cannot pass"
)
APPROVED_MEANING = HeldProblemKind(
    detail_key="approved_harness_problem",
    consequence="the harness is not shown to mean the same without the editable files, so this gate cannot pass",
)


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
        "no verdict is possible" + _also([problem.summary for problem in gate.held_problems]),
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
    summary = (
        f"the function under verification {target}() has no definition in the editable sources; "
        "CBMC treats it as returning arbitrary values, so no verdict is possible"
    )
    gate.warn(TARGET_WITHOUT_BODY_RULE_ID, summary)
    return gate.finish(Outcome.INCONCLUSIVE, summary)


def _extra_run_limits(gate: CbmcGate, verify_run: CbmcRun) -> Limits:
    if verify_run.proc.earlier:
        return gate.limits
    cap_s = max(UNREACHED_CODE_MIN_TIMEOUT_S, verify_run.proc.cpu_s + cpu_s_of_the_first_try(gate))
    return replace(gate.limits, timeout_s=min(gate.limits.timeout_s, cap_s))


def _coverage_limits(gate: CbmcGate, verify_run: CbmcRun) -> Limits:
    return gate.limits if gate.ctx.spec.verification.coverage else _extra_run_limits(gate, verify_run)


def _paths_limits(limits: Limits) -> Limits:
    return replace(limits, max_output_bytes=MAX_PATHS_BYTES)


def _run_that_prints_paths(gate: CbmcGate, mode: Mode, verify_run: CbmcRun) -> tuple[CbmcRun, ToolProblem | None]:
    run, problem = gate.execute_checked(mode, limits=_paths_limits(_extra_run_limits(gate, verify_run)))
    failure = problem.summary if problem is not None else messages_excerpt(run.output, run.proc.stderr) if run.output.errors else ""
    if failure:
        gate.note(f"covering {mode} for the native replay (non-blocking): {failure}")
    return run, problem


def _ask_for_both_values_of_every_condition(gate: CbmcGate, verify_run: CbmcRun) -> None:
    if "paths" in gate.runs and gate.runs["paths"].proc.ok:
        _run_that_prints_paths(gate, "conditions", verify_run)


def _covering_run(gate: CbmcGate, verify_run: CbmcRun, limits: Limits) -> tuple[CbmcRun, ToolProblem | None]:
    if reason_not_to_replay(gate.ctx) is None:
        run, problem = _run_that_prints_paths(gate, "paths", verify_run)
        if run.output.goals is not None and not run.output.errors:
            return run, None
        if not gate.ctx.spec.verification.coverage and run.proc.timed_out and stopped_in_the_solver(run.output):
            return run, problem
    return gate.execute_checked("coverage", limits=limits)


def _undetermined_coverage(run: CbmcRun, problem: ToolProblem | None, coverage: dict[str, dict]) -> str:
    if problem is not None:
        return problem.summary
    if run.output.errors:
        return f"CBMC (coverage run) reported errors: {messages_excerpt(run.output, run.proc.stderr)}"
    return "" if any(stats["goals"] for stats in coverage.values()) else NO_LOCATION_GOAL


def _record_unreached_code(gate: CbmcGate, verify_run: CbmcRun) -> None:
    editable = list(gate.ctx.spec.sources.editable)
    limits = _coverage_limits(gate, verify_run)
    run, problem = _covering_run(gate, verify_run, limits)
    goals = run.output.goals or []
    coverage = coverage_by_file(goals, editable)
    undetermined = _undetermined_coverage(run, problem, coverage)
    if problem is not None and run.proc.timed_out and limits != gate.limits:
        undetermined = COVERAGE_RUN_CAPPED.format(limit=run.proc.time_limit)
    if undetermined:
        gate.details["unreached_code"] = {"not_determined": undetermined}
        gate.note(f"coverage run failed (non-blocking): {undetermined}")
        return
    harness = gate.ctx.spec.verification.harness
    gate.details["unreached_code"] = {"files": unreached_code(goals, [*editable, harness])}
    record_the_target(gate, entered_functions(goals, editable))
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


def _also(reasons: list[str]) -> str:
    return ". Also: " + "; ".join(reasons) if reasons else ""


def _pass_summary(gate: CbmcGate, tally: PropertyTally) -> str:
    verification = gate.ctx.spec.verification
    smaller = len(gate.runs["verify"].smaller)
    unwound = f"all loops fully unwound{f', {smaller} of them at smaller bounds that CBMC checked' if smaller else ''}"
    probe_count = len(gate.details["vacuity"].get("properties", {}))
    return (
        f"CBMC: all {tally.checked} properties hold for the approved harness within unwind {verification.unwind} "
        f"({unwound}; all {probe_count} vacuity probe(s) reachable; "
        f"checks: {', '.join(gate.ctx.spec.effective_cbmc_checks())})"
    )


@dataclass(frozen=True)
class _ChecksBesideTheVerifyRun:
    layouts: RecordLayouts | ToolProblem
    flags: tuple[str, ...]
    flag_problem: ToolProblem | None
    shadowed: ToolProblem | None
    dependent: ToolProblem | None = None
    implicit: ImplicitIntCheck | ToolProblem | None = None
    switched_off: ToolProblem | None = None


def _checks_beside_the_verify_run(
    gate: CbmcGate, inputs: ProgramInputs, harness: UnitTable, editable: list[UnitTable]
) -> _ChecksBesideTheVerifyRun:
    ctx, limits, invocations = gate.ctx, gate.limits, gate.invocations
    flags = unapplied_flags(gate.compile_options, normalize_host_architecture())
    checks = _ChecksBesideTheVerifyRun(
        layouts=check_record_layouts(ctx, limits, inputs, invocations),
        flags=flags,
        flag_problem=unapplied_flags_problem(ctx, limits, flags, inputs, invocations),
        shadowed=shadowed_definition_problem(ctx, harness, editable),
    )
    if checks.shadowed is not None:
        return checks
    dependent = approved_harness_problem(ctx, limits, inputs, invocations)
    switched_off = switched_off_in_the_harness(ctx, limits, STAGE, ctx.spec.verification.harness, invocations)
    return replace(checks, dependent=dependent, implicit=check_implicit_int(ctx, limits, inputs, invocations), switched_off=switched_off)


def _join_the_files(gate: CbmcGate, units: list[UnitTable]) -> ToolProblem | None:
    if contested_names(units):
        order = link_order(units)
        gate.inputs = linked_in_order(gate.ctx, gate.inputs, order)
        units = [units[position] for position in order]
    return split_name_problem(gate.ctx, units)


def _start_solver_runs(gate: CbmcGate, harness_text: str, verify_limits: Limits) -> None:
    keep_the_zeros(gate)
    gate.reserve_record("verify")
    gate.start_ahead("verify", verify_limits)
    if vacuity_run_wanted(gate.ctx.spec.verification, harness_text) and not gate.stops_at_a_refused_call:
        start_vacuity(gate)
    if gate.gap_reasons or gate.inputs.unconverted is not None:
        return
    if reason_not_to_replay(gate.ctx) is None:
        gate.start_ahead("paths", _paths_limits(gate.limits))
        start_replay_build(
            gate.ctx, STAGE, gate.ctx.spec.verification.harness, gate.inputs.clang_views[-1], gate.inputs.sites, gate.limits
        )
        gate.start_ahead("conditions", _paths_limits(gate.limits))
    else:
        gate.start_ahead("coverage")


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
    gate.use_inputs(inputs)
    gate.read_texts(inputs)
    if inputs.unconverted is not None and inputs.unconverted.outcome is Outcome.INCONCLUSIVE:
        gate.hold_problem(OPERAND_AGREEMENT, inputs.unconverted)
        return gate.fail_with(inputs.unconverted)
    words = check_front_end_words(ctx, inputs)
    gate.details["front_end_words"] = words.listed()
    gate.gap_reasons.extend(words.gap_reasons())
    gate.diagnostics.extend(words.diagnostics())
    for reason in FrontEndWords(words.in_the_harness).gap_reasons():
        gate.record_unit_problem(verification.harness, reason)
    if inputs.trees is not None and inputs.order is not None:
        gate.report_order(inputs.order)
        gate.refuse_names(misread_names(inputs.trees))
        read_the_calls(gate)
    tables = unit_symbol_tables(ctx, gate.limits, inputs, gate.invocations)
    if not isinstance(tables, ToolProblem):
        harness_table, editable_tables = tables
        symbols = [unit.symbols for unit in (harness_table, *editable_tables)]
        unions = misread_union_problem(ctx, symbols) if inputs.unconverted is None else None
        tables = cprover_declaration_problem(symbols) or unions or tables
    if not isinstance(tables, ToolProblem):
        apart = _join_the_files(gate, [*editable_tables, harness_table])
        if apart is not None:
            return gate.stopped(apart)
        incompatible = incompatible_declaration_problem(ctx, [*editable_tables, harness_table]) if inputs.unconverted is None else None
        gate.use_library_models(harness_table, editable_tables)
        use_blocks_that_hold_every_store(gate)
        _start_solver_runs(gate, harness_text, limits_of_the_first_try(gate))
        beside = _checks_beside_the_verify_run(gate, inputs, harness_table, editable_tables)
    verify_run, problem = run_for_the_verdict(gate, "verify", partial(_start_solver_runs, gate, harness_text))
    if isinstance(tables, ToolProblem):
        return gate.stopped(problem or tables)
    if problem:
        return gate.stopped(incompatible or problem)
    if isinstance(beside.layouts, ToolProblem):
        gate.hold_problem(LAYOUT_AGREEMENT, beside.layouts)
    else:
        gate.details["record_layouts"] = beside.layouts.details()
    if inputs.unconverted is not None:
        gate.hold_problem(OPERAND_AGREEMENT, inputs.unconverted)
    flags = unapplied_flags(gate.compile_options, platform_architecture(gate.platform))
    as_expected = flags == beside.flags
    flag_problem = beside.flag_problem if as_expected else unapplied_flags_problem(ctx, gate.limits, flags, inputs, gate.invocations)
    if flag_problem is not None:
        gate.hold_problem(UNAPPLIED_FLAGS, flag_problem)
    if beside.shadowed is not None:
        return gate.stopped(beside.shadowed)
    gate.details["static_state"] = editable_static_objects((unit.symbols for unit in editable_tables), ctx.spec.sources.editable)
    differing = shared_definition_problem(ctx, harness_table, editable_tables) if inputs.unconverted is None else None
    if differing is not None:
        gate.hold_problem(SHARED_MEANING, differing)
    if incompatible is not None:
        gate.hold_problem(DECLARED_TYPES, incompatible)
    written_constants = constant_object_problem(ctx, [harness_table, *editable_tables])
    if written_constants is not None:
        gate.hold_problem(CONSTANT_OBJECTS, written_constants)
    if beside.dependent is not None:
        gate.hold_problem(APPROVED_MEANING, beside.dependent)
    if beside.switched_off is not None:
        gate.hold_problem(SWITCHED_OFF, beside.switched_off)
    implicit = beside.implicit
    if isinstance(implicit, ToolProblem):
        return gate.stopped(implicit)
    gate.details["implicit_int_check"] = implicit.details()
    gate.implicit_int.extend(implicit.findings)
    gate.gap_reasons.extend(implicit.gap_reasons())
    gate.diagnostics.extend(implicit.diagnostics())
    gate.record_warnings(verify_run)
    gate.report_entries_without_effect(verify_run)
    verify_run, problem = run_with_exact_stores(gate, verify_run)
    if problem is not None:
        return gate.stopped(problem)
    first_run, as_written = verify_run, gate.inputs
    verify_run = run_with_known_objects(gate, first_run)
    gate.use_bounds(shown_bounds(verify_run))
    gate.refuse_two_names(verify_run)
    gate.refuse_assigned_conditions(implicit.assigned_conditions)
    results = verify_run.output.results or []
    no_body_callers = gate.record_no_body_properties(results)
    rejected = _reject_neutralised_harness_assertions(gate, results, harness_text)
    if rejected is not None:
        return rejected
    tally = tally_properties(results)
    gate.details[CLAIMS_DETAIL] = count_claims(results, ctx.spec.sources.editable)
    _record_tally(gate, tally, verify_run)
    if ctx.spec.target.function in gate.bodiless_functions:
        return _target_without_body(gate, tally)

    unmodelled_set = frozenset(gate.unmodelled_functions())
    violated = without_uncertain_violations(gate, without_limits_of_cbmc(gate, tally.violated), verify_run)
    split = split_violations(violated, unmodelled_set)
    record_dependent_violations(gate, split.dependent)
    counterexamples = report_counterexamples(gate, split.real, verify_run)
    unwind_reports = report_unwind_failures(gate, tally, verify_run)
    unwind_text = insufficient_unwind_text(gate, unwind_reports, verify_run)
    if counterexamples:
        compare_with_the_compiled_program(gate, split.real, counterexamples)
        return counterexample_verdict(gate, ViolationFindings(counterexamples, split, unwind_text), tally, verify_run)
    if tally.undecided:
        unexplained = ran_out_of_memory(verify_run) or any(
            not undecided_explained_by_unmodelled(item, unmodelled_set, no_body_callers) for item in tally.undecided
        )
        if unexplained:
            return undecided_verdict(gate, tally, verify_run)

    leaves_vacuity_open = gate.stops_at_a_refused_call or ends_at_a_limit(gate, tally.violated)
    vacuity_problem, vacuity_reasons = (
        (None, []) if leaves_vacuity_open else check_vacuity(gate, harness_text, unwind_insufficient=bool(unwind_text))
    )
    inconclusive = model_gap_reasons(gate, split) + ([unwind_text] if unwind_text else []) + vacuity_reasons
    if vacuity_problem is not None:
        return gate.fail_with(vacuity_problem, vacuity_problem.summary + _also(inconclusive))
    if tally.checked_in_the_program == 0 and not inconclusive:
        inconclusive.append(NOTHING_CHECKED)
        gate.warn(NOTHING_CHECKED_RULE_ID, NOTHING_CHECKED)
    if inconclusive:
        inconclusive += unapplied_flags_reasons(gate.details)
        also = _also(misreading_problems(gate.details))
        return gate.finish(Outcome.INCONCLUSIVE, "CBMC verdict inconclusive: " + "; ".join(inconclusive) + also)
    constants = check_constants(ctx, gate.limits, inputs, gate.invocations)
    if isinstance(constants, ToolProblem):
        gate.hold_problem(CONSTANT_AGREEMENT, constants)
    else:
        gate.details["constants"] = constants
    if gate.held_problems:
        return gate.fail_with(gate.held_problems[0], "; ".join(problem.summary for problem in gate.held_problems))
    if verify_run.mode == "verify" and len(editable_tables) > 1:
        apart = linked_program_problem(ctx, gate.limits, gate.inputs.verify, LINKED_PROGRAM, gate.invocations)
        if apart is not None:
            return gate.stopped(apart)
    judged, gate.inputs = gate.inputs, as_written
    gate.use_bounds(shown_bounds(first_run))
    _record_unreached_code(gate, first_run)
    if gate.gap_reasons:
        return gate.finish(Outcome.INCONCLUSIVE, "CBMC verdict inconclusive: " + "; ".join(gate.gap_reasons))
    _ask_for_both_values_of_every_condition(gate, first_run)
    disagreement = replay_natively(gate)
    if not isinstance(disagreement, Diagnostic):
        disagreement = missing_native_run(gate, judged, disagreement)
    if disagreement is not None:
        gate.diagnostics.append(disagreement)
        return gate.finish(Outcome.INCONCLUSIVE, f"CBMC verdict inconclusive: {disagreement.message}")
    return gate.finish(Outcome.PASS, _pass_summary(gate, tally))
