from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from leanc.backends.cbmc.bodiless import (
    DependentViolation,
    ViolationSplit,
    call_list,
    undeclared_reason,
    unmodelled_reason,
)
from leanc.backends.cbmc.compile_flags import forced_include_reasons
from leanc.backends.cbmc.evaluation_order import RULE_OF_A_FAILURE
from leanc.backends.cbmc.execution import (
    MAX_LISTED_ITEMS,
    MEMORY_REMEDY,
    TOOL,
    CbmcRun,
    error_diagnostics,
    messages_excerpt,
    ran_out_of_memory,
)
from leanc.backends.cbmc.gate_state import CbmcGate, HeldProblemKind
from leanc.backends.cbmc.native_replay import fails_natively
from leanc.backends.cbmc.operand_conversions import NO_OPERAND_AGREEMENT
from leanc.backends.cbmc.properties import PropertyTally
from leanc.backends.cbmc.unknown_pointers import lost_store
from leanc.backends.counterexample.locations import location_from_cbmc
from leanc.backends.counterexample.loop_progress import repeated_iterations
from leanc.backends.counterexample.properties import LIMIT_CLASS, property_class
from leanc.backends.counterexample.reports import (
    failure_from_cbmc_property,
    unwind_failure,
)
from leanc.backends.counterexample.trace import steps_of
from leanc.foundation.models import Diagnostic, FailureReport, StageResult
from leanc.foundation.status import Outcome
from leanc.rules.assembly import LEFT_OUT_BY_CBMC
from leanc.rules.float_quotients import UNSURE_QUOTIENT
from leanc.rules.library_models import LOST_STORE
from leanc.rules.object_lifetimes import goto_behind
from leanc.rules.preprocessor import Origin
from leanc.rules.writable_literals import MAY_WRITE_TO_A_LITERAL

MAX_SUMMARY_INPUTS = 6
PARAMETER_PREFIX = "param "
UNMODELLED_RULE = "unmodelled-callee"
STALLED_LOOP_TEXT = (
    "in the trace of {loops} the last iterations changed nothing, so first check in the code whether the loop makes "
    "progress"
)
OPERAND_AGREEMENT = HeldProblemKind(detail_key="operand_problem", consequence=NO_OPERAND_AGREEMENT)
HOW_TO_STAY_WITHIN_THE_LIMIT = {
    UNSURE_QUOTIENT: "let the harness assume `x == 0 || fabs(x) >= FLT_MIN` (DBL_MIN for a double), or divide float values as "
    "`(float)((double)x / (double)y)`, which gives the same result",
    MAY_WRITE_TO_A_LITERAL: "call the library function by its name, or make the parameter a pointer to const",
    LEFT_OUT_BY_CBMC: "write the function in C, or call a compiler builtin (`__builtin_bswap32`, `__builtin_add_overflow`) instead",
}
FIX_THE_OPERANDS_FIRST = "fix this first: the compiled program may not have the counterexample"
COUNTEREXAMPLES_NATIVELY = "counterexamples_natively"
FAILS_NATIVELY = " The compiled program fails with these inputs too."
DOES_NOT_FAIL_NATIVELY = (
    " But the compiled program does not fail with these inputs, so check the values first: the failure can depend on memory that the program "
    "never sets, on undefined behaviour that no sanitizer reports, or on a value that CBMC computes otherwise than the compiled program"
)
UNAPPLIED_FLAGS = HeldProblemKind(
    detail_key="unapplied_flags_problem",
    consequence="the program CBMC checks is not shown to be the one compile.flags build, so this gate cannot pass",
)


def record_dependent_violations(gate: CbmcGate, dependent: list[DependentViolation]) -> None:
    gate.details["properties_unmodelled"] = len(dependent)
    for item in dependent:
        location = location_from_cbmc(item.result.get("sourceLocation"))
        property_id = item.result.get("property")
        description = item.result.get("description")
        gate.details["unmodelled_violations"].append(
            {
                "property": property_id,
                "description": description,
                "location": location.short() if location else None,
                "functions": list(item.functions),
            }
        )
        gate.diagnostics.append(
            Diagnostic(
                tool=TOOL,
                rule_id=UNMODELLED_RULE,
                severity="warning",
                message=(
                    f"{description} [{property_id}] is not a counterexample: its trace passes through "
                    f"{call_list(item.functions)}, which CBMC does not model (no body)"
                ),
                location=location,
            )
        )


def without_limits_of_cbmc(gate: CbmcGate, violated: list[dict]) -> list[dict]:
    open_orders = [result for result in violated if result.get("description") in RULE_OF_A_FAILURE]
    if open_orders:
        gate.report_order(gate.inputs.order.failed(open_orders))
    real = []
    for result in violated:
        if result in open_orders:
            continue
        if result.get("description") == LOST_STORE:
            gate.refuse_pointers([lost_store(result)])
            continue
        if property_class(result.get("property"), result.get("description")) != LIMIT_CLASS:
            real.append(result)
            continue
        location = location_from_cbmc(result.get("sourceLocation"))
        place = f"{location.short()}: " if location else ""
        reason = f"{place}{result['description']}; {HOW_TO_STAY_WITHIN_THE_LIMIT[result['description']]}"
        gate.gap_reasons.append(reason)
        gate.details["cbmc_limits"].append(reason)
        gate.record_unit_problem(location.file if location else None, reason)
        gate.diagnostics.append(Diagnostic(tool=TOOL, rule_id=LIMIT_CLASS, severity="warning", message=reason, location=location))
    return real


def report_counterexamples(gate: CbmcGate, violated: list[dict], verify_run: CbmcRun) -> list[FailureReport]:
    spec = gate.ctx.spec
    gate.details["properties_failed"] = len(violated)
    reports = []
    for result in violated:
        failure = failure_from_cbmc_property(
            result, raw_ref=verify_run.raw_ref, harness=spec.verification.harness, target_function=spec.target.function
        )
        reports.append(failure)
        gate.diagnostics.append(
            Diagnostic(
                tool=TOOL,
                rule_id=property_class(failure.property_id, failure.description),
                severity="error",
                message=f"{failure.description} [{failure.property_id}]",
                location=failure.location,
            )
        )
    gate.failures.extend(reports)
    return reports


def compare_with_the_compiled_program(gate: CbmcGate, violated: list[dict], reports: list[FailureReport]) -> None:
    for failure, fails in zip(reports, fails_natively(gate, violated), strict=True):
        if fails is not None:
            failure.explanation += FAILS_NATIVELY if fails else DOES_NOT_FAIL_NATIVELY
            gate.details[COUNTEREXAMPLES_NATIVELY][failure.property_id] = fails


def _at_the_written_goto(gate: CbmcGate, result: dict) -> dict:
    location = location_from_cbmc(result.get("sourceLocation"))
    if gate.inputs is None or location is None or location.file is None or location.line is None:
        return result
    place = Origin(location.file, location.line)
    found = filter(None, (goto_behind(place, Path(text).read_text(encoding="utf-8")) for text in gate.inputs.verify))
    goto = next(found, None)
    if goto is None:
        return result
    moved = {"sourceLocation": {**result["sourceLocation"], "file": goto.file, "line": str(goto.line)}}
    trace = [{**step, **moved} if step.get("property") == result.get("property") else step for step in steps_of(result.get("trace"))]
    return {**result, **moved, "trace": trace}


def report_unwind_failures(gate: CbmcGate, tally: PropertyTally, verify_run: CbmcRun) -> list[FailureReport]:
    spec = gate.ctx.spec
    unwind = spec.verification.unwind
    reports = []
    for result in tally.unwinding_failed:
        repeated = 0 if gate.unmodelled_functions() else repeated_iterations(result, spec.sources.editable)
        failure = unwind_failure(
            _at_the_written_goto(gate, result),
            raw_ref=verify_run.raw_ref,
            unwind=unwind,
            harness=spec.verification.harness,
            target_function=spec.target.function,
            repeated_iterations=repeated,
        )
        reports.append(failure)
        gate.details["unwind_failures"].append(
            {
                "property": failure.property_id,
                "description": failure.description,
                "location": failure.location.short() if failure.location else None,
                "repeated_iterations": repeated,
            }
        )
        gate.diagnostics.append(
            Diagnostic(
                tool=TOOL,
                rule_id="unwind",
                severity="warning",
                message=f"{failure.description} [{failure.property_id}]: unwind bound {unwind} is insufficient",
                location=failure.location,
            )
        )
    gate.failures.extend(reports)
    return reports


def _located(failure: FailureReport) -> str:
    return f" at {failure.location.short()}" if failure.location else ""


def insufficient_unwind_text(gate: CbmcGate, reports: list[FailureReport]) -> str:
    if not reports:
        return ""
    unwind = gate.ctx.spec.verification.unwind
    stalled = [entry["property"] for entry in gate.details["unwind_failures"] if entry["repeated_iterations"]]
    loops = ", ".join(f"{failure.property_id}{_located(failure)}" for failure in reports[:MAX_LISTED_ITEMS])
    return (
        f"{len(reports)} unwinding assertion(s) failed ({loops}): the unwind bound {unwind} is "
        "insufficient, so executions needing more iterations were not explored and the result is not sound "
        "for the input space; raising the bound requires a re-approved spec"
        + (f"; {STALLED_LOOP_TEXT.format(loops=', '.join(stalled[:MAX_LISTED_ITEMS]))}" if stalled else "")
    )


def _counterexample_summary(failure: FailureReport) -> str:
    summary = f"{failure.property_id} ({failure.description}){_located(failure)}"
    parameters = [item for item in failure.inputs if item.name.startswith(PARAMETER_PREFIX)] or failure.inputs
    if parameters:
        summary += " with " + ", ".join(
            f"{item.name.removeprefix(PARAMETER_PREFIX)}={item.value}" for item in parameters[:MAX_SUMMARY_INPUTS]
        )
    return summary


def _not_seen_natively(gate: CbmcGate, counterexamples: list[FailureReport]) -> str:
    replayed = gate.details[COUNTEREXAMPLES_NATIVELY]
    ids = [failure.property_id for failure in counterexamples if replayed.get(failure.property_id) is False]
    return f".{DOES_NOT_FAIL_NATIVELY} ({', '.join(ids[:MAX_LISTED_ITEMS])})" if ids else ""


@dataclass(frozen=True)
class ViolationFindings:
    counterexamples: list[FailureReport]
    split: ViolationSplit
    unwind_text: str


def counterexample_verdict(
    gate: CbmcGate, findings: ViolationFindings, tally: PropertyTally, verify_run: CbmcRun
) -> StageResult:
    counterexamples, unwind_text = findings.counterexamples, findings.unwind_text
    gate.details["vacuity"] = {"status": "skipped", "probes": {}, "note": "not run: real property violations found"}
    summary = f"CBMC found {len(counterexamples)} property violation(s) (counterexamples): " + "; ".join(
        _counterexample_summary(failure) for failure in counterexamples[:MAX_LISTED_ITEMS]
    )
    if len(counterexamples) > MAX_LISTED_ITEMS:
        summary += f"; and {len(counterexamples) - MAX_LISTED_ITEMS} more"
    summary += _not_seen_natively(gate, counterexamples)
    if unwind_text:
        summary += f". In addition, {unwind_text}"
    operands = gate.details.get(OPERAND_AGREEMENT.detail_key)
    also = [f"{operands}; {FIX_THE_OPERANDS_FIRST}"] if operands else []
    also += [*model_gap_reasons(gate, findings.split), *unapplied_flags_reasons(gate.details)]
    summary += "".join(f". In addition, {reason}" for reason in also)
    if tally.undecided:
        summary += f". {len(tally.undecided)} property(ies) could not be decided"
        if ran_out_of_memory(verify_run):
            summary += f" (CBMC ran out of memory: verification.memory_mb={gate.ctx.spec.verification.memory_mb})"
    return gate.finish(Outcome.FAIL, summary)


def undecided_verdict(gate: CbmcGate, tally: PropertyTally, verify_run: CbmcRun) -> StageResult:
    gate.details["vacuity"] = {"status": "skipped", "probes": {}, "note": "not run: undecided properties"}
    names = ", ".join(f"{result.get('property')} ({result.get('status')})" for result in tally.undecided[:MAX_LISTED_ITEMS])
    excerpt = messages_excerpt(verify_run.output, verify_run.proc.stderr)
    out_of_memory = ran_out_of_memory(verify_run)
    gate.diagnostics.extend(error_diagnostics(verify_run.output, "out-of-memory" if out_of_memory else "cbmc-error"))
    memory_mb = gate.ctx.spec.verification.memory_mb
    head = f"CBMC ran out of memory (verification.memory_mb={memory_mb}) and " if out_of_memory else "CBMC "
    return gate.finish(
        Outcome.ERROR,
        f"{head}could not decide {len(tally.undecided)} property(ies): {names}"
        + (f"; {MEMORY_REMEDY}" if out_of_memory else "")
        + (f"; {excerpt}" if excerpt else ""),
    )


def model_gap_reasons(gate: CbmcGate, split: ViolationSplit) -> list[str]:
    unmodelled = gate.unmodelled_functions()
    reasons = [unmodelled_reason(unmodelled, split.dependent)] if unmodelled else []
    if gate.undeclared_functions:
        reasons.append(undeclared_reason(gate.undeclared_functions))
    reasons.extend(gate.gap_reasons)
    return reasons + forced_include_reasons(gate.compile_options)


def unapplied_flags_reasons(details: dict) -> list[str]:
    held = details.get(UNAPPLIED_FLAGS.detail_key)
    return [held] if held else []
