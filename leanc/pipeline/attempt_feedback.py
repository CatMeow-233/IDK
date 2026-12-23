from __future__ import annotations

from collections import Counter
from collections.abc import Iterable, Sequence
from dataclasses import replace

from leanc.backends.approved_view import EDITABLE_DEPENDENCE_RULE_ID
from leanc.backends.cbmc.findings import unapplied_flags_reasons
from leanc.backends.cbmc.gate_state import HARNESS_PROBLEMS
from leanc.backends.sanitizer.driver_program import DRIVER_BINDINGS_RULE_ID
from leanc.foundation.models import Diagnostic, FailureReport, RepairRound, VerificationResult
from leanc.foundation.status import Outcome, Status, is_success
from leanc.llm.base import AttemptFeedback
from leanc.llm.inductive_prompts import by_feedback_priority, reason_code_text
from leanc.pipeline.repair_outlook import ruled_out_gates
from leanc.pipeline.repair_progress import (
    all_gates_pass,
    compare_key,
    gates_not_rechecked,
    judged_stages,
    stage_regressions,
)
from leanc.specs.model import INDUCTIVE_GATE

MAX_PROOF_FEEDBACK_ITEMS = 3
MAX_PROOF_FEEDBACK_ITEM_CHARS = 280
PROOF_FEEDBACK_HEAD = "; proof feedback: "
PROOF_FEEDBACK_SEPARATOR = " | "
MAX_HISTORY_ITEMS = 3
MAX_NOTED_ITEMS = 8
MAX_LISTED_ITEM_CHARS = 120
MAX_ROOT_CAUSE_CHARS = 400
CBMC_GATE = "cbmc"
SPEC_REMEDY = "no candidate can be verified while this holds; compile.flags and approved files change only in a new, approved spec version"
LEAN_TOOL = "lean"
SAME_REASON = "the same reason holds for:"
ERROR_SEVERITY = "error"
TEST_ORACLE_KIND = "test-oracle"
APPROVED_FILE_RULES = frozenset({EDITABLE_DEPENDENCE_RULE_ID, DRIVER_BINDINGS_RULE_ID})
INDUCTIVE_ACCEPTED_NOTE = (
    "accepted (VERIFIED_INDUCTIVE: relative to the protected inductive harness and its claimed functions; "
    "never PROVED)"
)


def _shown(items: Sequence[str], limit: int = MAX_HISTORY_ITEMS) -> list[str]:
    more = [f"... {len(items) - limit} more"] if len(items) > limit else []
    return [item[:MAX_LISTED_ITEM_CHARS] for item in items[:limit]] + more


def history_entry(r: RepairRound) -> dict:
    violations = [] if r.policy is None else [f"{v.rule}: {v.message}" for v in r.policy.violations]
    entry = {
        "round": r.round,
        "status_after": None if r.status_after is None else r.status_after.value,
        "reverted": r.reverted,
        "note": r.note,
        "root_cause": r.root_cause[:MAX_ROOT_CAUSE_CHARS],
        "introduced": _shown(r.introduced_failures),
        "fixed": _shown(r.fixed_failures),
        "policy_allowed": None if r.policy is None else r.policy.allowed,
        "policy_violations": violations,
        "files_changed": r.files_changed,
    }
    return {name: value for name, value in entry.items() if value not in (None, "", [])}


def accepted_note(vr: VerificationResult) -> str:
    if vr.status is Status.VERIFIED_INDUCTIVE:
        return INDUCTIVE_ACCEPTED_NOTE
    if is_success(vr.status):
        return "accepted (verified)"
    if all_gates_pass(vr):
        return "accepted (all required gates pass; no formal gate)"
    return "accepted (improvement; continuing)"


def _without_stages(vr: VerificationResult, names: list[str]) -> VerificationResult:
    return vr.model_copy(update={"stages": [stage for stage in vr.stages if stage.stage not in names]})


def reverted_note(rr: RepairRound, before: VerificationResult, after: VerificationResult) -> str:
    note = f"reverted: {after.status.value} is not an improvement over {before.status.value}"
    if rr.fixed_failures or rr.introduced_failures:
        note += f" (fixed {len(rr.fixed_failures)}, introduced {len(rr.introduced_failures)})"
    ruled_out = ruled_out_gates(after)
    ran_before, ran_after = _without_stages(before, ruled_out), _without_stages(after, ruled_out)
    for label, entries in (
        ("gate regression", stage_regressions(ran_before, ran_after)),
        ("not re-checked", gates_not_rechecked(ran_before, ran_after)),
        ("not run, the candidate was already ruled out", ruled_out),
    ):
        if entries:
            note += f" ({label}: {'; '.join(_shown(entries, MAX_NOTED_ITEMS))})"
    if INDUCTIVE_GATE not in ruled_out:
        note += proof_feedback(after)
    return "; ".join([note, *(_cbmc_without_verdict(after) or flag_refusals(after)), *approved_file_refusals(after)])


def _cbmc_without_verdict(vr: VerificationResult) -> list[str]:
    return [
        f"{stage.stage} {stage.outcome.value}: {stage.summary}"
        for stage in vr.stages
        if stage.stage == CBMC_GATE and stage.outcome in (Outcome.INCONCLUSIVE, Outcome.ERROR)
    ]


def flag_refusals(vr: VerificationResult) -> list[str]:
    return [reason for stage in vr.stages for reason in unapplied_flags_reasons(stage.details)]


def approved_file_refusals(vr: VerificationResult) -> list[str]:
    return [found.message for stage in vr.stages for found in stage.diagnostics if found.rule_id in APPROVED_FILE_RULES]


def lasting_refusals(vr: VerificationResult) -> list[str]:
    return list(dict.fromkeys([*flag_refusals(vr), *harness_problems(vr), *approved_file_refusals(vr)]))


def harness_problems(vr: VerificationResult) -> list[str]:
    return [reason for stage in vr.stages for reason in stage.details.get(HARNESS_PROBLEMS, [])]


def proof_feedback(vr: VerificationResult) -> str:
    codes = by_feedback_priority(code for code in vr.reason_codes if code.stage == INDUCTIVE_GATE)
    items = [reason_code_text(code)[:MAX_PROOF_FEEDBACK_ITEM_CHARS] for code in codes[:MAX_PROOF_FEEDBACK_ITEMS]]
    return PROOF_FEEDBACK_HEAD + PROOF_FEEDBACK_SEPARATOR.join(items) if items else ""


def _place(finding: FailureReport | Diagnostic) -> str:
    return "" if finding.location is None else finding.location.short()


def _evidence(failure: FailureReport) -> tuple:
    inputs = tuple((item.name, item.value) for item in failure.inputs)
    failed_check = failure.explanation if failure.kind == TEST_ORACLE_KIND else ""
    return compare_key(failure), failure.description, inputs, failed_check


def _new_failures(best: VerificationResult, attempt: VerificationResult) -> list[FailureReport]:
    known = best.all_failures()
    known_keys, known_evidence = set(map(compare_key, known)), set(map(_evidence, known))
    unmatched = Counter((_evidence(failure), _place(failure)) for failure in known)
    new = []
    for failure in attempt.all_failures():
        shown_for_best = (_evidence(failure), _place(failure))
        if unmatched[shown_for_best] > 0:
            unmatched[shown_for_best] -= 1
        else:
            new.append(failure)
    return sorted(new, key=lambda f: (_evidence(f) in known_evidence, not f.trace, compare_key(f) in known_keys))


def _one_per_lean_reason(failures: Iterable[FailureReport]) -> list[FailureReport]:
    groups: dict[str | int, list[FailureReport]] = {}
    for number, failure in enumerate(failures):
        _, _, reason = failure.description.partition("\n")
        groups.setdefault(reason if failure.tool == LEAN_TOOL and reason else number, []).append(failure)
    merged = []
    for first, *others in groups.values():
        if others:
            names = ", ".join(str(other.property_id) for other in others)
            first = first.model_copy(update={"description": f"{first.description}\n{SAME_REASON} {names}"})
        merged.append(first)
    return merged


def _new_errors(best: VerificationResult, attempt: VerificationResult) -> list[Diagnostic]:
    known = {(d.tool, d.message, _place(d)) for stage in best.stages for d in stage.diagnostics}
    known_messages = {(tool, message) for tool, message, _ in known}
    new = [
        d
        for stage in attempt.stages
        for d in stage.diagnostics
        if d.severity == ERROR_SEVERITY and (d.tool, d.message, _place(d)) not in known
    ]
    return sorted(new, key=lambda d: (d.tool, d.message) in known_messages)


def _gates_without_verdict(vr: VerificationResult) -> list[str]:
    judged = judged_stages(vr)
    return [
        f"{stage.stage} {stage.outcome.value}: {stage.summary}"
        for stage in vr.stages
        if stage.stage not in judged and stage.outcome is not Outcome.SKIPPED
    ]


def attempt_feedback(
    rr: RepairRound, diff: str, best: VerificationResult, attempt: VerificationResult | None
) -> AttemptFeedback:
    feedback = AttemptFeedback(
        round=rr.round, diff=diff, violations=[] if rr.policy is None else list(rr.policy.violations)
    )
    if attempt is None:
        return feedback
    return replace(
        feedback,
        gates_without_verdict=_gates_without_verdict(attempt),
        errors=_new_errors(best, attempt),
        failures=_one_per_lean_reason(_new_failures(best, attempt)),
    )
