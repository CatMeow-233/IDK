from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass

from leanc.rules.preprocessor import Origin, linemarker
from leanc.rules.unit_view import Scope, UnitView, unclassified_reference

__all__ = ["ASSUME_BUILTINS", "AssumeSite", "assume_sites", "assumption_texts"]

ASSUME_BUILTIN = "__CPROVER_assume"
VERIFIER_ASSUME_BUILTIN = "__VERIFIER_assume"
ASSUME_BUILTINS = (ASSUME_BUILTIN, VERIFIER_ASSUME_BUILTIN)
ASSUME_SPELLINGS = {ASSUME_BUILTIN: "LEANC_ASSUME", VERIFIER_ASSUME_BUILTIN: VERIFIER_ASSUME_BUILTIN}


@dataclass(frozen=True)
class AssumeSite:
    start: int
    open: int
    close: int
    origin: Origin | None
    builtin: str = ASSUME_BUILTIN

    @property
    def spelling(self) -> str:
        return ASSUME_SPELLINGS[self.builtin]


def assume_sites(view: UnitView) -> tuple[list[AssumeSite], list[str]]:
    assumes: list[AssumeSite] = []
    problems: list[str] = []
    for reference in view.references(ASSUME_BUILTINS):
        scope = view.context_of(reference.start)
        if scope is Scope.UNKNOWN_BLOCK:
            problems.append(unclassified_reference(view, reference))
            continue
        if scope is not Scope.BODY:
            continue
        opening = view.call_open(reference.end)
        close = None if opening is None else view.pairs.get(opening)
        if opening is None or close is None:
            problems.append(f"{view.where(reference.start)}: {reference.name} is used other than in a direct call")
            continue
        if view.has_top_level_comma(opening, close):
            problems.append(f"{view.where(reference.start)}: {reference.name} must have exactly one argument")
            continue
        assumes.append(AssumeSite(reference.start, opening, close, view.origin(reference.start), reference.name))
    return assumes, problems


def assumption_texts(pp: str, assumes: Iterable[AssumeSite]) -> tuple[str, ...]:
    texts = []
    for assume in assumes:
        where = f"{assume.origin.file}:{assume.origin.line}" if assume.origin else "?"
        lines = pp[assume.open + 1 : assume.close].split("\n")
        code = " ".join(line for line in lines if linemarker(line.strip()) is None)
        texts.append(f"{where}: {' '.join(code.split())}")
    return tuple(texts)
