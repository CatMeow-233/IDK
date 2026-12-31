from __future__ import annotations

import re
from collections import Counter, defaultdict
from collections.abc import Iterable, Iterator, Sequence
from dataclasses import dataclass
from itertools import chain, cycle, islice
from math import lcm, prod

from leanc.lang.clang_ast import KIND_KEY, NAME_KEY
from leanc.rules.clang_nodes import (
    ADDRESS_OF, ARRAY_DECAY, BINARY_OPERATOR, CALL, CASTS, LOAD, MEMBER, PARENTHESES, REFERENCE, SUBSCRIPT, Unit,
    called_function, inner, parts_of_the_object, variables,
)
from leanc.rules.clang_tree import CODE_IN_A_TYPE, FIELD_DECL, RECORD_DECL, TYPEDEF_DECL, children, nodes, spelled_type, with_shown_code
from leanc.rules.library_models import MOVING_ALLOCATOR, OWN_ALLOCATORS
from leanc.rules.pointer_checks import VECTOR_LENGTH, is_a_computed_address, points_to_an_object, points_to_data
from leanc.rules.typeof_types import is_a_typeof, names_of_types

__all__ = [
    "COMPARISON", "COPIERS", "UNION", "WRITERS", "CopiedPointers", "Layouts", "are_bytes", "copied_pointers", "fields_of",
    "holds_a_pointer", "library_name", "names_of_other_types", "pointee", "pointer_before", "pointers_in", "record_name", "records_by_name", "spelled_name", "start_of", "written_type",
]

POINTER, SEVERAL, VOID, FUNCTION_END, UNION = "*", "?", "void", ")", "union"
COMPILER_PREFIX = "__builtin_"
OFFSETS, MOVES = frozenset({"+", "-"}), frozenset({"+", "-", "+=", "-=", "++", "--"})
READS_NO_MORE_THAN_THE_ADDRESS = frozenset({"==", "!=", "<", ">", "<=", ">=", "-", "&&", "||", "!"})
CASTS_TO_A_NUMBER = frozenset({"PointerToBoolean", "PointerToIntegral", "ToVoid"})
STATEMENT_END, RETURN = "Stmt", "ReturnStmt"
COPIERS = frozenset({"memcpy", "memmove"})
WRITERS = COPIERS | {"memset", "bzero"}
RETURNS_ITS_ARGUMENT = WRITERS | {MOVING_ALLOCATOR}
COMPARISON, BYTE = "memcmp", "unsigned char"
SEEN_AS = "a pointer that the program also reads or makes as `{name}`"
IN_FRONT_OF_A_POINTER = " (declare the pointer members of that union in front of it)"
FLOATING = frozenset({"float", "double", "long double"})
COPIED_SOMEWHERE = "a pointer in `{name}` that memcpy() or memmove() writes to a place that CBMC knows only as one of several (assign it instead: `*to = *from;`)"
MOST_LEAVES = 256
SIZEOF, DECLARED_BEFORE, QUALIFIED_TYPE, ENUM = "sizeof", "previousDecl", "qualType", "enum "
_TAG_RE, _RECORD_RE = re.compile(r"\b(?:struct|union|enum)\b\s*"), re.compile(r"\b(?:struct|union)\b")
_UNNAMED_RE = re.compile(r"\((?:unnamed|anonymous) [^()]*\)")
_LENGTH_RE, _POINTER_DECLARATOR_RE = re.compile(r"\[(\d+)\]"), re.compile(r"\((\**)\*((?:\[\d*\])*)\)")
_BYTE_RE = re.compile(r"(?:(?:un)?signed )?char|_Bool")
_VARIABLE_LENGTH_RE = re.compile(r"\[(?!\d+\])")
_WHOLE_RE = re.compile(r"\*|(?:(?:un)?signed )?(?:long|long long|__int128)|(?:long )?double")

Leaves = tuple[str, ...]


@dataclass(frozen=True)
class CopiedPointers:
    names: tuple[str, ...] = ()
    in_bytes: bool = False
    in_parts: bool = False
    somewhere: tuple[str, ...] = ()
    in_front_of_a_pointer: frozenset[str] = frozenset()

    @property
    def exist(self) -> bool:
        return bool(self.names or self.somewhere)

    def listed(self) -> list[str]:
        seen = [(name, SEEN_AS + IN_FRONT_OF_A_POINTER * (name in self.in_front_of_a_pointer)) for name in self.names]
        shown = [*seen, *((name, COPIED_SOMEWHERE) for name in self.somewhere)]
        return [text.format(name=with_shown_code(name)) for name, text in shown]


def fields_of(record: dict) -> list[dict]:
    return [part for part in inner(record) if part[KIND_KEY] == FIELD_DECL]


def record_name(spelled: str) -> str:
    return _TAG_RE.sub("", spelled.partition("[")[0].partition(POINTER)[0]).strip()


def _named_records(siblings: Sequence[dict]) -> Iterator[tuple[str, dict]]:
    for record, following in zip(siblings, [*siblings[1:], {}]):
        if record[KIND_KEY] == RECORD_DECL and fields_of(record):
            yield record.get(NAME_KEY) or record_name(spelled_type(following.get("type"))), record


def records_by_name(units: Iterable[list[dict]]) -> dict[str, list[dict]]:
    records: dict[str, list[dict]] = {}
    for declarations in units:
        for siblings in chain([declarations], map(children, chain.from_iterable(map(nodes, declarations)))):
            for name, record in _named_records(siblings):
                records.setdefault(name, []).append(record)
    return records


def spelled_name(declaration: dict) -> str:
    return f"{declaration['tagUsed']} {declaration[NAME_KEY]}" if declaration[KIND_KEY] == RECORD_DECL else declaration[NAME_KEY]


def written_type(declaration: dict) -> str:
    return spelled_type({QUALIFIED_TYPE: declaration.get("type", {}).get(QUALIFIED_TYPE)})


def names_of_other_types(declarations: list[dict]) -> dict[str, dict]:
    listed = Counter(spelled_name(record) if NAME_KEY in record else name for name, records in records_by_name([declarations]).items() for record in records)
    meanings: defaultdict[str, dict[str, dict]] = defaultdict(dict)
    for node in chain.from_iterable(map(nodes, declarations)):
        if node[KIND_KEY] in (RECORD_DECL, TYPEDEF_DECL) and NAME_KEY in node and DECLARED_BEFORE not in node:
            name, meant = spelled_name(node), spelled_type(node.get("type"))
            own = written_type(node) if written_type(node).startswith(ENUM) else node["id"]
            meanings[name][own if meant in ("", name) else meant] = node
    shared = {name: found for name, found in meanings.items() if len(found) > max(listed[name], 1)}
    return {name: [*found.values()][-1] for name, found in shared.items() if listed[name] or f"{ENUM}{name}" in found}


def pointers_in(spelled: str) -> int:
    declarator = _POINTER_DECLARATOR_RE.search(spelled)
    return prod(map(int, _LENGTH_RE.findall(declarator[2] if declarator else spelled[spelled.rindex(POINTER) :])))


def _repeated(leaves: Leaves, times: int) -> Leaves:
    return leaves * times if len(leaves) * times <= MOST_LEAVES else tuple(f"{leaf}[{times}]" for leaf in leaves)


def holds_a_pointer(leaves: Leaves) -> bool:
    return any(POINTER in leaf for leaf in leaves)


def are_bytes(leaves: Leaves) -> bool:
    return all(_BYTE_RE.fullmatch(leaf) for leaf in leaves)


def _unlike(first: Leaves, second: Leaves) -> list[str]:
    both = islice(zip(cycle(first), cycle(second)), min(lcm(len(first), len(second)), MOST_LEAVES**2)) if first and second else ()
    return [leaf for pair in both if pair[0] != pair[1] and holds_a_pointer(pair) for leaf in pair if not leaf.startswith(POINTER)]


def _parts_of_a_pointer(leaves: Iterable[str]) -> set[str]:
    parts = {_LENGTH_RE.sub("", part) for leaf in leaves for part in leaf.removeprefix(SEVERAL).split("|")}
    return {part for part in parts if _WHOLE_RE.fullmatch(part) is None}


class Layouts:
    def __init__(self, units: Sequence[Unit]) -> None:
        self.typedefs = names_of_types({KIND_KEY: "", "inner": [declaration for unit in units for declaration in unit.declarations]})
        self.records = records_by_name(unit.declarations for unit in units)
        self.in_a_row: set[str] = set()
        written = [node for unit in units for node in unit.nodes()]
        for node in written:
            moved = inner(node) if node[KIND_KEY] == SUBSCRIPT or node.get("opcode") in MOVES else ()
            pointers = [spelled_type(part.get("type")) for part in moved]
            self.in_a_row |= {record_name(spelled) for spelled in pointers if spelled.count(POINTER) == 1}
            self.in_a_row |= {record_name(spelled) for spelled in [spelled_type(node.get("type"))] if "[" in spelled and POINTER not in spelled}
        self.known: dict[str, Leaves] = {}

    def of(self, spelled: str) -> Leaves:
        if spelled not in self.known:
            self.known[spelled] = (spelled,)
            self.known[spelled] = self._read(spelled)
        return self.known[spelled]

    def _read(self, spelled: str) -> Leaves:
        spelled = spelled.replace(VECTOR_LENGTH, "")
        is_a_function = spelled.endswith(FUNCTION_END) and not is_a_typeof(spelled) and _UNNAMED_RE.search(spelled) is None
        if POINTER in spelled and (not is_a_function or _POINTER_DECLARATOR_RE.search(spelled)):
            return _repeated((POINTER,), pointers_in(spelled))
        if spelled == VOID or is_a_function:
            return ()
        element, bracket, lengths = spelled.partition("[")
        name = _TAG_RE.sub("", element).strip()
        meanings = {self.of(named) for named in self.typedefs.get(name, ()) if named not in (spelled, element.strip())}
        meanings |= {self._of_a_record(record) for record in self.records.get(name, ())}
        if len(meanings) > 1 and any(map(holds_a_pointer, meanings)):
            return (SEVERAL + "|".join(chain.from_iterable(sorted(meanings))),)
        opaque = f"{POINTER}{name}" if _RECORD_RE.search(element) or CODE_IN_A_TYPE in name else name
        leaves = tuple(chain.from_iterable(sorted(meanings))) or (opaque,)
        if holds_a_pointer(leaves):
            return _repeated(leaves, prod(map(int, _LENGTH_RE.findall(bracket + lengths))))
        return tuple(f"{leaf}{bracket}{lengths}" for leaf in leaves)

    def _of_a_record(self, record: dict) -> Leaves:
        fields = [self.of(spelled_type(field["type"])) for field in fields_of(record)]
        if record.get("tagUsed") == UNION and len(set(fields)) > 1:
            return ("|".join(chain.from_iterable(fields)),)
        return fields[0] if record.get("tagUsed") == UNION else tuple(chain.from_iterable(fields))

    def record_names(self, spelled: str) -> set[str]:
        name = record_name(spelled)
        return {name, *map(record_name, self.typedefs.get(name, ()))}

    def name_one_record(self, first: str, second: str) -> bool:
        is_one = not self.record_names(first).isdisjoint(self.record_names(second))
        return is_one or self.is_the_start(first, second) or self.is_the_start(second, first)

    def is_the_start(self, start: str, whole: str) -> bool:
        name = record_name(start)
        part = whole if POINTER not in start and "[" not in start and name in self.records and name not in self.in_a_row else None
        while part is not None and part != start:
            records = self.records.get(record_name(part), []) if "[" not in part and POINTER not in part else []
            part = next((spelled_type(fields_of(record)[0]["type"]) for record in records), None)
        return part is not None


def pointee(pointer: dict) -> str:
    spelled = spelled_type(pointer["type"])
    declarator = _POINTER_DECLARATOR_RE.search(spelled)
    if declarator is None:
        return spelled[: spelled.rindex(POINTER)].strip()
    left = f"({declarator[1]})" if declarator[1] else ""
    return f"{spelled[: declarator.start()]}{left}{spelled[declarator.end() :]}"


def library_name(call: dict) -> str:
    return (called_function(call) or "").removeprefix(COMPILER_PREFIX)


def pointer_before(pointer: dict) -> dict | None:
    if pointer["kind"] == CALL:
        return next(iter(inner(pointer)[1:]), None) if library_name(pointer) in RETURNS_ITS_ARGUMENT else None
    is_a_cast = pointer["kind"] in (PARENTHESES, *CASTS) and pointer.get("castKind") not in (LOAD, ARRAY_DECAY)
    is_moved = pointer["kind"] == BINARY_OPERATOR and pointer["opcode"] in OFFSETS
    return next(filter(points_to_data, inner(pointer)), None) if is_a_cast or is_moved else None


def start_of(pointer: dict) -> dict:
    while (before := pointer_before(pointer)) is not None:
        pointer = before
    return pointer


def _keeps_no_pointer(user: dict, pointer: dict) -> bool:
    is_a_number = user.get("opcode") in READS_NO_MORE_THAN_THE_ADDRESS or user.get("castKind") in CASTS_TO_A_NUMBER
    is_a_result_nobody_uses = pointer["kind"] == CALL and user["kind"].endswith(STATEMENT_END) and user["kind"] != RETURN
    return is_a_number or is_a_result_nobody_uses


def _fills_a_variable(target: dict, length: dict) -> bool:
    while target["kind"] in (PARENTHESES, *CASTS) and target.get("castKind") not in (LOAD, ARRAY_DECAY):
        [target] = inner(target)
    is_an_address = target.get("opcode") == ADDRESS_OF or target.get("castKind") == ARRAY_DECAY
    [place] = inner(target) if is_an_address else [target]
    while length["kind"] in (PARENTHESES, *CASTS):
        [length] = inner(length)
    measured = children(length) if length.get("name") == SIZEOF else []
    is_a_type = not measured and place["kind"] == REFERENCE
    size, spelled = spelled_type(length.get("argType") if is_a_type else next(iter(measured), {}).get("type")), spelled_type(place["type"])
    is_named = is_an_address and bool(variables(place)) and all(part["kind"] != SUBSCRIPT for part in parts_of_the_object(place))
    return is_named and size == spelled and _VARIABLE_LENGTH_RE.search(spelled) is None


class _Views:
    def __init__(self, units: Sequence[Unit]) -> None:
        self.layouts = Layouts(units)
        self.functions = {None, *(name for unit in units for name in unit.functions)}
        self.names: set[str] = set()
        self.parts: set[str] = set()
        self.behind_void: dict[bool, set[str]] = {True: set(), False: set()}
        self.copied_somewhere: set[str] = set()
        self.in_front_of_a_pointer: set[str] = set()

    def add(self, name: str, leaves: Iterable[str]) -> None:
        self.names.add(name)
        self.parts |= _parts_of_a_pointer(leaves)

    def compare(self, first: str, second: str) -> None:
        leaves = {name: self.layouts.of(name) for name in (first, second)}
        shorter, longer = sorted((first, second), key=lambda name: len(leaves[name]))
        unlike = _unlike(leaves[first], leaves[second])
        if unlike and not self.layouts.is_the_start(shorter, longer):
            self.add(min(first, second, key=lambda name: set(unlike).isdisjoint(leaves[name])), unlike)
        for name in filter(leaves.get, leaves):
            if leaves[name][0].startswith(SEVERAL):
                self.add(name, leaves[name])
            if not leaves[shorter]:
                self.behind_void[holds_a_pointer(leaves[name])].add(name)

    def _is_only_read(self, user: dict, pointer: dict) -> bool:
        is_given_to_the_library = user["kind"] == CALL and called_function(user) not in self.functions
        return _keeps_no_pointer(user, pointer) or (is_given_to_the_library and pointee(pointer) == VOID)

    def _look_at_the_memory_of(self, call: dict) -> None:
        name = library_name(call)
        if name in WRITERS or name == COMPARISON:
            places = [pointee(start_of(argument)) for argument in inner(call)[1:3] if points_to_an_object(argument)]
            if name in WRITERS and VOID in places:
                self.parts.add(BYTE)
            for place in places[1:] if name in COPIERS else ():
                self.compare(places[0], place)
            for place in places if name == COMPARISON else ():
                self.compare(place, BYTE)
            if name in COPIERS and not _fills_a_variable(*inner(call)[1::2]):
                self.copied_somewhere |= set(places)

    def look_at(self, user: dict) -> None:
        if user["kind"] == CALL:
            self._look_at_the_memory_of(user)
        if is_a_computed_address(user):
            number = spelled_type(inner(user)[0]["type"])
            self.add(number, self.layouts.of(number))
        before = pointer_before(user) if points_to_data(user) else None
        for pointer in filter(points_to_an_object, inner(user)):
            start = start_of(pointer)
            is_new = start["kind"] == CALL and library_name(start) in OWN_ALLOCATORS
            if pointer is not before and start is not pointer and not is_new and not self._is_only_read(user, pointer):
                self.compare(pointee(start), pointee(pointer))

    def seen(self) -> CopiedPointers:
        for name in self.behind_void[False] if self.behind_void[True] else ():
            self.add(name, self.layouts.of(name))
        parts = self.parts if self.names or self.behind_void[True] else ()
        are_bytes = {part: _BYTE_RE.fullmatch(part) is not None for part in parts}
        somewhere = self.copied_somewhere | (self.behind_void[True] if VOID in self.copied_somewhere else set())
        whole = sorted(name for name in somewhere if holds_a_pointer(self.layouts.of(name)))
        return CopiedPointers(tuple(sorted(self.names)), any(are_bytes.values()), not all(are_bytes.values()), tuple(whole), frozenset(self.in_front_of_a_pointer))


def _members_beside_a_pointer(layouts: Layouts) -> Iterator[tuple[str, list[str]]]:
    for record in chain.from_iterable(layouts.records.values()):
        if record.get("tagUsed") == UNION:
            leaves = {field["id"]: layouts.of(spelled_type(field["type"])) for field in fields_of(record)}
            pointers = [found for found in leaves.values() if holds_a_pointer(found)]
            yield from ((member, [leaf for pointer in pointers for leaf in _unlike(found, pointer)]) for member, found in leaves.items())


def _numbers_in_front_of_a_pointer(layouts: Layouts) -> Iterator[str]:
    for record in chain.from_iterable(layouts.records.values()):
        fields = [(field["id"], layouts.of(spelled_type(field["type"]))) for field in fields_of(record) if record.get("tagUsed") == UNION]
        pointers = [place for place, (_, leaves) in enumerate(fields) if holds_a_pointer(leaves)]
        yield from (member for member, leaves in fields[: max(pointers, default=0)] if FLOATING.issuperset(leaves))


def _uses_a_copier_as_a_value(written: list[dict]) -> bool:
    named = [node["referencedDecl"].get(NAME_KEY, "") for node in written if node["kind"] == REFERENCE]
    calls = [library_name(node) for node in written if node["kind"] == CALL]
    return sum(name.removeprefix(COMPILER_PREFIX) in COPIERS for name in named) > sum(name in COPIERS for name in calls)


def copied_pointers(units: Sequence[Unit]) -> CopiedPointers:
    views, written = _Views(units), [node for unit in units for node in unit.nodes()]
    views.copied_somewhere |= {VOID} if _uses_a_copier_as_a_value(written) else set()
    members = {member: unlike for member, unlike in _members_beside_a_pointer(views.layouts) if unlike}
    in_front = set(_numbers_in_front_of_a_pointer(views.layouts))
    for node in written:
        views.look_at(node)
        if node["kind"] == MEMBER and node.get("referencedMemberDecl") in members:
            views.add(spelled_type(node["type"]), members[node["referencedMemberDecl"]])
            views.in_front_of_a_pointer |= {spelled_type(node["type"])} if node["referencedMemberDecl"] in in_front else set()
    return views.seen()
