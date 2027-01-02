from __future__ import annotations

import re
from collections import defaultdict
from collections.abc import Iterable, Iterator, Set
from typing import NamedTuple

from leanc.lang.clang_ast import FUNCTION_BODY_KIND, RECORD_DECL, ROOT_KIND
from leanc.rules.c_names import C23_STRING_TO_NUMBER_FUNCTIONS, STRING_TO_NUMBER_FUNCTIONS
from leanc.rules.clang_nodes import (
    ADDRESS_OF, CALL, REFERENCE, STEPS, UNEVALUATED, Unit, called_function, parts_of_the_object, taken_addresses, type_text,
)
from leanc.rules.clang_tree import (
    BIT_FIELD_MARK, BOOL, CASTS, FIELD_DECL, INITIALISER_LIST, INTEGERS, MEMBER, PARENTHESES, POINTER_CAST, children, nodes, spelled_type,
    typedefs_of, without_casts, without_parentheses,
)
from leanc.rules.writable_literals import VECTOR_LENGTH

__all__ = ["ByteFlows", "Types", "byte_flows", "bytes_reach_a_truth_value", "members_of_unions", "numbers_show_other_bytes"]

UNION, RECORD_TYPE = "union", "RecordType"
VOID, TYPE_OF, WITHOUT_A_NAME, ANOTHER_TYPE, FUNCTION = "void", "typeof", "", "another type", "function"
POINTER, INTO = "*", " > "
QUALIFIED = "NoOp"
ZERO, ONLY_ZERO_OR_ONE = "0", frozenset({"0", "1"})
COPIES = frozenset({"memcpy", "memmove", "__builtin_memcpy", "__builtin_memmove"})
SETTERS = frozenset({"memset", "__builtin_memset"})
ARGUMENTS_OF_A_WRITER = 3
RELEASE, REALLOCATION = "free", "realloc"
ALLOCATIONS = frozenset({"malloc", "calloc", "aligned_alloc", "alloca", "__builtin_alloca"})
RETURN_THEIR_ARGUMENT = COPIES | SETTERS | {REALLOCATION}
POINTERS_ONLY_THE_LIBRARY_USES = dict.fromkeys(COPIES, 2) | dict.fromkeys(SETTERS, 1) | {RELEASE: 1, REALLOCATION: 1, "bzero": 1, "memcmp": 2}
DROP_THE_CONST = {"strchr", "strrchr"} | STRING_TO_NUMBER_FUNCTIONS | C23_STRING_TO_NUMBER_FUNCTIONS
MOVES = STEPS | {"+", "-", "+=", "-="}
CONST, ASSIGNMENT, ARRAY = "const", "=", "]"
BYTES_OF_A_NUMBER = {kind.name: max(kind.bits // 8, 1) for kind in INTEGERS.values()} | {"float": 4, "double": 8}
_NAME_RE = re.compile(r"[^*(\[]*")
_UNNAMED_RE = re.compile(r"\((?:unnamed|anonymous)\b")
_FUNCTION_RE = re.compile(r"\)\(|^(?!typeof)[\w ]+ \((?!\*|unnamed|anonymous)")
_POINTER_TO_CONST_RE = re.compile(r"\bconst\b[^*]*\*[^*]*$")


class ByteFlows(NamedTuple):
    byte_flows: frozenset[str] = frozenset()
    flows_behind_const: frozenset[str] = frozenset()
    lost_const: frozenset[str] = frozenset()
    truth_value_holders: frozenset[str] = frozenset()


class _Flow(NamedTuple):
    sources: Set[str]
    targets: Set[str]
    is_behind_const: bool = False


class _Conversion(NamedTuple):
    node: dict
    source: frozenset[str]
    target: frozenset[str]


def _name(spelled: str) -> str:
    if _UNNAMED_RE.search(spelled) is not None:
        return WITHOUT_A_NAME
    return FUNCTION if _FUNCTION_RE.search(spelled) is not None else _NAME_RE.match(spelled)[0].strip()


class Types:
    def __init__(self, root: dict) -> None:
        self.typedefs = typedefs_of(root)

    def of_an_object(self, spelled: str, followed: int = 0) -> frozenset[str]:
        found, seen, pending = set(), set(), [(spelled.replace(VECTOR_LENGTH, ""), -followed)]
        while pending:
            written, stars = pending.pop()
            name, stars = _name(written), stars + written.count(POINTER)
            meanings = self.typedefs.get(name, {name})
            if name in meanings:
                found.add(name + POINTER * stars)
            pending += [(meaning, stars) for meaning in meanings if name not in seen and meaning != name]
            seen.add(name)
        return frozenset(found)

    def behind(self, pointer: dict) -> frozenset[str]:
        return self.of_an_object(spelled_type(pointer.get("type")), followed=1)


def _behind_the_pointers(kinds: Set[str]) -> set[str]:
    return {kind.rstrip(POINTER) for kind in kinds}


def _records_by_id(root: dict) -> dict[str, str]:
    named = ((node["decl"]["id"], spelled_type(node["type"])) for node in nodes(root) if node["kind"] == RECORD_TYPE)
    return {record: name for record, name in named if _UNNAMED_RE.search(name) is None}


def _truth_value_holders(root: dict, types: Types) -> frozenset[str]:
    named, parts = _records_by_id(root), defaultdict(set)
    for record in (node for node in nodes(root) if node["kind"] == RECORD_DECL):
        name = f"{record['tagUsed']} {record['name']}" if record.get("name") else named.get(record["id"], WITHOUT_A_NAME)
        fields = (part for part in nodes(record) if part["kind"] == FIELD_DECL and not part.get(BIT_FIELD_MARK))
        parts[name].update(*(types.of_an_object(spelled_type(field["type"])) for field in fields))
    found = {BOOL.name, TYPE_OF}
    while more := {name for name, kinds in parts.items() if not kinds.isdisjoint(found)} - found:
        found |= more
    return frozenset(found)


def members_of_unions(root: dict) -> dict[str, dict]:
    unions = (node for node in nodes(root) if node["kind"] == RECORD_DECL and node.get("tagUsed") == UNION)
    return {part["id"]: part for union in unions for part in children(union) if part["kind"] == FIELD_DECL}


def _under_a_cast(node: dict) -> list[dict]:
    return children(node) if node["kind"] in CASTS or node["kind"] == PARENTHESES else []


def _casts_around(parts: Iterable[dict]) -> set[int]:
    return {id(cast) for part in parts for cast in nodes(part, _under_a_cast)}


def _arguments(call: dict) -> list[dict]:
    return children(call)[1:]


def _number(node: dict) -> str:
    return str(without_casts(node).get("value"))


def _converts_a_pointer(node: dict) -> bool:
    return node.get("castKind") in (POINTER_CAST, QUALIFIED) and POINTER in type_text(node)


def _before_conversions(pointer: dict) -> dict:
    while pointer["kind"] == PARENTHESES or _converts_a_pointer(pointer):
        [pointer] = children(pointer)
    return pointer


def _is_new_or_null(pointer: dict) -> bool:
    source = without_casts(pointer)
    return called_function(source) in ALLOCATIONS if source["kind"] == CALL else _number(source) == ZERO


def _fits_into(size: dict, member: dict) -> bool:
    size, kind = without_casts(size), spelled_type(member["type"])
    if size["kind"] == UNEVALUATED:
        return kind == spelled_type(size.get("argType") or without_casts(children(size)[0])["type"])
    return _number(size).isdecimal() and int(_number(size)) <= BYTES_OF_A_NUMBER.get(kind, 0)


def _loses_const(source: dict, target: dict) -> bool:
    before, after = type_text(source), type_text(target)
    return POINTER in before and before.count(CONST) > after.count(CONST)


class _Unit:
    def __init__(self, root: dict) -> None:
        self.root, self.types = root, Types(root)
        self.holders = _truth_value_holders(root, self.types)
        self.unions = members_of_unions(root)
        self.calls = [node for node in nodes(root) if node["kind"] == CALL]

    def _behind(self, pointer: dict) -> frozenset[str]:
        pointer = _before_conversions(pointer)
        if pointer["kind"] == CALL and called_function(pointer) in RETURN_THEIR_ARGUMENT and _arguments(pointer):
            return self._behind(_arguments(pointer)[0])
        return self.types.behind(pointer)

    def _written_by(self, pointer: dict, size: dict) -> Iterator[Set[str]]:
        yield self._behind(pointer)
        place = without_casts(pointer)
        place = without_parentheses(children(place)[0]) if place.get("opcode") == ADDRESS_OF else place
        leaves_the_member = place["kind"] == MEMBER and not type_text(place).endswith(ARRAY) and not _fits_into(size, place)
        while leaves_the_member and place["kind"] == MEMBER:
            [record] = children(place)
            yield self.types.behind(record) if place.get("isArrow") else self.types.of_an_object(spelled_type(record["type"]))
            place = without_parentheses(record)

    def written_by_the_library(self) -> Iterator[_Flow]:
        for call in self.calls:
            name = called_function(call)
            if name in COPIES | SETTERS and len(_arguments(call)) < ARGUMENTS_OF_A_WRITER:
                yield _Flow({ANOTHER_TYPE}, self.holders)
            elif name in COPIES:
                target, source, size = _arguments(call)
                yield from (flow for written in self._written_by(target, size) for flow in self._flows(self._behind(source), written))
            elif name in SETTERS:
                target, value, size = _arguments(call)
                if _number(value) not in ONLY_ZERO_OR_ONE:
                    yield from (_Flow({ANOTHER_TYPE}, written) for written in self._written_by(target, size))

    def _flows(self, source: Set[str], target: Set[str]) -> Iterator[_Flow]:
        if (source & target) - {WITHOUT_A_NAME}:
            return
        yield _Flow(source, target)
        if all(kind.endswith(POINTER) for kind in source | target):
            yield _Flow(_behind_the_pointers(source), _behind_the_pointers(target))
            yield _Flow(_behind_the_pointers(target), _behind_the_pointers(source))

    def conversions(self) -> list[_Conversion]:
        arguments = (_arguments(call)[: POINTERS_ONLY_THE_LIBRARY_USES.get(called_function(call), 0)] for call in self.calls)
        harmless = _casts_around(argument for given in arguments for argument in given)
        converted = (node for node in nodes(self.root) if node.get("castKind") == POINTER_CAST and id(node) not in harmless)
        return [_Conversion(node, self._behind(node), self.types.behind(node)) for node in converted if not _is_new_or_null(node)]

    def through_pointers(self, conversions: Iterable[_Conversion]) -> Iterator[_Flow]:
        for node, source, target in conversions:
            yield from self._flows(source, target)
            for back in self._flows(target, source):
                yield back._replace(is_behind_const=_POINTER_TO_CONST_RE.search(type_text(node)) is not None)

    def through_unions(self) -> Iterator[_Flow]:
        places = (children(taken)[0] for taken in taken_addresses(self.root))
        shared = [place for place in places if any(part.get("referencedMemberDecl") in self.unions for part in parts_of_the_object(place))]
        read = (node for node in nodes(self.root) if node.get("referencedMemberDecl") in self.unions)
        for place in (*shared, *(member for member in read if spelled_type(member["type"]) != BOOL.name)):
            kinds = self.types.of_an_object(spelled_type(place["type"]))
            yield _Flow({ANOTHER_TYPE}, kinds | _behind_the_pointers(kinds))

    def through_steps_over_bytes(self) -> Iterator[_Flow]:
        steps = (node for node in nodes(self.root) if node.get("opcode") in MOVES and self.types.behind(node) == {VOID})
        yield from (_Flow({ANOTHER_TYPE}, {VOID}) for _ in steps)

    def loses_const(self) -> bool:
        released = _casts_around(argument for call in self.calls if called_function(call) == RELEASE for argument in _arguments(call))
        conversions = (node for node in nodes(self.root) if _converts_a_pointer(node) and id(node) not in released)
        copies = (map(_before_conversions, _arguments(call)[:2]) for call in self.calls if called_function(call) in COPIES)
        return (
            any(_loses_const(*children(node), node) for node in conversions)
            or any(type_text(source).count(POINTER) > 1 and _loses_const(source, target) for target, source in copies)
            or any(CONST in type_text(member) and POINTER in type_text(member) for member in self.unions.values())
            or any(node["kind"] == REFERENCE and node["referencedDecl"].get("name") in DROP_THE_CONST for node in nodes(self.root))
        )

    def conversions_given_away(self) -> Iterator[_Conversion]:
        own = {node["name"] for node in children(self.root) if any(part["kind"] == FUNCTION_BODY_KIND for part in children(node))}
        given, kept = [], []
        for node in nodes(self.root):
            parts = children(node)
            if node["kind"] == CALL:
                (kept if called_function(node) in own else given).extend(parts[1:])
            elif node["kind"] == INITIALISER_LIST:
                given += parts
            elif node.get("opcode") == ASSIGNMENT and without_parentheses(parts[0])["kind"] == MEMBER:
                given += parts[1:]
        given_away, stays = _casts_around(given), _casts_around(kept)
        for conversion in self.conversions():
            node, source, target = conversion
            is_given = id(node) in given_away or (VOID in target and id(node) not in stays)
            if self.holders.isdisjoint(source | target) or (is_given and self.holders.isdisjoint(target)):
                yield conversion


def _names(flows: Iterable[_Flow]) -> frozenset[str]:
    pairs = ((one, other) for flow in flows for one in flow.sources for other in flow.targets)
    return frozenset(f"{ANOTHER_TYPE if one == other else one}{INTO}{other}" for one, other in pairs)


def byte_flows(root: dict, *, is_editable: bool) -> ByteFlows:
    unit = _Unit(root)
    if not is_editable:
        flows = list(unit.through_pointers(unit.conversions_given_away()))
    else:
        flows = [
            *unit.through_pointers(unit.conversions()), *unit.written_by_the_library(), *unit.through_unions(), *unit.through_steps_over_bytes(),
        ]
    behind_const = [flow for flow in flows if flow.is_behind_const]
    lost = frozenset({CONST}) if is_editable and unit.loses_const() else frozenset()
    return ByteFlows(_names(flow for flow in flows if not flow.is_behind_const), _names(behind_const), lost, unit.holders)


def _sources_of(kinds: Iterable[str], flows: Iterable[str]) -> Iterator[tuple[str, set[str]]]:
    into = defaultdict(set)
    for flow in flows:
        source, _, target = flow.partition(INTO)
        into[target].add(source)
    for kind in kinds:
        found, pending = set(), [kind]
        while pending:
            new = into[pending.pop()] - found
            found |= new
            pending += new
        yield kind, found


def bytes_reach_a_truth_value(flows: Iterable[str], holders: Set[str]) -> bool:
    return any(sources - {holder, VOID} for holder, sources in _sources_of(holders, flows))


def numbers_show_other_bytes(units: Iterable[Unit]) -> bool:
    flows: list[_Flow] = []
    for unit in (_Unit({"kind": ROOT_KIND, "inner": tree.declarations}) for tree in units):
        copies = (flow for flow in unit.written_by_the_library() if flow.sources != {ANOTHER_TYPE})
        flows += [*unit.through_pointers(unit.conversions()), *copies, *unit.through_unions(), *unit.through_steps_over_bytes()]
    return any(sources - {VOID, *BYTES_OF_A_NUMBER} for _, sources in _sources_of(BYTES_OF_A_NUMBER, _names(flows)))
