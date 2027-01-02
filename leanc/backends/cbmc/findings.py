from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

from leanc.backends.cbmc.arbitrary_values import ARBITRARY_VALUE_RULE_ID, ARBITRARY_VALUES, arbitrary_values, no_certain_answer
from leanc.backends.cbmc.argv import approved_bounds
from leanc.backends.cbmc.bodiless import (
    HAS_A_PRIVATE_BODY,
    DependentViolation,
    ViolationSplit,
    call_list,
    renamed_or_as_spelled,
    undeclared_reason,
    unmodelled_reason,
)
from leanc.backends.cbmc.compile_flags import FORCED_INCLUDE_RULE_ID, forced_include_reasons
from leanc.backends.cbmc.evaluation_order import RULE_OF_A_FAILURE
from leanc.backends.cbmc.execution import (
    CBMC_ERROR_RULE,
    MAX_LISTED_ITEMS,
    MEMORY_REMEDY,
    OUT_OF_MEMORY_RULE,
    TOOL,
    CbmcRun,
    error_diagnostics,
    messages_excerpt,
    ran_out_of_memory,
)
from leanc.backends.cbmc.gate_state import CbmcGate, HeldProblemKind
from leanc.backends.cbmc.loop_bounds import OpenLoop, open_loops, open_loops_below_their_bound, place_of_the_failure
from leanc.backends.cbmc.loop_remedies import listed_bounds
from leanc.backends.cbmc.native_replay import fails_natively
from leanc.backends.cbmc.operand_conversions import NO_OPERAND_AGREEMENT
from leanc.backends.cbmc.properties import PropertyTally
from leanc.backends.cbmc.unknown_pointers import lost_store
from leanc.backends.counterexample.locations import location_from_cbmc
from leanc.backends.counterexample.loop_progress import repeated_iterations
from leanc.backends.counterexample.properties import LIMIT_CLASS, property_class
from leanc.backends.counterexample.reports import (
    failure_from_cbmc_property,
    location_of_a_failure,
    unwind_failure,
)
from leanc.backends.counterexample.trace import steps_of
from leanc.foundation.models import Diagnostic, FailureReport, Location, StageResult
from leanc.foundation.status import Outcome
from leanc.rules.argument_lists import LIST_USED_AGAIN
from leanc.rules.assembly import LEFT_OUT_BY_CBMC
from leanc.rules.float_quotients import UNSURE_QUOTIENT
from leanc.rules.inserted_checks import MISSING_RETURN
from leanc.rules.library_models import COPIED_BESIDE_AN_UNSEEN_TEXT, LOST_STORE
from leanc.rules.object_lifetimes import goto_behind
from leanc.rules.preprocessor import Origin
from leanc.rules.symbol_names import extern_inline_bodies
from leanc.rules.writable_literals import MAY_WRITE_TO_A_LITERAL

MAX_SUMMARY_INPUTS = 6
PARAMETER_PREFIX = "param "
UNMODELLED_RULE = "unmodelled-callee"
SMALLER_BOUND_RULE_ID = "smaller-unwind-bound"
STALLED_LOOP_TEXT = (
    "in the trace of {loops} the last iterations changed nothing, so first check in the code whether the loop makes "
    "progress"
)
LEFT_OPEN_AT_SMALLER_BOUNDS = (
    "this run used smaller loop bounds than the approved ones ({bounds}) and does not show that {loops} ends there, so executions with more "
    "rounds were not explored"
)
COUNTED_ON = (
    "for a loop that stands directly behind an if or if/else whose condition CBMC knows, CBMC goes on counting where the last execution of the "
    "loop stopped, so such an inner loop can need a larger bound than its rounds, or a statement like `total += 0;` before it"
)
OPERAND_AGREEMENT = HeldProblemKind(detail_key="operand_problem", consequence=NO_OPERAND_AGREEMENT)
DECLARED_TYPES = HeldProblemKind(
    detail_key="declaration_problem",
    consequence="CBMC joins declarations of different types without converting values as the build does, so this gate cannot pass",
)
HOW_TO_STAY_WITHIN_THE_LIMIT = {
    UNSURE_QUOTIENT: "let the harness assume `x == 0 || fabs(x) >= FLT_MIN` (DBL_MIN for a double), or divide float values as "
    "`(float)((double)x / (double)y)`, which gives the same result",
    MAY_WRITE_TO_A_LITERAL: "call the library function by its name, or make the parameter a pointer to const",
    COPIED_BESIDE_AN_UNSEEN_TEXT: "name the arrays in every strcpy(), strncpy(), strcat() and strncat(), for example `strcpy(person->full, "
    "person->first)`, without a cast, a stored pointer or a function pointer, or copy the text into a buffer of its own first",
    LIST_USED_AGAIN: "hand over a copy made with va_copy(), or start the list again with va_end() and va_start()",
    LEFT_OUT_BY_CBMC: "write the function in C, or call a compiler builtin (`__builtin_bswap32`, `__builtin_add_overflow`) instead",
}
WAYS_OUT = {
    **HOW_TO_STAY_WITHIN_THE_LIMIT,
    MISSING_RETURN: "C gives the call no value there, and the compiled program returns whatever a register holds; return a value on every path, "
    "or let the harness assume that this path is not taken",
}
DEPENDS_ON_A_VALUE = frozenset({UNSURE_QUOTIENT, MISSING_RETURN})
PROBES_BEHIND_A_LIMIT = "the vacuity probes were not judged: executions end at the check of the va_list, so a probe behind it cannot be reached"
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
        if result.get("description") not in WAYS_OUT:
            real.append(result)
            continue
        location = location_of_a_failure(result)
        place = f"{location.short()}: " if location else ""
        reason = f"{place}{result['description']}; {WAYS_OUT[result['description']]}"
        rule_id = property_class(result.get("property"), result["description"])
        gate.gap_reasons.append(reason)
        gate.details["cbmc_limits"] += [reason] if rule_id == LIMIT_CLASS else []
        if result["description"] not in DEPENDS_ON_A_VALUE:
            gate.record_unit_problem(location.file if location else None, reason)
        gate.diagnostics.append(Diagnostic(tool=TOOL, rule_id=rule_id, severity="warning", message=reason, location=location))
    return real


def ends_at_a_limit(gate: CbmcGate, violated: list[dict]) -> bool:
    ends = any(result.get("description") == LIST_USED_AGAIN for result in violated)
    if ends:
        gate.note(PROBES_BEHIND_A_LIMIT)
    return ends


def _named(result: dict) -> str:
    return f"{result.get('description')} [{result.get('property')}]"


def without_uncertain_violations(gate: CbmcGate, violated: list[dict], verify_run: CbmcRun) -> list[dict]:
    values = arbitrary_values(verify_run.output.messages)
    gate.details[ARBITRARY_VALUES] = [value.describe() for value in values]
    if not values:
        return violated
    reason = no_certain_answer(values)
    reported = f"; CBMC reports {', '.join(map(_named, violated[:MAX_LISTED_ITEMS]))}" if violated else ""
    gate.gap_reasons.append(reason + reported)
    if not violated:
        gate.warn(ARBITRARY_VALUE_RULE_ID, reason)
    for file in {value.location.file for value in values if value.location}:
        gate.record_unit_problem(file, reason)
    gate.diagnostics.extend(
        Diagnostic(
            tool=TOOL,
            rule_id=ARBITRARY_VALUE_RULE_ID,
            severity="warning",
            message=f"{_named(result)} is not shown to be a counterexample: CBMC used an arbitrary value where it cannot compute an expression",
            location=location_from_cbmc(result.get("sourceLocation")),
        )
        for result in violated
    )
    return []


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


def _at_the_failing_step(result: dict) -> dict:
    return {**result, "sourceLocation": place_of_the_failure(result) or result.get("sourceLocation")}


def _approved_bounds_of(gate: CbmcGate, left_open: Iterable[OpenLoop]) -> dict[str, int]:
    verification = gate.ctx.spec.verification
    approved = approved_bounds(verification)
    return {loop: approved.get(loop, verification.unwind) for found in left_open for loop in found.suspects}


def _are_insufficient(bounds: dict[str, int]) -> str:
    same = set(bounds.values())
    return f"unwind bound {same.pop()} is insufficient" if len(same) == 1 else f"unwind bounds ({listed_bounds(bounds)}) are insufficient"


def report_unwind_failures(gate: CbmcGate, tally: PropertyTally, verify_run: CbmcRun) -> list[FailureReport]:
    spec = gate.ctx.spec
    reports, left_open = [], {found.property_id: found for found in open_loops(verify_run.output)}
    below = {found.property_id for found in open_loops_below_their_bound(verify_run.output, verify_run.smaller)}
    for result in (item for item in tally.unwinding_failed if str(item.get("property")) not in below):
        bounds = _approved_bounds_of(gate, [left_open[str(result.get("property"))]])
        repeated = 0 if gate.unmodelled_functions() else repeated_iterations(result, spec.sources.editable)
        failure = unwind_failure(
            _at_the_written_goto(gate, _at_the_failing_step(result)),
            raw_ref=verify_run.raw_ref,
            unwind=next(iter(bounds.values())) if len(set(bounds.values())) == 1 else None,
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
                message=f"{failure.description} [{failure.property_id}]: {_are_insufficient(bounds)}",
                location=failure.location,
            )
        )
    gate.failures.extend(reports)
    return reports


def _located(failure: FailureReport) -> str:
    return f" at {failure.location.short()}" if failure.location else ""


def insufficient_unwind_text(gate: CbmcGate, reports: list[FailureReport], verify_run: CbmcRun) -> str:
    left_open, below = open_loops(verify_run.output), open_loops_below_their_bound(verify_run.output, verify_run.smaller)
    if below:
        loops = ", ".join(map(str, below[:MAX_LISTED_ITEMS]))
        text = LEFT_OPEN_AT_SMALLER_BOUNDS.format(loops=loops, bounds=listed_bounds(verify_run.smaller))
        gate.warn(SMALLER_BOUND_RULE_ID, text)
        return text
    if not reports:
        return ""
    stalled = [entry["property"] for entry in gate.details["unwind_failures"] if entry["repeated_iterations"]]
    loops = ", ".join(f"{failure.property_id}{_located(failure)}" for failure in reports[:MAX_LISTED_ITEMS])
    bounds = _are_insufficient(_approved_bounds_of(gate, [found for found in left_open if found.is_violated]))
    return (
        f"{len(reports)} unwinding assertion(s) failed ({loops}): the {bounds}, "
        "so executions needing more iterations were not explored and the result is not sound "
        f"for the input space; raising the bound requires a re-approved spec; {COUNTED_ON}"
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
    misread = misreading_problems(gate.details)
    also = [f"{'; '.join(misread)}; {FIX_THE_OPERANDS_FIRST}"] if misread else []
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
    gate.diagnostics.extend(error_diagnostics(verify_run.output, OUT_OF_MEMORY_RULE if out_of_memory else CBMC_ERROR_RULE))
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
    private = extern_inline_bodies(gate.inputs.trees) if unmodelled and gate.inputs.trees else {}
    reasons += [
        HAS_A_PRIVATE_BODY.format(function=name, place=Location(file=file, line=line).short())
        for (file, line), name in private.items() if name in renamed_or_as_spelled(unmodelled)
    ]
    if gate.undeclared_functions:
        reasons.append(undeclared_reason(gate.undeclared_functions))
    forced = forced_include_reasons(gate.compile_options)
    for reason in forced:
        gate.warn(FORCED_INCLUDE_RULE_ID, reason)
    return reasons + gate.gap_reasons + forced


def misreading_problems(details: dict) -> list[str]:
    return [details[kind.detail_key] for kind in (OPERAND_AGREEMENT, DECLARED_TYPES) if details.get(kind.detail_key)]


def unapplied_flags_reasons(details: dict) -> list[str]:
    held = details.get(UNAPPLIED_FLAGS.detail_key)
    return [held] if held else []
