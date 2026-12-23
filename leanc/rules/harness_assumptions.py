from __future__ import annotations

import re
import sys
from collections.abc import Iterable
from dataclasses import dataclass

from leanc.rules.preprocessor import Origin, linemarker
from leanc.rules.unit_view import Scope, UnitView, unclassified_reference

__all__ = ["ASSUME_BUILTINS", "AssumeSite", "assume_sites", "assumption_texts", "listed_assumptions"]

ASSUME_BUILTIN = "__CPROVER_assume"
VERIFIER_ASSUME_BUILTIN = "__VERIFIER_assume"
ASSUME_BUILTINS = (ASSUME_BUILTIN, VERIFIER_ASSUME_BUILTIN)
ASSUME_SPELLINGS = {ASSUME_BUILTIN: "LEANC_ASSUME", VERIFIER_ASSUME_BUILTIN: VERIFIER_ASSUME_BUILTIN}
HEXADECIMAL, OCTAL = 16, 8
_BLANKED_LITERALS_RE = re.compile(r'" *"(?:\s*" *")*')
_LITERAL_RE = re.compile(r'"((?:[^"\\]|\\.)*)"')
_NUMERIC_ESCAPE_RE = re.compile(r"\\(?:x([0-9a-fA-F]+)|([0-7]{1,3}))")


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


def _escaped_character(escape: re.Match[str]) -> str:
    code = int(escape[1], HEXADECIMAL) if escape[1] else int(escape[2], OCTAL)
    return chr(min(code, sys.maxunicode))


def _quoted_builtins(view: UnitView) -> list[str]:
    problems = []
    for literals in _BLANKED_LITERALS_RE.finditer(view.code):
        parts = _LITERAL_RE.findall(view.source.nocomment, literals.start(), literals.end())
        text = "".join(_NUMERIC_ESCAPE_RE.sub(_escaped_character, part) for part in parts)
        if text in ASSUME_BUILTINS:
            problems.append(f"{view.where(literals.start())}: the string {text} gives a function that name in an asm label")
    return problems


def assume_sites(view: UnitView) -> tuple[list[AssumeSite], list[str]]:
    assumes: list[AssumeSite] = []
    problems = _quoted_builtins(view)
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


def listed_assumptions(units: Iterable[str]) -> dict[str, list[str]]:
    assumptions: list[str] = []
    unclassified: list[str] = []
    for pp in units:
        assumes, problems = assume_sites(UnitView(pp))
        assumptions += assumption_texts(pp, assumes)
        unclassified += problems
    return {"assumptions": list(dict.fromkeys(assumptions)), "unclassified": list(dict.fromkeys(unclassified))}
