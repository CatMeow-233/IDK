from __future__ import annotations

from collections import defaultdict
from collections.abc import Collection, Iterable, Iterator
from dataclasses import dataclass
from functools import cached_property
from hashlib import sha256
from typing import NamedTuple

from leanc.rules.array_indexes import TextArrays
from leanc.rules.c_names import LIBC_NAMES
from leanc.rules.clang_nodes import ADDRESS_OF, ARRAY_DECAY, CALL, MEMBER, PARAMETER_DECL, REFERENCE, called_function, nodes
from leanc.rules.clang_tree import children, hides_a_named_type, spelled_type, without_parentheses
from leanc.rules.member_arrays import type_name
from leanc.rules.pointer_places import MAY_STEP_TO_THE_NEXT_MEMBER, is_a_place_in_memory, memory_behind, one_place, steps_within_memory
from leanc.rules.pointer_sources import NULL_POINTER, CastOfAPlace, PointerVariables, Source, sources, table_of
from leanc.rules.stored_pointers import comes_from_memory, holder_of

__all__ = [
    "ADDED_TO", "ARRAY", "BESIDE_A_LITERAL", "BYTES_OF_A_STRUCT", "CHECKED_CALL", "CHECKED_PLACE", "COPIED", "FROM_ELSEWHERE", "IN_FRONT_OF_MORE", "LAID_OVER",
    "NOT_A_STRUCT", "OF_ANY_KIND", "RESULT", "WITHOUT_A_CHECK",
    "Origins", "concerns", "copies_a_text_unseen", "every_slot", "flow", "followed_slots", "from_memory", "has_a_hidden_type", "has_an_open_array_in_front_of_more",
    "hidden_types", "holders_of", "is_an_open_array", "is_from_memory", "lengths_of_arrays", "longest_array", "number_of", "of_the_length", "open_array_of", "slot", "through_a_pointer", "uses_an_element_unseen",
]

ARRAY, CHECKED_PLACE, CHECKED_CALL, RESULT = "an array", "a checked place", "a checked call", "result"
BYTES_OF_A_STRUCT, ADDED_TO, LENGTHS = "a struct or a row as bytes", "a text that strcat() or strncat() reads", "the lengths of the arrays"
SEEN_AS_BYTES = "a longer place as bytes"
HIDDEN_TYPE = "a type that clang's tree does not show"
FROM_ELSEWHERE, LAID_OVER = "a pointer from elsewhere", "an array of a struct laid over another array"
COPIED, WITHOUT_A_CHECK = "a text that strcpy(), strncpy(), strcat() or strncat() copies", "a text of an assumption"
OPEN_ARRAY, IN_FRONT_OF_MORE, BESIDE_A_LITERAL = "the open array of ", "a struct in front of other data", "a place beside a compound literal"
NO_SLOTS = {
    ARRAY, CHECKED_PLACE, CHECKED_CALL, BYTES_OF_A_STRUCT, ADDED_TO, LENGTHS, FROM_ELSEWHERE, LAID_OVER, IN_FRONT_OF_MORE, COPIED, WITHOUT_A_CHECK,
    BESIDE_A_LITERAL, SEEN_AS_BYTES, HIDDEN_TYPE,
}
TO, AS_A_HOLDER, DIGITS_OF_A_NUMBER, BEGIN_OF_THE_LENGTHS = " -> ", " as a holder", 16, "["
ANYTHING, OF_ANY_KIND, NOT_A_STRUCT, IN_FRONT_OF_IT = "void", "0", "1", " + 1"


def slot(function: str, place: int | str) -> str:
    return f"{function}:{place}"


def number_of(place: str) -> str:
    return f"0x{sha256(place.encode('utf-8')).hexdigest()[:DIGITS_OF_A_NUMBER]}ul"


def _even_number_of(struct: str) -> str:
    return f"({number_of(struct)} << 1)"


def flow(origin: str, destination: str) -> str:
    return f"{origin}{TO}{destination}"


def from_memory(place: str) -> str:
    return f"{place} from memory"


def open_array_of(struct: str) -> str:
    return f"{OPEN_ARRAY}{struct}"


def is_an_open_array(place: str) -> bool:
    return place.startswith(OPEN_ARRAY)


def of_the_length(length: int) -> str:
    return flow(f"{length}", LENGTHS)


def through_a_pointer(function: str) -> str:
    return slot(function, f"{RESULT} through a function pointer")


def lengths_of_arrays(root: dict, texts: TextArrays) -> Iterator[str]:
    arrays = (without_parentheses(children(node)[0]) for node in nodes(root) if ARRAY_DECAY == node.get("castKind") or ADDRESS_OF == node.get("opcode"))
    return map(of_the_length, filter(None, map(texts.bytes_of_an_array, filter(texts.arrays.ends_inside_its_object, arrays))))


def _reached(steps: Iterable[tuple[str, str]], *starts: str) -> set[str]:
    behind: defaultdict[str, set[str]] = defaultdict(set)
    for origin, destination in steps:
        behind[origin].add(destination)
    reached, pending = set(starts), list(starts)
    while pending:
        new = behind[pending.pop()] - reached
        reached |= new
        pending += new
    return reached


def _backwards(steps: Iterable[tuple[str, str]]) -> list[tuple[str, str]]:
    return [(destination, origin) for origin, destination in steps]


def _steps(flows: Collection[str], *, only_values: bool = False) -> list[tuple[str, str]]:
    steps = [(origin, destination) for origin, _, destination in (step.partition(TO) for step in flows)]
    return [(origin.removesuffix(AS_A_HOLDER), destination) for origin, destination in steps if not (only_values and origin.endswith(AS_A_HOLDER))]


def _within_memory(steps: list[tuple[str, str]], reader: str = ADDED_TO) -> list[tuple[str, str]]:
    is_read = any(map(is_a_place_in_memory, _reached(_backwards(steps), reader)))
    may_step = any(destination == MAY_STEP_TO_THE_NEXT_MEMBER for _, destination in steps)
    return one_place(steps) if is_read and may_step else steps_within_memory(steps)


def followed_slots(flows: Collection[str]) -> frozenset[str]:
    steps, values = _steps(flows), _steps(flows, only_values=True)
    values += steps_within_memory(steps)
    steps += _within_memory(steps)
    outside_memory = [step for step in steps if not is_a_place_in_memory(step[0])]
    to_a_call = _reached(_backwards(steps), CHECKED_CALL)
    from_an_array = _reached(outside_memory, ARRAY)
    followed = from_an_array & (_reached(_backwards(outside_memory), CHECKED_PLACE, CHECKED_CALL) | to_a_call)
    lost = _reached(steps, *filter(is_a_place_in_memory, followed)) & to_a_call - NO_SLOTS
    found = followed.union(place if is_a_place_in_memory(place) else from_memory(place) for place in lost) - NO_SLOTS
    doubtful = {BYTES_OF_A_STRUCT, *(place for origin, place in values if origin == IN_FRONT_OF_MORE)}
    found |= doubtful & _reached(_backwards(values), ADDED_TO)
    found |= {LAID_OVER for place in _reached(_backwards(steps), ADDED_TO) if place == LAID_OVER or (lost and is_a_place_in_memory(place))}
    longest = max((int(length) for length, destination in steps if destination == LENGTHS), default=0)
    return frozenset(found | ({of_the_length(longest)} if lost and longest else set()))


def _reaches_an_array_unseen(flows: Collection[str], user: str, *more: str) -> bool:
    steps = _steps(flows)
    steps += _within_memory(steps, user)
    unseen = {*more, LAID_OVER, WITHOUT_A_CHECK, *(place for origin, place in steps if origin == IN_FRONT_OF_MORE)}
    unseen.update(filter(is_a_place_in_memory, _reached(steps, ARRAY)))
    return not unseen.isdisjoint(_reached(_backwards(steps), user))


def copies_a_text_unseen(flows: Collection[str]) -> bool:
    return _reaches_an_array_unseen(flows, COPIED, BYTES_OF_A_STRUCT)


def uses_an_element_unseen(flows: Collection[str]) -> bool:
    return _reaches_an_array_unseen(flows, CHECKED_PLACE, SEEN_AS_BYTES) or _reaches_an_array_unseen(flows, BESIDE_A_LITERAL, SEEN_AS_BYTES, ARRAY)


def has_an_open_array_in_front_of_more(flows: Collection[str]) -> bool:
    return any(origin == IN_FRONT_OF_MORE for origin, _ in _steps(flows))


def hidden_types(root: dict, code: str) -> frozenset[str]:
    return frozenset({flow(HIDDEN_TYPE, HIDDEN_TYPE)} if hides_a_named_type(root, code) else ())


def has_a_hidden_type(flows: Collection[str]) -> bool:
    return any(origin == HIDDEN_TYPE for origin, _ in _steps(flows))


def every_slot(flows: Collection[str]) -> frozenset[str]:
    steps = _steps(flows)
    to_a_call = _reached(_backwards([*steps, *_within_memory(steps)]), CHECKED_CALL) - NO_SLOTS
    places = {place for step in steps for place in step if not is_an_open_array(place)} - NO_SLOTS
    return frozenset(places.union(map(from_memory, to_a_call)))


def longest_array(followed: Collection[str]) -> int:
    return max((int(length) for length, destination in _steps(followed) if destination == LENGTHS), default=0)


def is_from_memory(place: str, followed: Collection[str]) -> bool:
    return (place if is_a_place_in_memory(place) else from_memory(place)) in followed


def concerns(flows: Collection[str], followed: Collection[str]) -> bool:
    places = {place for step in _steps(flows) for place in step}
    has_more_to_read = LENGTHS in places and longest_array(followed) > 0
    return has_more_to_read or not places.union(map(from_memory, places)).isdisjoint(followed)


class _Reached(NamedTuple):
    places: frozenset[str] = frozenset()
    with_tables: frozenset[str] = frozenset()
    holders: frozenset[str] = frozenset()
    passes_a_struct: bool = False
    may_be_a_row: bool = False
    is_foreign: bool = False


@dataclass(frozen=True)
class Origins:
    function: dict
    pointers: PointerVariables
    texts: TextArrays

    @cached_property
    def declared(self) -> list[dict]:
        return [node for node in children(self.function) if node["kind"] == PARAMETER_DECL]

    @cached_property
    def parameters(self) -> dict[str, int]:
        return {node["id"]: at for at, node in enumerate(self.declared)}

    def parameter(self, at: int) -> str:
        return slot(self.function["name"], at)

    @property
    def result(self) -> str:
        return slot(self.function["name"], RESULT)

    def names_an_array(self, source: Source) -> bool:
        return source.array is not None and self.texts.arrays.ends_inside_its_object(source.array)

    def struct_around(self, source: Source) -> str | None:
        if source.array is None or source.array["kind"] != MEMBER:
            return None
        [struct] = children(source.array)
        return type_name(self.texts.pointed_to(struct) if source.array.get("isArrow") else self.texts.elements.written_out(spelled_type(struct["type"])))

    def struct_of_an_open_array(self, source: Source) -> str | None:
        return None if self.names_an_array(source) else self.struct_around(source)

    def is_the_first_member(self, source: Source) -> bool:
        return source.array is not None and source.array.get("referencedMemberDecl") in self.texts.arrays.first_members

    def gives_its_own_struct(self, source: Source, cast: CastOfAPlace) -> bool:
        return self.is_the_first_member(source) and not cast.is_moved and self.struct_around(source) == type_name(self.texts.pointed_to(cast.node))

    def may_be_a_struct(self, pointed_to: str) -> bool:
        return self.texts.elements.is_a_record(pointed_to) or self.texts.elements.is_unknown(pointed_to)

    def gives_a_struct(self, cast: CastOfAPlace) -> bool:
        return self.may_be_a_struct(self.texts.pointed_to(cast.node))

    def may_give_bytes(self, cast: CastOfAPlace) -> bool:
        return self.points_to_bytes(cast.node) or self.texts.elements.is_unknown(self.texts.pointed_to(cast.node))

    def comes_from_memory(self, source: Source) -> bool:
        return comes_from_memory(source, self.pointers.blocks)

    def kind(self, pointer: dict) -> str:
        pointed_to = self.texts.pointed_to(pointer).partition(BEGIN_OF_THE_LENGTHS)[0].strip()
        if self.texts.elements.is_a_record(pointed_to):
            return _even_number_of(type_name(pointed_to))
        return OF_ANY_KIND if pointed_to == ANYTHING or self.texts.elements.is_unknown(pointed_to) else NOT_A_STRUCT

    def one_kind_of(self, read: Iterable[Source]) -> str:
        read_as = (next((cast.node for cast in source.casts if self.gives_a_struct(cast)), source.node) for source in read)
        kinds = set(map(self.kind, read_as))
        return kinds.pop() if len(kinds) == 1 else OF_ANY_KIND

    def points_to_bytes(self, pointer: dict) -> bool:
        pointed_to = self.texts.pointed_to(pointer)
        return pointed_to == ANYTHING or (BEGIN_OF_THE_LENGTHS not in pointed_to and self.texts.known_bytes_of(pointed_to) == 1)

    def is_a_struct_as_bytes(self, source: Source) -> bool:
        node, pointed_to = source.node, self.texts.pointed_to(source.node)
        place = without_parentheses(children(node)[0]) if node.get("opcode") == ADDRESS_OF else None
        if self.points_to_bytes(node):
            return place is not None and place["kind"] == MEMBER and not self.texts.arrays.may_be_flexible(place)
        if node.get("castKind") == NULL_POINTER or not any(map(self.may_give_bytes, source.casts)):
            return False
        is_a_struct_or_a_table = BEGIN_OF_THE_LENGTHS in pointed_to or self.may_be_a_struct(pointed_to)
        is_one_array = pointed_to.count(BEGIN_OF_THE_LENGTHS) == 1 and self.texts.known_bytes_of(pointed_to) is not None
        is_a_whole_variable = place is not None and place["kind"] == REFERENCE
        return not (place is not None and is_one_array) if is_a_struct_or_a_table else source.array is None and not is_a_whole_variable

    def kind_of_the_array(self, source: Source) -> str:
        reached, kind = self.behind(source, self.variables), self.one_kind_of([source])
        if reached.passes_a_struct:
            return NOT_A_STRUCT if reached.is_foreign or kind in (OF_ANY_KIND, NOT_A_STRUCT) else f"{kind}{IN_FRONT_OF_IT}"
        if kind == NOT_A_STRUCT and self.is_the_first_member(source):
            return f"{_even_number_of(self.struct_around(source))}{IN_FRONT_OF_IT}"
        return kind

    def of_a_call(self, node: dict) -> str | None:
        name = called_function(node) if node["kind"] == CALL else None
        return None if name is None or name in LIBC_NAMES else slot(name, RESULT)

    @cached_property
    def variables(self) -> dict[str, _Reached]:
        assigned = {name: [source for value in self.pointers.values[name] for source in sources(value)] for name in self.pointers.blocks}
        readers: defaultdict[str | None, set[str]] = defaultdict(set)
        for name, read in assigned.items():
            for source in read:
                for one in _read_with(source):
                    readers[one.variable].add(name)
        given = {name: frozenset({self.parameter(self.parameters[name])} if name in self.parameters else ()) for name in assigned}
        reached = {name: _Reached(places, places, may_be_a_row=bool(places)) for name, places in given.items()}
        pending = dict.fromkeys(assigned)
        while pending:
            name, _ = pending.popitem()
            found = _joined([reached[name], *(self.behind(source, reached) for source in assigned[name])])
            if found != reached[name]:
                reached[name] = found
                pending |= dict.fromkeys(readers[name])
        return reached

    def behind(self, source: Source, variables: dict[str, _Reached]) -> _Reached:
        result = self.of_a_call(source.node)
        named = frozenset({memory_behind(source.node)} if self.comes_from_memory(source) else {result} - {None})
        if self.names_an_array(source):
            named = frozenset({ARRAY})
        holders = [self.behind(holder, variables) for holder in holders_of(source)]
        if self.names_an_array(source) and any(holder.passes_a_struct for holder in holders):
            named |= {LAID_OVER}
        if self.is_a_struct_as_bytes(source):
            named |= {BYTES_OF_A_STRUCT} if self.points_to_bytes(source.node) else {BYTES_OF_A_STRUCT, SEEN_AS_BYTES}
        if (struct := self.struct_of_an_open_array(source)) is not None:
            named |= {open_array_of(struct)}
        tables = [self.behind(table, variables).with_tables for table in (table_of(source.array) if source.is_a_row else ())]
        held_by = frozenset().union(*(reached.with_tables | reached.holders for reached in holders)) - {ARRAY, BYTES_OF_A_STRUCT, SEEN_AS_BYTES, LAID_OVER}
        reached = _Reached(named, named.union(*tables), held_by, may_be_a_row=source.is_a_row or result is not None)
        reached = _joined([reached, variables.get(source.variable, _Reached())])
        is_known = any(not (is_a_place_in_memory(place) or is_an_open_array(place)) for place in reached.with_tables - {BYTES_OF_A_STRUCT, SEEN_AS_BYTES})
        casts = [cast for cast in source.casts if is_known and self.may_be_a_struct(self.texts.type_of_a_text(cast.node))]
        is_foreign = not all(self.gives_its_own_struct(source, cast) for cast in casts)
        return reached._replace(passes_a_struct=reached.passes_a_struct or bool(casts), is_foreign=reached.is_foreign or is_foreign)

    def places(self, read: Iterable[Source]) -> frozenset[str]:
        return _joined(self.behind(source, self.variables) for source in read).places

    def kept_at(self, read: Iterable[Source], places: Iterable[str]) -> Iterator[str]:
        read = list(read)
        for place in places:
            yield from (flow(FROM_ELSEWHERE, place), *self.flows(read, place))

    def flows(self, read: Iterable[Source], destination: str) -> Iterator[str]:
        reached = _joined(self.behind(source, self.variables) for source in read)
        yield from (flow(origin, destination) for origin in reached.places - {destination})
        yield from (flow(f"{origin}{AS_A_HOLDER}", destination) for origin in (reached.with_tables | reached.holders) - reached.places)

    def may_hold_a_row(self, read: Iterable[Source]) -> bool:
        return _joined(self.behind(source, self.variables) for source in read).may_be_a_row

    def handed_on(self, pointer: dict) -> list[Source]:
        return [source for source in sources(pointer) if not self.passes_a_struct(source)]

    def passes_a_struct(self, source: Source) -> bool:
        return self.behind(source, self.variables).passes_a_struct


def holders_of(source: Source) -> list[Source]:
    holder = None if source.array is None else holder_of(source.array)
    return [] if holder is None else list(sources(holder))


def _read_with(source: Source) -> Iterator[Source]:
    yield from (source, *(table_of(source.array) if source.is_a_row else ()))
    for holder in holders_of(source):
        yield from _read_with(holder)


def _joined(reached: Iterable[_Reached]) -> _Reached:
    *places, passes_a_struct, may_be_a_row, is_foreign = zip(_Reached(), *reached)
    return _Reached(*(frozenset().union(*parts) for parts in places), any(passes_a_struct), any(may_be_a_row), any(is_foreign))
