from __future__ import annotations

import re
from bisect import bisect_right
from collections.abc import Callable, Collection, Iterable, Iterator
from dataclasses import dataclass, field
from functools import partial
from itertools import accumulate

from leanc.rules.clang_nodes import CALL, called_function, is_scalar
from leanc.rules.clang_tree import (
    COMPOUND_ASSIGNMENT, PARENTHESES, Wrap, children, end_offset, nodes, source_offset, spelled_type,
)
from leanc.rules.constant_values import EvaluatedCode
from leanc.rules.inserted_checks import INSERTED_PREFIX
from leanc.rules.library_models import HIDDEN_PLACE
from leanc.rules.object_lifetimes import COMPOUND_LITERAL
from leanc.rules.preprocessor import origin_lines
from leanc.rules.writable_literals import (
    ASSIGNMENTS, ATOMIC_ACCESS, PART_OF_A_NUMBER, WRITERS_OF_BYTES, may_be_written_through, pointers_to, written_through,
)

__all__ = ["UNNAMED_RECORD", "LostStore", "PointerStore", "hidden_places", "is_an_assignment", "pointer_stores", "pointers_with_their_holders"]

STORED_PLACE = f"{INSERTED_PREFIX}place"
UNNAMED_RECORD = ""
_TAG_RE = re.compile(r"(?:struct|union) (\w+)$")
_TYPE_WITH_A_NAME_RE = re.compile(r"[\w *]+")


@dataclass(frozen=True, order=True)
class LostStore:
    file: str
    line: int
    function: str
    is_in_the_library: bool = False
    doubt: str = field(default="", compare=False)

    def describe(self) -> str:
        return f"in {self.function}() of the C library" if self.is_in_the_library else f"{self.file}:{self.line}"


@dataclass(frozen=True)
class PointerStore:
    hidden: Wrap
    lines: range
    record: str | None = None
    is_an_argument: bool = False


def _wrap(node: dict, opening: str, closing: str) -> Wrap:
    return Wrap(source_offset(node), end_offset(node), opening, closing)


def _hidden(node: dict, address: str) -> Wrap:
    declared = f"const void *{HIDDEN_PLACE}(const void *);"
    moved = f"(__typeof__({STORED_PLACE})){HIDDEN_PLACE}((const void *){STORED_PLACE})"
    return _wrap(node, f"({{ __auto_type {STORED_PLACE} = {address}(", f"); {declared} {moved}; }})")


def _hidden_argument(pointer: dict) -> Wrap:
    spelled = spelled_type(pointer["type"])
    converted = f"({spelled})" if _TYPE_WITH_A_NAME_RE.fullmatch(spelled) else "(void *)"
    return _wrap(pointer, f"({{ const void *{HIDDEN_PLACE}(const void *); {converted}{HIDDEN_PLACE}((const void *)(", ")); })")


def _holds_a_literal(node: dict) -> bool:
    return any(part["kind"] == COMPOUND_LITERAL for part in nodes(node))


def _record(place: dict) -> str | None:
    tagged = _TAG_RE.match(spelled_type(place["type"]))
    return tagged[1] if tagged else None if is_scalar(place) else UNNAMED_RECORD


def is_an_assignment(node: dict) -> bool:
    return node["kind"] == COMPOUND_ASSIGNMENT or node.get("opcode") in ASSIGNMENTS


def pointers_with_their_holders(place: dict) -> Iterator[tuple[dict, dict]]:
    for pointer in pointers_to(place):
        holder = next((node for node in nodes(place) if any(part is pointer for part in children(node))), None)
        if holder is not None and not _holds_a_literal(holder):
            yield pointer, holder


def _stores_to(place: dict, lines_of_the_statement: Callable[[], range]) -> Iterator[PointerStore]:
    while place["kind"] == PARENTHESES or place.get("opcode") in PART_OF_A_NUMBER:
        [place] = children(place)
    for pointer, holder in pointers_with_their_holders(place):
        if holder.get("isArrow"):
            yield PointerStore(_hidden(pointer, "&*"), lines_of_the_statement())
            continue
        hidden = _hidden(holder, "&")
        whole = Wrap(hidden.begin, hidden.end, f"(*{hidden.opening}", f"{hidden.closing})")
        yield PointerStore(whole, lines_of_the_statement(), _record(holder) if holder is place else None)


def _stores(node: dict, lines_of: Callable[[dict], range]) -> Iterator[PointerStore]:
    parts = children(node)
    if is_an_assignment(node):
        yield from _stores_to(parts[0], partial(lines_of, node))
    elif node["kind"] in (CALL, ATOMIC_ACCESS):
        is_a_call = node["kind"] == CALL
        called, arguments = (called_function(node), parts[1:]) if is_a_call else (node.get("name"), sorted(parts, key=source_offset))
        written = () if called in WRITERS_OF_BYTES else filter(may_be_written_through, written_through(called, arguments))
        kept = (pointer for pointer in written if not _holds_a_literal(pointer))
        yield from (PointerStore(_hidden_argument(pointer), lines_of(node), is_an_argument=True) for pointer in kept)


def pointer_stores(code: EvaluatedCode) -> tuple[PointerStore, ...]:
    starts = list(accumulate((len(line) + 1 for line in code.text.encode("utf-8").split(b"\n")), initial=0))

    def lines_of(node: dict) -> range:
        return range(bisect_right(starts, source_offset(node)) - 1, bisect_right(starts, end_offset(node) - 1))

    return tuple(store for node in code.executed for store in _stores(node, lines_of))


def hidden_places(text: str, stores: Iterable[PointerStore], lost: Collection[LostStore], records: Collection[str]) -> Iterator[Wrap]:
    origins = origin_lines(text)
    in_the_library = any(store.is_in_the_library for store in lost)
    places = {(store.file, store.line) for store in lost if not store.is_in_the_library}
    for store in stores:
        spelled = {(origins[line].file, origins[line].line) for line in store.lines if origins[line] is not None}
        if not spelled.isdisjoint(places) or store.record in records or store.is_an_argument and in_the_library:
            yield store.hidden
