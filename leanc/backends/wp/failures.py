from __future__ import annotations

import os
import re
from pathlib import Path

from leanc.backends.wp.gate_state import TOOL
from leanc.backends.wp.goals import SMOKE_PREFIX, goal_property
from leanc.backends.wp.model_gaps import ModelGap
from leanc.foundation.models import Diagnostic, FailureReport, Location, Severity
from leanc.rules.acsl import TargetContract

MAX_QUOTED_SOURCE_CHARS = 160
MISSING_CLAUSE_RULE = "missing-clause"
CONTRACT_NOT_APPLIED_RULE = "contract-not-applied"
ELLIPSIS = "..."
DIAGNOSTIC_RULE_BY_FAILURE_KIND = {"unproved": "unproved", "vacuity": "smoke-test", "counterexample": "invalid"}

_LOCATED_ERROR_RE = re.compile(
    r"^\[(?:kernel:)?(?P<rule>[\w:.-]+)\] (?P<file>.+?):(?P<line>\d+): (?:Failure: |User Error: |(?=syntax error))(?P<text>.+)$"
)
_MISSING_CLAUSE_RE = re.compile(r"^\[wp\] (?P<file>.+?):(?P<line>\d+): Warning: (?P<text>Missing .+)$")
_ACSL_OPENING_RE = re.compile(r"^(?:/\*@|//@|@)\s*")
_COMMENT_CLOSING_RE = re.compile(r"\s*\*/$")

SMOKE_TEST_EXPLANATION = (
    "WP smoke tests try to prove 'false' from the hypotheses at a program point; here a prover succeeded, "
    "so every property proved there holds vacuously. An inconsistent requires / assumes is a defect of the "
    "approved contract (fixing it needs a re-approved spec); dead code or an inconsistent loop invariant is "
    "a defect of the editable code or its annotations."
)
MODEL_GAP_EXPLANATION = (
    "WP can prove a wrong statement about this code, because its model of C differs here from what the compiled program "
    "does. A proof about it is not accepted, whatever the goals say. Change the named code, or the approved contract if "
    "the place is in a protected header."
)
UNREACHABLE_CODE_EXPLANATION = (
    "No path through the control flow of its function leads to this statement, whatever the inputs are (Frama-C/WP "
    "finds this without a prover), so nothing about the statement was checked. Remove it, or the jump that cuts it off."
)

TIMEOUT_VERDICT = "timeout"
TIMEOUT_ADVICE = (
    " The prover ran into this time limit. If the code is correct, a change of the spec can help: list another prover "
    "such as cvc5 in wp.provers, raise wp.prover_timeout_s, or both."
)


class SourceLines:
    def __init__(self, root: Path):
        self.root = root
        self._cache: dict[str, list[str]] = {}

    def _lines(self, rel: str) -> list[str]:
        if rel not in self._cache:
            path = self.root / rel
            self._cache[rel] = path.read_text(encoding="utf-8", errors="replace").splitlines() if path.is_file() else []
        return self._cache[rel]

    def quote(self, rel: str | None, line: int | None) -> str:
        if not rel or not line or os.path.isabs(rel) or rel.startswith(".."):
            return ""
        lines = self._lines(rel)
        if not 1 <= line <= len(lines):
            return ""
        text = " ".join(lines[line - 1].split())
        text = _COMMENT_CLOSING_RE.sub("", _ACSL_OPENING_RE.sub("", text)) or text
        if len(text) <= MAX_QUOTED_SOURCE_CHARS:
            return text
        return text[: MAX_QUOTED_SOURCE_CHARS - len(ELLIPSIS)] + ELLIPSIS


def _goal_location(entry: dict) -> Location:
    return Location(file=entry["file"], line=entry["line"], function=entry["function"])


def refuted_goal_failure(entry: dict, lines: SourceLines, report_ref: str | None) -> FailureReport:
    text = lines.quote(entry["file"], entry["line"])
    return FailureReport(
        id=f"wp:{entry['goal']}",
        kind="counterexample",
        tool=TOOL,
        property_id=entry["goal"],
        description=f"{entry['kind']} refuted: `{text}`" if text else f"{entry['kind']} refuted",
        location=_goal_location(entry),
        explanation=f"a prover reported the goal {entry['goal']} as INVALID: under the approved preconditions and the "
        "editable annotations (loop invariants, helper contracts) this property does not hold; the code or those "
        "annotations are wrong.",
        raw_ref=report_ref,
    )


def unproved_goal_failure(
    entry: dict, lines: SourceLines, report_ref: str | None, provers_tried: str, prover_timeout_s: int
) -> FailureReport:
    text = lines.quote(entry["file"], entry["line"])
    behavior = f" (behavior {entry['behavior']})" if entry.get("behavior") else ""
    return FailureReport(
        id=f"wp:{entry['goal']}",
        kind="unproved",
        tool=TOOL,
        property_id=entry["goal"],
        description=(
            f"{entry['kind']}{behavior} not proved: `{text}`" if text else f"{entry['kind']}{behavior} not proved"
        ),
        location=_goal_location(entry),
        explanation=(
            f"Frama-C/WP could not prove {entry['goal']} with {provers_tried} ({prover_timeout_s} s per goal; "
            f"verdict: {entry['verdict']}). Unproved is not refuted: the code may be correct but need proof "
            "annotations (loop invariants covering every variable the loop changes, loop assigns, helper "
            "contracts), or it may really violate the property for some input allowed by the preconditions."
            + (TIMEOUT_ADVICE if entry["verdict"] == TIMEOUT_VERDICT else "")
        ),
        raw_ref=report_ref,
    )


def _is_unreachable_behavior(prop: str, behavior: str | None) -> bool:
    return bool(prop.startswith(SMOKE_PREFIX) and prop.endswith("_assumes") or (behavior and "assumes" in prop))


def _smoke_test_description(prop: str, behavior: str | None, function: str, shown: str) -> str:
    if prop.startswith("wp_smoke_default_requires"):
        return f"inconsistent precondition: the requires clauses of {function}() can never hold together"
    if _is_unreachable_behavior(prop, behavior):
        return f"behavior {behavior or '?'} of {function}() can never apply (its assumes contradicts the requires)"
    if "dead_code" in prop:
        return f"dead code in {function}(): unreachable under the preconditions{shown}"
    if "dead_loop" in prop:
        return f"inconsistent loop invariant in {function}(): the loop body is unreachable{shown}"
    if "dead_call" in prop:
        return f"a call in {function}() never returns according to the callee's contract{shown}"
    return f"smoke test {prop} of {function}() failed{shown}"


def _shown_source(lines: SourceLines, file: str | None, line: int | None) -> str:
    text = lines.quote(file, line)
    return f": `{text}`" if text else ""


def smoke_test_failure(entry: dict, lines: SourceLines, target: str, report_ref: str | None) -> FailureReport:
    function = entry.get("function") or target
    shown = _shown_source(lines, entry["file"], entry["line"])
    return FailureReport(
        id=f"wp:smoke:{entry['goal']}",
        kind="vacuity",
        tool=TOOL,
        property_id=entry["goal"],
        description=_smoke_test_description(goal_property(entry), entry.get("behavior"), function, shown),
        location=Location(file=entry["file"], line=entry["line"], function=function),
        explanation=SMOKE_TEST_EXPLANATION,
        raw_ref=report_ref,
    )


def unreachable_code_failures(
    places: list[tuple[str, int]], lines: SourceLines, console_ref: str
) -> list[FailureReport]:
    return [
        FailureReport(
            id=f"wp:unreachable:{number}:{file}:{line}",
            kind="vacuity",
            tool=TOOL,
            property_id="unreachable-code",
            description=f"dead code: the control flow never reaches this statement{_shown_source(lines, file, line)}",
            location=Location(file=file, line=line),
            explanation=UNREACHABLE_CODE_EXPLANATION,
            raw_ref=console_ref,
        )
        for number, (file, line) in enumerate(places, 1)
    ]


def model_gap_failures(gaps: list[ModelGap], console_ref: str) -> list[FailureReport]:
    return [
        FailureReport(
            id=f"wp:model-gap:{number}",
            kind="unproved",
            tool=TOOL,
            property_id=f"model-gap:{gap.rule_id}",
            description=f"not covered by WP's model: {gap.problem}",
            location=Location(file=gap.file, line=gap.line) if gap.file else None,
            explanation=MODEL_GAP_EXPLANATION,
            raw_ref=console_ref,
        )
        for number, gap in enumerate(gaps, 1)
    ]


def contract_not_applied_failure(
    contracts: list[TargetContract], target: str, missing_clause: str, report_ref: str | None
) -> FailureReport:
    return FailureReport(
        id="wp:contract-not-applied",
        kind="unproved",
        tool=TOOL,
        property_id=CONTRACT_NOT_APPLIED_RULE,
        description=f"the approved contract of {target}() produced no {missing_clause} proof obligation",
        location=Location(file=contracts[0].file, line=contracts[0].line, function=target),
        explanation="Frama-C did not attach the approved ACSL contract to the definition of the target (is the "
        "protected header included by the editable source that defines it?). Without it nothing about the "
        "specified behaviour is proved.",
        raw_ref=report_ref,
    )


def failure_diagnostic(failure: FailureReport, rule_id: str | None = None) -> Diagnostic:
    return Diagnostic(
        tool=TOOL,
        rule_id=rule_id or DIAGNOSTIC_RULE_BY_FAILURE_KIND[failure.kind],
        severity="error" if failure.kind == "counterexample" else "warning",
        message=f"{failure.description} [{failure.property_id}]",
        location=failure.location,
    )


def _console_diagnostics(messages: list[str], pattern: re.Pattern[str], severity: Severity) -> list[Diagnostic]:
    located = [pattern.match(message) for message in dict.fromkeys(messages)]
    return [
        Diagnostic(
            tool=TOOL,
            rule_id=found.groupdict().get("rule", MISSING_CLAUSE_RULE),
            severity=severity,
            message=found["text"],
            location=Location(file=found["file"], line=int(found["line"])),
        )
        for found in located
        if found
    ]


def located_error_diagnostics(messages: list[str]) -> list[Diagnostic]:
    return _console_diagnostics(messages, _LOCATED_ERROR_RE, "error")


def missing_clause_diagnostics(messages: list[str]) -> list[Diagnostic]:
    return _console_diagnostics(messages, _MISSING_CLAUSE_RE, "warning")
