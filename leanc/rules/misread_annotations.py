from __future__ import annotations

from collections.abc import Iterator

from leanc.rules.acsl import Clause, find_annotations, parse_clauses
from leanc.rules.gap_kinds import GapKind
from leanc.rules.number_literals import is_an_integer_beyond_double, literals_rounded_twice

__all__ = [
    "DOUBLY_ROUNDED_LITERAL",
    "GUARDED_LOOP_ASSIGNS",
    "LONG_AS_A_FLOAT",
    "SIGN_OF_ZERO",
    "XOR_WITH_A_CONSTANT",
    "misread_annotations",
]

DOUBLY_ROUNDED_LITERAL = GapKind(
    "Frama-C rounds the hexadecimal float literal {} to double before it rounds it to float, so WP proves another value than the compiled "
    "program has; write the value with at most 24 significant bits",
    rule_id="doubly-rounded-literal",
)
LONG_AS_A_FLOAT = GapKind(
    "WP rounds a known integer above 2 to the 53rd to double before it rounds it to float, so (float) of it can be another number than in C; "
    "write the float value itself, for example 0x1p62f",
    rule_id="long-as-a-float",
)
GUARDED_LOOP_ASSIGNS = GapKind(
    "WP takes a `loop assigns` clause that belongs to a behavior (it stands behind a `for ...:`) as true for every call, so it does not "
    "see what the loop writes when the behavior does not apply; write one `loop assigns` with all places before the first `for`",
    rule_id="guarded-loop-assigns",
)
SIGN_OF_ZERO = GapKind(
    "WP gives -0.0 and 0.0 the same \\sign, the compiled program does not; state the property without \\sign",
    rule_id="sign-of-zero",
)
XOR_WITH_A_CONSTANT = GapKind(
    "Frama-C reads `\\true ^^ p` as true instead of !p, also where it works out \\true from \\false; write !p, or !(p <==> q) for p ^^ q",
    rule_id="xor-with-a-constant",
)
BEHAVIOR_GUARD = "for"
LOOP = "loop"
ASSIGNS = "assigns"
SIGN = "\\sign"
CONSTANTS = frozenset({"\\true", "\\false"})
FLOAT = "float"
XOR = "^"
OPENER, CLOSER = "/*@", "*/"


def _guarded_loop_assigns(clauses: list[Clause]) -> Iterator[int]:
    is_guarded = False
    for clause in clauses:
        head = clause.head()
        is_guarded = is_guarded or BEHAVIOR_GUARD in head.modifiers
        if is_guarded and clause.tokens[head.index : head.index + 2] == [LOOP, ASSIGNS]:
            yield clause.offsets[head.index]


def _misread(body: str) -> Iterator[tuple[int, GapKind]]:
    clauses = parse_clauses(body)
    words = [(word, offset) for clause in clauses for word, offset in zip(clause.tokens, clause.offsets, strict=True)]
    yield from ((offset, GUARDED_LOOP_ASSIGNS) for offset in _guarded_loop_assigns(clauses))
    yield from ((offset, SIGN_OF_ZERO) for word, offset in words if word == SIGN)
    yield from ((offset, DOUBLY_ROUNDED_LITERAL.about(literal)) for offset, literal in literals_rounded_twice(body))
    if any(FLOAT in word for word, _ in words):
        yield from ((offset, LONG_AS_A_FLOAT) for word, offset in words if is_an_integer_beyond_double(word))
    for clause in clauses:
        pairs = zip(clause.tokens, clause.tokens[1:], clause.offsets) if CONSTANTS.intersection(clause.tokens) else ()
        yield from ((offset, XOR_WITH_A_CONSTANT) for word, following, offset in pairs if word == following == XOR)


def misread_annotations(contents: str) -> list[tuple[int, GapKind]]:
    read = find_annotations(f"{OPENER}{contents}{CLOSER}")
    return [found for annotation in read for found in _misread(annotation.body)]
