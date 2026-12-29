from __future__ import annotations

from collections.abc import Collection, Iterable, Iterator
from dataclasses import dataclass

from leanc.rules.array_check_functions import ENDS_IF
from leanc.rules.clang_nodes import ARRAY_DECAY, LOAD, STEPS, SUBSCRIPT, inner
from leanc.rules.clang_tree import COMPOUND_ASSIGNMENT, Wrap, children, end_offset, source_offset, without_casts, without_parentheses
from leanc.rules.constant_values import EvaluatedCode
from leanc.rules.inserted_checks import BEHIND_THE_OBJECT, INSERTED_PREFIX
from leanc.rules.member_arrays import ElementKinds, may_be_one_kind
from leanc.rules.pointer_bytes import pointee
from leanc.rules.pointer_sources import SUMS, is_a_pointer, variable_of
from leanc.rules.pointer_stores import is_an_assignment, pointers_with_their_holders

__all__ = ["IS_BEHIND", "STORED_AT", "StoredPlace", "StoredPlaces", "stored_places"]

STORED_AT, IS_BEHIND = f"{INSERTED_PREFIX}stored_at", f"{INSERTED_PREFIX}is_behind"
KEPT = f"({{ __auto_type {STORED_AT} = "
KEPT_NUMBER, KEPT_POINTER, KEPT_ELEMENT = f"{KEPT}(", f"{KEPT}&*(", f"(*{KEPT}&("
INTEGER_LITERAL = "IntegerLiteral"


@dataclass(frozen=True)
class StoredPlace:
    kinds: frozenset[str]
    record: str | None
    checked: Wrap

    def may_be_behind(self, member_arrays: Collection[str], moved: Collection[str]) -> bool:
        return self.record in moved or may_be_one_kind(self.kinds, member_arrays)


@dataclass(frozen=True)
class StoredPlaces:
    places: tuple[StoredPlace, ...] = ()
    moved: frozenset[str] = frozenset()

    def beside(self, member_arrays: Collection[str], moved: Collection[str]) -> Iterator[Wrap]:
        return (place.checked for place in self.places if place.may_be_behind(member_arrays, moved))


def _stops_behind_the_object(place: str) -> str:
    offset = f"(long)__CPROVER_POINTER_OFFSET({place})"
    is_behind = f"{offset} > 0 && {offset} >= (long)__CPROVER_OBJECT_SIZE({place})"
    return (
        f"void {ENDS_IF}(_Bool); _Bool {IS_BEHIND} = {is_behind}; "
        f'__CPROVER_assert(!{IS_BEHIND}, "{BEHIND_THE_OBJECT}"); {ENDS_IF}({IS_BEHIND}); '
    )


def _in_front_of(pointer: dict, name: str) -> Wrap:
    return Wrap(source_offset(pointer), end_offset(pointer), f"(({{ {_stops_behind_the_object(name)}}}), (", "))")


def _kept(node: dict, place: str, opening: str, closing: str = "") -> Wrap:
    return Wrap(source_offset(node), end_offset(node), opening, f"); {_stops_behind_the_object(place)}{STORED_AT}; }}){closing}")


def _name_of_a_variable(pointer: dict) -> str | None:
    plain = without_parentheses(pointer)
    is_a_variable = plain.get("castKind") == LOAD and variable_of(children(plain)[0]) is not None
    return without_parentheses(children(plain)[0])["referencedDecl"]["name"] if is_a_variable else None


def _checked(pointer: dict, holder: dict) -> Wrap:
    name = _name_of_a_variable(pointer)
    if holder["kind"] != SUBSCRIPT:
        return _kept(pointer, STORED_AT, KEPT_POINTER) if name is None else _in_front_of(pointer, name)
    [index] = (part for part in children(holder) if part is not pointer)
    return _kept(holder, STORED_AT, KEPT_ELEMENT, ")") if name is None else _kept(index, f"{name} + {STORED_AT}", KEPT_NUMBER)


def _moved_elements(code: Iterable[dict]) -> Iterator[str]:
    for node in code:
        is_moved = node["kind"] in (SUBSCRIPT, COMPOUND_ASSIGNMENT) or node.get("opcode") in SUMS | STEPS
        if is_moved and all(without_casts(part)["kind"] != INTEGER_LITERAL for part in inner(node)):
            yield from (pointee(part) for part in inner(node) if is_a_pointer(part) and part.get("castKind") != ARRAY_DECAY)


def _stored_places(code: EvaluatedCode, elements: ElementKinds) -> Iterator[StoredPlace]:
    for node in filter(is_an_assignment, code.executed):
        written = ((pointer, holder) for pointer, holder in pointers_with_their_holders(children(node)[0]) if is_a_pointer(pointer))
        for pointer, holder in written:
            element = pointee(pointer)
            record = element if elements.is_a_record(elements.written_out(element)) else None
            yield StoredPlace(elements.of(element), record, _checked(pointer, holder))


def stored_places(code: EvaluatedCode, elements: ElementKinds) -> StoredPlaces:
    return StoredPlaces(tuple(_stored_places(code, elements)), frozenset(_moved_elements(code.executed)))
