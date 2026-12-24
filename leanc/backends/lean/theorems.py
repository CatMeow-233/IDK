from __future__ import annotations

from dataclasses import dataclass, field

from leanc.backends.lean.checker import CheckerStatus
from leanc.backends.lean.steps import GateAbort
from leanc.foundation.models import Diagnostic, FailureReport
from leanc.foundation.status import Outcome
from leanc.specs.model import LeanConfig

STANDARD_AXIOMS: tuple[str, ...] = ("propext", "Classical.choice", "Quot.sound")
SORRY_AXIOM = "sorryAx"
UNDEFINED_PROOF_MARKER = "not defined"
INVALID_STATEMENT = "invalid statement"
MAX_LISTED_CONSTANTS = 5
MISSING_CONSTANT_RULE = "missing-constant"
UNSAFE_CONSTANT_RULE = "unsafe-constant"
NON_STANDARD_AXIOM_RULE = "non-standard-axiom"
UNUSABLE_STATEMENT_RULE = "unusable-statement"
MODULES_CLASH_RULE = "modules-clash"
KERNEL_DISAGREEMENT_RULE = "kernel-disagreement"


@dataclass
class TheoremResult:
    name: str
    statement: str
    proof: str
    proved: bool = False
    axioms: list[str] = field(default_factory=list)
    reason: str = ""
    refused_by: str | None = None
    spec_error: str | None = None
    hypotheses: str = ""

    def as_dict(self) -> dict:
        record = {
            "name": self.name,
            "statement": self.statement,
            "proof": self.proof,
            "proved": self.proved,
            "axioms": list(self.axioms),
        }
        if self.reason:
            record["reason"] = self.reason
        if self.spec_error:
            record["spec_error"] = self.spec_error
        if self.hypotheses:
            record["hypotheses"] = self.hypotheses
        return record


def _settle_checked(theorem: TheoremResult, axioms: list[str], missing: list[str], unsafe: list[str]) -> None:
    nonstandard = sorted(axiom for axiom in axioms if axiom not in STANDARD_AXIOMS)
    if missing:
        theorem.refused_by = MISSING_CONSTANT_RULE
        theorem.reason = f"the proof refers to constants missing from the environment: {missing[:MAX_LISTED_CONSTANTS]}"
    elif unsafe:
        theorem.refused_by = UNSAFE_CONSTANT_RULE
        theorem.reason = (
            f"the proof depends on unsafe or partial constants (no kernel replay checks them): {unsafe[:MAX_LISTED_CONSTANTS]}"
        )
    elif nonstandard:
        theorem.refused_by = NON_STANDARD_AXIOM_RULE
        uses_only_sorry = nonstandard == [SORRY_AXIOM]
        theorem.reason = (
            f"uses `sorry` ({SORRY_AXIOM})" if uses_only_sorry else f"depends on non-standard axioms {nonstandard}"
        )
    else:
        theorem.proved = True


def _settle_unproved(theorem: TheoremResult, detail: str, failed_files: dict[str, str]) -> None:
    theorem.reason = detail
    if UNDEFINED_PROOF_MARKER in detail and failed_files:
        theorem.reason += " (" + "; ".join(f"{rel}: {state}" for rel, state in failed_files.items()) + ")"


def settle_theorem(theorem: TheoremResult, report: dict, failed_files: dict[str, str]) -> None:
    status = report.get("status")
    detail = str(report.get("detail") or "")
    axioms = [str(axiom) for axiom in report.get("axioms") or []]
    missing = [str(constant) for constant in report.get("missing") or []]
    unsafe = [str(constant) for constant in report.get("unsafe") or []]
    theorem.axioms = sorted(axioms)
    if status == CheckerStatus.SPEC_ERROR:
        theorem.refused_by = UNUSABLE_STATEMENT_RULE
        theorem.spec_error = detail or INVALID_STATEMENT
    elif status == CheckerStatus.CHECKED:
        _settle_checked(theorem, axioms, missing, unsafe)
    elif status == CheckerStatus.UNPROVED:
        _settle_unproved(theorem, detail, failed_files)
    else:
        raise GateAbort(Outcome.ERROR, f"the trusted checker returned an unknown status {status!r}")


def rule_diagnostics(theorems: list[TheoremResult]) -> list[Diagnostic]:
    return [
        Diagnostic(tool="lean", rule_id=theorem.refused_by, severity="error", message=f"{theorem.name}: {theorem.spec_error or theorem.reason}")
        for theorem in theorems
        if theorem.refused_by is not None
    ]


def unproved_theorem_failure(theorem: TheoremResult, lean: LeanConfig, checker_ref: str) -> FailureReport:
    return FailureReport(
        id=f"lean:unproved:{theorem.name}",
        kind="unproved",
        tool="lean",
        property_id=theorem.name,
        description=f"Lean theorem '{theorem.name}' ({theorem.statement}) is not proved by {theorem.proof}\n"
        f"reason: {theorem.reason}",
        explanation=(
            f"Define `{theorem.proof}` in an editable proof file ({', '.join(lean.proofs)}) as a theorem whose type "
            f"is exactly `{theorem.statement}` from {lean.spec_file}, proved with core Lean 4 tactics only (omega, "
            "simp, decide, induction, ...): no sorry/admit, no axioms, no native_decide."
        ),
        raw_ref=checker_ref,
    )
