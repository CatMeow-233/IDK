from __future__ import annotations

import re
from collections.abc import Iterator

from leanc.rules.acsl import Clause, find_annotations, parse_clauses
from leanc.rules.number_literals import is_an_integer_beyond_double, literals_rounded_twice

__all__ = [
    "DOUBLY_ROUNDED_LITERAL",
    "DROPPED_BEHAVIOR",
    "GUARDED_LOOP_ASSIGNS",
    "LONG_AS_A_FLOAT",
    "OBJECT_POINTER_RANGE",
    "ONE_SIDED_RANGE",
    "SIGN_OF_ZERO",
    "SUBSET",
    "XOR_WITH_A_CONSTANT",
    "misread_annotations",
]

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
DROPPED_BEHAVIOR = (
    "Frama-C removes a named behavior that promises a NaN or an infinity from the contract, its other clauses too, and assumes that it never "
    "applies; WP cannot prove such a promise: exclude its inputs with a requires clause"
)
ONE_SIDED_RANGE = (
    "WP loses the offset in front of a range with one bound, so it reads `p + 3 + (0 ..)` as `p + (0 ..)`; write both bounds, for example "
    "`p + (0 .. n - 1)`"
)
SUBSET = (
    "WP reads \\subset of a \\union as inside one member of the union, which is less than what is written; state the bounds of the index "
    "instead, for example `\\exists integer i; 0 <= i < n && p == a + i`"
)
OBJECT_POINTER_RANGE = "WP takes \\object_pointer of a range as true whatever the range is; write \\valid_read, or \\object_pointer of one pointer"
BEHAVIOR_GUARD = "for"
BEHAVIOR = "behavior"
ENSURES = "ensures"
NOT = "!"
IS_FINITE = "\\is_finite"
SPECIAL_FLOATS = frozenset({"\\is_NaN", "\\is_infinite", "\\is_plus_infinity", "\\is_minus_infinity", "\\NaN", "\\plus_infinity", "\\minus_infinity"})
ONE_SIDED_RANGE_RE = re.compile(r"[(\[]\s*\.\.(?!\s*[)\]])|(?<![(\[\s])\s*\.\.\s*[)\]]")
OBJECT_POINTER_RANGE_RE = re.compile(r"\\object_pointer\b[^;]*?\.\.")
SUBSET_WORD = "\\subset"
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


def _promises_a_special_float(tokens: list[str]) -> bool:
    return not SPECIAL_FLOATS.isdisjoint(tokens) or (IS_FINITE in tokens and NOT in tokens)


def _dropped_behaviors(clauses: list[Clause]) -> Iterator[int]:
    is_in_a_behavior = False
    for clause in clauses:
        head = clause.head()
        is_in_a_behavior = is_in_a_behavior or BEHAVIOR in head.modifiers
        if is_in_a_behavior and head.word == ENSURES and _promises_a_special_float(clause.tokens):
            yield clause.offsets[head.index]


def _misread(body: str) -> Iterator[tuple[int, str]]:
    clauses = parse_clauses(body)
    words = [(word, offset) for clause in clauses for word, offset in zip(clause.tokens, clause.offsets, strict=True)]
    yield from ((offset, GUARDED_LOOP_ASSIGNS) for offset in _guarded_loop_assigns(clauses))
    yield from ((offset, DROPPED_BEHAVIOR) for offset in _dropped_behaviors(clauses))
    yield from ((found.start(), ONE_SIDED_RANGE) for found in ONE_SIDED_RANGE_RE.finditer(body))
    yield from ((found.start(), OBJECT_POINTER_RANGE) for found in OBJECT_POINTER_RANGE_RE.finditer(body))
    yield from ((offset, SUBSET) for word, offset in words if word == SUBSET_WORD)
    yield from ((offset, SIGN_OF_ZERO) for word, offset in words if word == SIGN)
    yield from ((offset, DOUBLY_ROUNDED_LITERAL.format(literal)) for offset, literal in literals_rounded_twice(body))
    if any(FLOAT in word for word, _ in words):
        yield from ((offset, LONG_AS_A_FLOAT) for word, offset in words if is_an_integer_beyond_double(word))
    for clause in clauses:
        pairs = zip(clause.tokens, clause.tokens[1:], clause.offsets) if CONSTANTS.intersection(clause.tokens) else ()
        yield from ((offset, XOR_WITH_A_CONSTANT) for word, following, offset in pairs if word == following == XOR)


def misread_annotations(contents: str) -> list[tuple[int, str]]:
    read = find_annotations(f"{OPENER}{contents}{CLOSER}")
    return [found for annotation in read for found in _misread(annotation.body)]
