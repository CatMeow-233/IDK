from __future__ import annotations

from collections.abc import Iterator
from typing import NamedTuple

from leanc.rules.acsl import Clause, find_annotations, parse_clauses
from leanc.rules.number_literals import is_an_integer_beyond_double, literals_rounded_twice

__all__ = [
    "DOUBLY_ROUNDED_LITERAL",
    "GUARDED_LOOP_ASSIGNS",
    "LONG_AS_A_FLOAT",
    "SIGN_OF_ZERO",
    "XOR_WITH_A_CONSTANT",
    "misread_annotations",
]

DOUBLY_ROUNDED_RULE_ID = "doubly-rounded-literal"
DOUBLY_ROUNDED_LITERAL = (
    "Frama-C rounds the hexadecimal float literal {} to double before it rounds it to float, so WP proves another value than the compiled "
    "program has; write the value with at most 24 significant bits"
)
LONG_AS_A_FLOAT = (
    "WP rounds a known integer above 2 to the 53rd to double before it rounds it to float, so (float) of it can be another number than in C; "
    "write the float value itself, for example 0x1p62f"
)
GUARDED_LOOP_ASSIGNS = (
    "WP takes a `loop assigns` clause that belongs to a behavior (it stands behind a `for ...:`) as true for every call, so it does not "
    "see what the loop writes when the behavior does not apply; write one `loop assigns` with all places before the first `for`"
)
SIGN_OF_ZERO = "WP gives -0.0 and 0.0 the same \\sign, the compiled program does not; state the property without \\sign"
XOR_WITH_A_CONSTANT = (
    "Frama-C reads `\\true ^^ p` as true instead of !p, also where it works out \\true from \\false; write !p, or !(p <==> q) for p ^^ q"
)
BEHAVIOR_GUARD = "for"
LOOP = "loop"
ASSIGNS = "assigns"
SIGN = "\\sign"
CONSTANTS = frozenset({"\\true", "\\false"})
FLOAT = "float"
XOR = "^"
OPENER, CLOSER = "/*@", "*/"


class Misread(NamedTuple):
    offset: int
    problem: str
    rule_id: str


def _guarded_loop_assigns(clauses: list[Clause]) -> Iterator[int]:
    is_guarded = False
    for clause in clauses:
        head = clause.head()
        is_guarded = is_guarded or BEHAVIOR_GUARD in head.modifiers
        if is_guarded and clause.tokens[head.index : head.index + 2] == [LOOP, ASSIGNS]:
            yield clause.offsets[head.index]


def _misread(body: str) -> Iterator[Misread]:
    clauses = parse_clauses(body)
    words = [(word, offset) for clause in clauses for word, offset in zip(clause.tokens, clause.offsets, strict=True)]
    yield from (Misread(offset, GUARDED_LOOP_ASSIGNS, "guarded-loop-assigns") for offset in _guarded_loop_assigns(clauses))
    yield from (Misread(offset, SIGN_OF_ZERO, "sign-of-zero") for word, offset in words if word == SIGN)
    yield from (Misread(offset, DOUBLY_ROUNDED_LITERAL.format(literal), DOUBLY_ROUNDED_RULE_ID) for offset, literal in literals_rounded_twice(body))
    if any(FLOAT in word for word, _ in words):
        yield from (Misread(offset, LONG_AS_A_FLOAT, "long-to-float") for word, offset in words if is_an_integer_beyond_double(word))
    for clause in clauses:
        pairs = zip(clause.tokens, clause.tokens[1:], clause.offsets) if CONSTANTS.intersection(clause.tokens) else ()
        yield from (Misread(offset, XOR_WITH_A_CONSTANT, "xor-with-a-constant") for word, following, offset in pairs if word == following == XOR)


def misread_annotations(contents: str) -> list[Misread]:
    read = find_annotations(f"{OPENER}{contents}{CLOSER}")
    return [found for annotation in read for found in _misread(annotation.body)]
