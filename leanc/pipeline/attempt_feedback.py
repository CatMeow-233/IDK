from __future__ import annotations

from leanc.foundation.models import RepairRound, VerificationResult
from leanc.foundation.status import Status, is_success
from leanc.llm.inductive_prompts import by_feedback_priority, reason_code_text
from leanc.pipeline.repair_outlook import ruled_out_gates
from leanc.pipeline.repair_progress import all_gates_pass, gates_not_rechecked, stage_regressions
from leanc.specs.model import INDUCTIVE_GATE

MAX_PROOF_FEEDBACK_ITEMS = 3
MAX_PROOF_FEEDBACK_ITEM_CHARS = 280
PROOF_FEEDBACK_HEAD = "; proof feedback: "
PROOF_FEEDBACK_SEPARATOR = " | "
INDUCTIVE_ACCEPTED_NOTE = (
    "accepted (VERIFIED_INDUCTIVE: relative to the protected inductive harness and its claimed functions; "
    "never PROVED)"
)


def history_entry(r: RepairRound) -> dict:
    return {
        "round": r.round,
        "root_cause": r.root_cause,
        "files_changed": r.files_changed,
        "policy_allowed": None if r.policy is None else r.policy.allowed,
        "policy_violations": [] if r.policy is None else [f"{v.rule}: {v.message}" for v in r.policy.violations],
        "status_after": None if r.status_after is None else r.status_after.value,
        "fixed": r.fixed_failures,
        "introduced": r.introduced_failures,
        "reverted": r.reverted,
        "note": r.note,
    }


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
            note += f" ({label}: {'; '.join(entries)})"
    return note + proof_feedback(after)


def proof_feedback(vr: VerificationResult) -> str:
    codes = by_feedback_priority(code for code in vr.reason_codes if code.stage == INDUCTIVE_GATE)
    items = [reason_code_text(code)[:MAX_PROOF_FEEDBACK_ITEM_CHARS] for code in codes[:MAX_PROOF_FEEDBACK_ITEMS]]
    return PROOF_FEEDBACK_HEAD + PROOF_FEEDBACK_SEPARATOR.join(items) if items else ""
