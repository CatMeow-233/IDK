from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import NamedTuple

from leanc.backends.wp.console import ConsoleSummary
from leanc.backends.wp.goals import ContractApplication, GoalTally
from leanc.foundation.models import FailureReport
from leanc.foundation.status import Outcome

NO_OBLIGATION_RULE_ID = "no-proof-obligation"
MAX_LISTED = 3
MAX_LISTED_ITEM_CHARS = 300
MAX_REFUTATION_CHARS = 600
MAX_VACUITY_CHARS = 400


class Verdict(NamedTuple):
    outcome: Outcome
    summary: str
    rule_ids: tuple[str, ...] = ()


class _NotProved(NamedTuple):
    text: str
    rule_id: str | None = None


def first_stop(*steps: Callable[[], Verdict | None]) -> Verdict | None:
    return next((stop for step in steps if (stop := step()) is not None), None)


def excerpt(items: list[str], limit: int = MAX_LISTED) -> str:
    more = f" (+{len(items) - limit} more)" if len(items) > limit else ""
    return "; ".join(item[:MAX_LISTED_ITEM_CHARS] for item in items[:limit]) + more


@dataclass(frozen=True)
class ProofEvidence:
    target: str
    tally: GoalTally
    console: ConsoleSummary
    failures: list[FailureReport]
    missing_specification: list[str]
    model_gaps: list[str]
    contract: ContractApplication
    require_termination: bool
    provers: list[str]

    @property
    def proved_text(self) -> str:
        return f"{self.console.proved}/{self.console.total} goals proved"

    def descriptions(self, kind: str) -> list[str]:
        return [failure.description for failure in self.failures if failure.kind == kind]


def final_verdict(evidence: ProofEvidence) -> Verdict:
    if evidence.tally.invalid:
        return _refuted(evidence)
    problems = _reasons_not_proved(evidence)
    if problems:
        rule_ids = tuple(problem.rule_id for problem in problems if problem.rule_id)
        return Verdict(Outcome.INCONCLUSIVE, f"Frama-C/WP: {evidence.proved_text}; " + "; ".join(problem.text for problem in problems), rule_ids)
    return _proved(evidence)


def _refuted(evidence: ProofEvidence) -> Verdict:
    unproved = len(evidence.tally.unproved)
    return Verdict(
        Outcome.FAIL,
        f"Frama-C/WP refuted {len(evidence.tally.invalid)} goal(s): "
        + "; ".join(evidence.descriptions("counterexample"))[:MAX_REFUTATION_CHARS]
        + (f"; plus {unproved} unproved goal(s)" if unproved else ""),
    )


def _unproved_listing(unproved: list[dict]) -> str:
    listed = "; ".join(f"{entry['goal']} ({entry['verdict']})" for entry in unproved[:MAX_LISTED])
    more = f" (+{len(unproved) - MAX_LISTED} more)" if len(unproved) > MAX_LISTED else ""
    return f"{len(unproved)} goal(s) not proved: {listed}{more}"


def _reasons_not_proved(evidence: ProofEvidence) -> list[_NotProved]:
    target = evidence.target
    tally = evidence.tally
    problems: list[_NotProved] = []
    if not evidence.contract.applied:
        problems.append(_NotProved(f"the approved contract was not applied to {target}() (no {evidence.contract.missing_clause} goal for it)"))
    if tally.unproved:
        problems.append(_NotProved(_unproved_listing(tally.unproved)))
    if evidence.model_gaps:
        problems.append(_NotProved(f"WP's model does not cover this code, so no proof about it is accepted: {excerpt(evidence.model_gaps)}"))
    unreachable = len(evidence.console.unreachable_places)
    if tally.smoke_failed or unreachable:
        listed = "; ".join(evidence.descriptions("vacuity"))
        failed = f"{len(tally.smoke_failed) + unreachable} smoke test(s) failed - the contract or code is (partly) vacuous"
        problems.append(_NotProved(f"{failed}: {listed[:MAX_VACUITY_CHARS]}"))
    elif tally.smoke_total == 0:
        problems.append(_NotProved("WP ran no smoke test, so vacuity cannot be excluded", rule_id="no-smoke-test"))
    if evidence.missing_specification:
        problems.append(
            _NotProved(
                f"called function(s) with neither code nor ACSL specification ({', '.join(evidence.missing_specification)}): WP would rely on "
                "clauses Frama-C generated, not on proved or approved facts",
                rule_id="missing-specification",
            )
        )
    if tally.non_smoke == 0 or not tally.target_goals:
        text = f"WP generated no proof obligation for {target}() (is it defined in the editable sources?)"
        problems.append(_NotProved(text, NO_OBLIGATION_RULE_ID))
    return problems


def _proved(evidence: ProofEvidence) -> Verdict:
    tally = evidence.tally
    termination = (
        "termination proved" if evidence.require_termination else "partial correctness (termination not required)"
    )
    return Verdict(
        Outcome.PASS,
        f"Frama-C/WP: all {evidence.console.total} goals proved ({tally.non_smoke - len(tally.unproved)} proof "
        f"obligations incl. RTE guards, {tally.smoke_total} smoke tests passed) for the approved contract of "
        f"{evidence.target}(); {termination}; provers {', '.join(evidence.provers)}",
    )


def within_build_semantics(verdict: Verdict, unapplied_flags: tuple[str, ...]) -> Verdict:
    if verdict.outcome is not Outcome.PASS or not unapplied_flags:
        return verdict
    return Verdict(
        Outcome.INCONCLUSIVE,
        f"{verdict.summary} - under Frama-C's own model only: compile.flags {', '.join(unapplied_flags)} change the "
        "semantics of the built program and are not applied by Frama-C, so the proof does not cover the build "
        "(not PROVED)",
        rule_ids=("unapplied-flag",),
    )
