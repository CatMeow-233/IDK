from __future__ import annotations

from collections.abc import Iterator

from leanc.rules.acsl import Clause, find_annotations, parse_clauses

__all__ = ["GUARDED_LOOP_ASSIGNS", "SIGN_OF_ZERO", "XOR_WITH_TRUE", "misread_annotations"]

GUARDED_LOOP_ASSIGNS = (
    "WP takes a `loop assigns` clause that belongs to a behavior (it stands behind a `for ...:`) as true for every call, so it does not "
    "see what the loop writes when the behavior does not apply; write one `loop assigns` with all places before the first `for`"
)
SIGN_OF_ZERO = "WP gives -0.0 and 0.0 the same \\sign, the compiled program does not; state the property without \\sign"
XOR_WITH_TRUE = "Frama-C reads `\\true ^^ p` as true instead of !p; write !p"
BEHAVIOR_GUARD = "for"
LOOP = "loop"
ASSIGNS = "assigns"
SIGN = "\\sign"
TRUE = "\\true"
XOR = "^"
OPENER, CLOSER = "/*@", "*/"


def _guarded_loop_assigns(clauses: list[Clause]) -> Iterator[int]:
    is_guarded = False
    for clause in clauses:
        head = clause.head()
        is_guarded = is_guarded or BEHAVIOR_GUARD in head.modifiers
        if is_guarded and clause.tokens[head.index : head.index + 2] == [LOOP, ASSIGNS]:
            yield clause.offsets[head.index]


def _misread(clauses: list[Clause]) -> Iterator[tuple[int, str]]:
    yield from ((offset, GUARDED_LOOP_ASSIGNS) for offset in _guarded_loop_assigns(clauses))
    for clause in clauses:
        words = list(zip(clause.tokens, clause.offsets, strict=True))
        yield from ((offset, SIGN_OF_ZERO) for word, offset in words if word == SIGN)
        if TRUE in clause.tokens:
            yield from ((at, XOR_WITH_TRUE) for (word, at), (following, _) in zip(words, words[1:]) if word == following == XOR)


def misread_annotations(contents: str) -> list[tuple[int, str]]:
    read = find_annotations(f"{OPENER}{contents}{CLOSER}")
    return [(offset, problem) for annotation in read for offset, problem in _misread(parse_clauses(annotation.body))]
