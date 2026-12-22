from __future__ import annotations

from dataclasses import dataclass

from leanc.backends.wp.installation import prover_family


@dataclass(frozen=True)
class StepBudget:
    version: str
    steps: int


STEP_BUDGETS: dict[str, StepBudget] = {
    "alt-ergo": StepBudget("v2.6.4-1-g997f541", 20_000),
    "cvc5": StepBudget("This is cvc5 version 1.1.2", 1_000_000),
    "z3": StepBudget("Z3 version 4.8.12 - 64 bit", 32_000_000),
}
PROVERS_COVERING_COMBINATORIAL_SEARCH = ("cvc5", "z3")
COMPANION_OF_ALT_ERGO = "cvc5"
CALIBRATED_PROVERS = "; ".join(f"{family}: {budget.version}" for family, budget in STEP_BUDGETS.items())


def step_run_provers(listed: list[str]) -> list[str]:
    families = {prover_family(prover) for prover in listed}
    if "alt-ergo" not in families or families.intersection(PROVERS_COVERING_COMBINATORIAL_SEARCH):
        return list(listed)
    return [*listed, COMPANION_OF_ALT_ERGO]


def step_budget(prover: str) -> StepBudget:
    return STEP_BUDGETS[prover_family(prover)]


def uncalibrated_problem(prover: str, versions: list[str | None]) -> str | None:
    budget = STEP_BUDGETS.get(prover_family(prover))
    if budget is not None and versions and all(version == budget.version for version in versions):
        return None
    found = ", ".join(version or "no version" for version in versions) or "not found"
    return (
        f"every goal was proved, but {prover} ({found}) has no measured step budget for the smoke tests (measured: "
        f"{CALIBRATED_PROVERS}; alt-ergo needs {' or '.join(PROVERS_COVERING_COMBINATORIAL_SEARCH)} beside it), so "
        "nothing that is independent of the machine's load shows that the approved contract is free of "
        "contradictions; install a measured version or list only measured provers in wp.provers"
    )
