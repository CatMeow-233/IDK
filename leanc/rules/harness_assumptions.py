from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass

from leanc.rules.preprocessor import Origin, linemarker
from leanc.rules.unit_view import Scope, UnitView, unclassified_reference

__all__ = ["ASSUME_BUILTINS", "ASSUME_SPELLINGS", "AssumeSite", "assume_sites", "assumption_texts", "listed_assumptions", "spelled"]

ASSUME_BUILTIN = "__CPROVER_assume"
VERIFIER_ASSUME_BUILTIN = "__VERIFIER_assume"
ASSUME_BUILTINS = (ASSUME_BUILTIN, VERIFIER_ASSUME_BUILTIN)
ASSUME_SPELLINGS = {ASSUME_BUILTIN: "LEANC_ASSUME", VERIFIER_ASSUME_BUILTIN: VERIFIER_ASSUME_BUILTIN}
HEXADECIMAL, OCTAL, CHARACTER_VALUES = 16, 8, 256
OCTAL_DIGITS_AS_CBMC_READS_THEM = str.maketrans("89", "00")
_BLANKED_LITERAL_RE = re.compile(r'" *"')
_BLANKED_LITERALS_RE = re.compile(r'" *"(?:\s*" *")*')
_ESCAPE_RE = re.compile(r"\\(?:x([0-9a-fA-F]+)|u([0-9a-fA-F]{4})|U([0-9a-fA-F]{8})|([0-9]+)|(.))")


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


def _character_as_cbmc_reads_it(escape: re.Match[str]) -> str:
    *hexadecimal, octal, other = escape.groups("")
    if other:
        return other
    code = int(octal.translate(OCTAL_DIGITS_AS_CBMC_READS_THEM), OCTAL) if octal else int("".join(hexadecimal), HEXADECIMAL)
    return chr(code % CHARACTER_VALUES)


def _quoted_builtins(view: UnitView) -> list[str]:
    problems = []
    for literals in _BLANKED_LITERALS_RE.finditer(view.code):
        spans = [part.span() for part in _BLANKED_LITERAL_RE.finditer(view.code, *literals.span())]
        parts = [view.source.nocomment[start + 1 : end - 1] for start, end in spans]
        text = "".join(_ESCAPE_RE.sub(_character_as_cbmc_reads_it, part) for part in parts)
        if text in ASSUME_BUILTINS:
            problems.append(
                f"{view.where(literals.start())}: the string {text} gives a function that name (asm label or alias attribute)"
            )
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


def spelled(pp: str, start: int, end: int) -> str:
    code = " ".join(line for line in pp[start:end].split("\n") if linemarker(line.strip()) is None)
    return " ".join(code.split())


def assumption_texts(pp: str, assumes: Iterable[AssumeSite]) -> tuple[str, ...]:
    texts = []
    for assume in assumes:
        where = f"{assume.origin.file}:{assume.origin.line}" if assume.origin else "?"
        texts.append(f"{where}: {spelled(pp, assume.open + 1, assume.close)}")
    return tuple(texts)


def listed_assumptions(units: Iterable[tuple[str, UnitView]]) -> dict[str, list[str]]:
    assumptions: list[str] = []
    unclassified: list[str] = []
    for pp, view in units:
        assumes, problems = assume_sites(view)
        assumptions += assumption_texts(pp, assumes)
        unclassified += problems
    return {"assumptions": list(dict.fromkeys(assumptions)), "unclassified": list(dict.fromkeys(unclassified))}
