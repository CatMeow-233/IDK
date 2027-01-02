from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any, Protocol

from leanc.backends.cbmc.arbitrary_values import ARBITRARY_VALUE_RULE_ID, ARBITRARY_VALUES, arbitrary_values, no_certain_answer
from leanc.backends.cbmc.argv import Mode, build_cbmc_argv
from leanc.backends.cbmc.execution import (
    STAGE, TOOL, CbmcRun, ToolProblem, analysis_options, auxiliary_run_problem, snapshot_cwd, stopped_by_a_limit,
)
from leanc.backends.cbmc.harness import find_probes
from leanc.backends.cbmc.program_inputs import ProgramInputs
from leanc.backends.cbmc.property_selection import SHOW_PROPERTIES_FLAG, property_list, unanswered_properties
from leanc.backends.cbmc.vacuity import evaluate_probes
from leanc.backends.cbmc.vacuity_sites import site_failures, unreported_reason, unreported_sites
from leanc.backends.counterexample.properties import is_reach_probe
from leanc.foundation.models import Diagnostic, FailureReport, ToolInvocation
from leanc.foundation.runner import Limits, ProcResult
from leanc.foundation.status import Outcome
from leanc.specs.model import VerificationConfig
from leanc.toolchain.context import BackendContext

__all__ = ["UNWIND_CUTOFF_SUFFIX", "VACUITY_DISABLED", "VacuityGate", "check_vacuity", "start_vacuity", "vacuity_run_wanted"]

VACUITY_DISABLED = "vacuity check disabled in spec; cannot exclude vacuous verification"
UNWIND_CUTOFF_SUFFIX = " (possibly only because executions beyond the unwind bound were cut off)"
VACUITY_RULE_ID = "vacuity"
VACUITY_UNCHECKED_RULE_ID = "vacuity-unchecked"
VACUOUS_STATUS = "vacuous"
PROPERTY_LIST_LOG = "vacuity-properties"
SLICED_RUN = (
    "the vacuity run reached a limit and was repeated without the assignments that no probe and no assumption needs (--slice-formula); its paths "
    "lack inputs, so the native replay does not use them"
)
PROPERTY_LIST_RUN = "cbmc --show-properties of the vacuity program"


class VacuityGate(Protocol):
    ctx: BackendContext
    limits: Limits
    details: dict[str, Any]
    invocations: list[ToolInvocation]
    diagnostics: list[Diagnostic]
    failures: list[FailureReport]
    inputs: ProgramInputs | None
    smaller_bounds: Mapping[str, int]

    def execute_checked(self, mode: Mode, selected: Sequence[str] = ()) -> tuple[CbmcRun, ToolProblem | None]: ...


def vacuity_run_wanted(verification: VerificationConfig, harness_text: str) -> bool:
    has_probes, _ = find_probes(harness_text)
    return verification.vacuity_check and has_probes


def _no_probes_reason(harness: str) -> str:
    return (
        f"no LEANC_REACH probes in the harness {harness}; vacuity cannot be checked "
        '(add LEANC_REACH("label") after the call under verification)'
    )


def _skipped(gate: VacuityGate, note: str, problem: ToolProblem) -> tuple[ToolProblem, list[str]]:
    gate.details["vacuity"] = {"status": "skipped", "probes": {}, "note": f"{note}: {problem.summary}"}
    gate.diagnostics.extend(problem.diagnostics)
    return problem, []


def _record_failures(gate: VacuityGate, failures: list[FailureReport]) -> None:
    gate.failures.extend(failures)
    for failure in failures:
        gate.diagnostics.append(
            Diagnostic(tool=TOOL, rule_id=VACUITY_RULE_ID, severity="warning", message=failure.description, location=failure.location)
        )


def _warned(gate: VacuityGate, rule_id: str, reason: str) -> str:
    gate.diagnostics.append(Diagnostic(tool=TOOL, rule_id=rule_id, severity="warning", message=reason))
    return reason


def _vacuity_argv(gate: VacuityGate, selected: Sequence[str] = ()) -> list[str]:
    if gate.inputs is None:
        raise ValueError("the CBMC translation units were not prepared")
    inputs = gate.inputs.for_mode("vacuity")
    return build_cbmc_argv(gate.ctx, mode="vacuity", inputs=inputs, selected=selected, smaller=gate.smaller_bounds)


def _probe_names(listing: ProcResult) -> list[str] | str:
    listed = property_list(listing.stdout)
    return listed if isinstance(listed, str) else [entry["name"] for entry in listed if is_reach_probe(entry)]


def start_vacuity(gate: VacuityGate) -> None:

    def run_over_the_probes(listing: ProcResult) -> None:
        probes = _probe_names(listing)
        if not isinstance(probes, str):
            gate.ctx.ahead(_vacuity_argv(gate, probes), **analysis_options(gate.ctx, "vacuity", gate.limits))

    listing = [*_vacuity_argv(gate), SHOW_PROPERTIES_FLAG]
    gate.ctx.ahead(listing, run_over_the_probes, limits=gate.limits, cwd=snapshot_cwd(gate.ctx))


def _listed_probes(gate: VacuityGate) -> list[str] | ToolProblem:
    ctx = gate.ctx
    proc = ctx.run([*_vacuity_argv(gate), SHOW_PROPERTIES_FLAG], limits=gate.limits, cwd=snapshot_cwd(ctx))
    gate.invocations.append(proc.to_invocation(TOOL, ctx.run_dir, ctx.log_name(STAGE, PROPERTY_LIST_LOG)))
    problem = auxiliary_run_problem(PROPERTY_LIST_RUN, proc, gate.limits)
    if problem is not None:
        return problem
    probes = _probe_names(proc)
    return ToolProblem(Outcome.ERROR, f"{PROPERTY_LIST_RUN}: {probes}") if isinstance(probes, str) else probes


def _run_over_the_probes(gate: VacuityGate) -> CbmcRun | ToolProblem:
    probes = _listed_probes(gate)
    if isinstance(probes, ToolProblem):
        return probes
    run, problem = gate.execute_checked("vacuity", probes)
    if stopped_by_a_limit(run):
        sliced, still_stopped = gate.execute_checked("sliced", probes)
        if still_stopped is None:
            gate.details["notes"].append(SLICED_RUN)
            run, problem = sliced, None
    if problem is not None:
        return problem
    unanswered = unanswered_properties(run.output.results or [], probes)
    if unanswered:
        return ToolProblem(Outcome.ERROR, f"CBMC ({run.mode} run) gave no result for probe(s) {', '.join(unanswered)}")
    return run


def check_vacuity(gate: VacuityGate, harness_text: str, unwind_insufficient: bool) -> tuple[ToolProblem | None, list[str]]:
    verification = gate.ctx.spec.verification
    if not verification.vacuity_check:
        gate.details["vacuity"] = {"status": "disabled", "probes": {}}
        return None, [_warned(gate, VACUITY_UNCHECKED_RULE_ID, VACUITY_DISABLED)]
    if not vacuity_run_wanted(verification, harness_text):
        gate.details["vacuity"] = {"status": "unchecked", "probes": {}}
        return None, [_warned(gate, VACUITY_UNCHECKED_RULE_ID, _no_probes_reason(verification.harness))]
    vacuity_run = _run_over_the_probes(gate)
    if isinstance(vacuity_run, ToolProblem):
        return _skipped(gate, "vacuity run failed", vacuity_run)
    verdict = evaluate_probes(vacuity_run, harness_text, harness=verification.harness, unwind_insufficient=unwind_insufficient)
    gate.details["vacuity"] = verdict.details
    gate.details["notes"].extend(verdict.notes)
    if verdict.problem is not None:
        _record_failures(gate, verdict.failures)
        return verdict.problem, []
    sites = gate.inputs.sites if gate.inputs is not None else ()
    unreported = unreported_sites(vacuity_run.output.results or [], sites, verdict.details.get("unreported_labels", []))
    verdict.details["sites"] = len(sites)
    verdict.details["unreported_sites"] = [site.describe() for site in unreported]
    _record_failures(gate, verdict.failures + site_failures(unreported, vacuity_run.raw_ref, unwind_insufficient))
    reasons = [verdict.inconclusive] if verdict.inconclusive else []
    if unreported:
        verdict.details["status"] = VACUOUS_STATUS
        reasons.append(unreported_reason(unreported))
    values = [] if gate.details.get(ARBITRARY_VALUES) else arbitrary_values(vacuity_run.output.messages)
    if values:
        gate.details[ARBITRARY_VALUES] = [value.describe() for value in values]
        reasons.append(_warned(gate, ARBITRARY_VALUE_RULE_ID, no_certain_answer(values)))
    return None, [reason + (UNWIND_CUTOFF_SUFFIX if unwind_insufficient else "") for reason in reasons]
