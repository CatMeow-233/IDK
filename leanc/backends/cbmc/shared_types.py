from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass, field
from itertools import combinations
from typing import Any

from leanc.backends.cbmc.shared_definitions import UnitTable, holders_of_shared_names, shown_in_both
from leanc.backends.cbmc.symbol_table import (
    ARRAY_TYPE_ID, CODE_TYPE_ID, IDENTIFIER_KEY, Symbol, SymbolTable, is_constant_type, named_sub, node_id,
)

__all__ = ["constants_declared_as_variables", "incompatible_declarations"]

COMMENT_MARK, C_NAME_KEY, IMPLICIT_KEY = "#", "#c_type", "#incomplete"
TAG_PREFIX, UNNAMED_TAG_PREFIX, UNNAMED = "tag-", "tag-#anon", "without a name"
ENUM_TAG_ID, POINTER_TYPE_ID, CONSTANT_ID = "c_enum_tag", "pointer", "constant"
RECORD_TAG_IDS = frozenset({"struct_tag", "union_tag"})
INTEGER_IDS = frozenset({"signedbv", "unsignedbv"})
BITS_OF_A_REGISTER = 32
THE_DECLARED_NAME = "it"
SPELLED_KINDS = {
    "struct_tag": "struct", "union_tag": "union", ENUM_TAG_ID: "enum", "c_bool": "_Bool", "empty": "void", CODE_TYPE_ID: "a function",
}
_NEEDLESS_SIGNED_RE = re.compile(r"\bsigned (?!char)")


@dataclass(frozen=True)
class _Pair:
    here: Any
    there: Any
    part: str = THE_DECLARED_NAME
    around: tuple[Any, Any] | None = None

    @property
    def nodes(self) -> tuple[Any, Any]:
        return self.here, self.there

    @property
    def shown(self) -> tuple[Any, Any]:
        return self.around or self.nodes

    def inside(self, here: Any, there: Any) -> _Pair:
        return _Pair(here, there, self.part, self.shown)

    def its(self, part: str) -> str:
        return f"its {part}" if self.part == THE_DECLARED_NAME else f"the {part} of {self.part}"

    def differ(self) -> str:
        here, there = map(_spelled, self.shown)
        return f"{self.part} is {here} in the one and {there} in the other"


def _tag(node: Any) -> str:
    return node_id(named_sub(node, IDENTIFIER_KEY)) or ""


def _constant(node: Any) -> str | None:
    return node_id(named_sub(node, "value")) if node_id(node) == CONSTANT_ID else None


def _length(array: Any) -> str | None:
    return _constant(named_sub(array, "size"))


def _parts(node: Any, key: str) -> list[Any]:
    return (named_sub(node, key) or {}).get("sub") or []


def _spelled(node: Any) -> str:
    kind, tag, named = node_id(node) or "", _tag(node), node_id(named_sub(node, C_NAME_KEY))
    if kind == POINTER_TYPE_ID:
        return f"a pointer to {_spelled(node['sub'][0])}"
    if kind == ARRAY_TYPE_ID:
        length = _length(node)
        return f"an array of {'' if length is None else f'{int(length, 16)} '}{_spelled(node['sub'][0])}"
    if tag:
        return f"{SPELLED_KINDS[kind]} {UNNAMED if tag.startswith(UNNAMED_TAG_PREFIX) else tag.removeprefix(TAG_PREFIX)}"
    return _NEEDLESS_SIGNED_RE.sub("", named.replace("_", " ")) if named else SPELLED_KINDS.get(kind, kind)


def _attributes(node: Any) -> dict[str, tuple[str | None, str | None]]:
    named = node.get("namedSub") or {}
    return {key: (node_id(value), _constant(value)) for key, value in named.items() if not key.startswith(COMMENT_MARK)}


@dataclass
class _Comparison:
    here: SymbolTable
    there: SymbolTable
    compared: set[tuple[str, str]] = field(default_factory=set)

    def difference(self, here: Symbol, there: Symbol) -> str | None:
        pending = [_Pair(here.type_node, there.type_node)]
        while pending:
            following = self._following(pending.pop())
            if isinstance(following, str):
                return following
            pending.extend(reversed(following))
        return None

    def _following(self, pair: _Pair) -> list[_Pair] | str:
        kinds = {node_id(node) for node in pair.nodes}
        if ENUM_TAG_ID in kinds:
            return [] if self._are_alike_integers(pair) else pair.differ()
        if len(kinds) > 1:
            return pair.differ()
        if kinds <= RECORD_TAG_IDS:
            return self._following_in_records(pair)
        if CODE_TYPE_ID in kinds:
            return _following_in_functions(pair)
        if ARRAY_TYPE_ID in kinds:
            are_alike = len({_length(node) for node in pair.nodes} - {None}) < 2
        else:
            names = {node_id(named_sub(node, C_NAME_KEY)) for node in pair.nodes} - {None}
            are_alike = len(names) < 2 and _attributes(pair.here) == _attributes(pair.there)
        elements = zip(pair.here.get("sub") or [], pair.there.get("sub") or [])
        return [pair.inside(*nodes) for nodes in elements] if are_alike else pair.differ()

    def _are_alike_integers(self, pair: _Pair) -> bool:
        kinds = set()
        for table, node in zip((self.here, self.there), pair.nodes):
            enum = table.get(_tag(node))
            integer = node if enum is None else (enum.type_node.get("sub") or [node])[0]
            width = node_id(named_sub(integer, "width")) if node_id(integer) in INTEGER_IDS else None
            kinds.add(None if width is None else (width, int(width) >= BITS_OF_A_REGISTER or node_id(integer)))
        return len(kinds) == 1 and None not in kinds

    def _following_in_records(self, pair: _Pair) -> list[_Pair] | str:
        tags = _tag(pair.here), _tag(pair.there)
        if tags[0] != tags[1] and not all(tag.startswith(UNNAMED_TAG_PREFIX) for tag in tags):
            return pair.differ()
        records = self.here.get(tags[0]), self.there.get(tags[1])
        if tags in self.compared or None in records or any(record.is_incomplete_type for record in records):
            return []
        self.compared.add(tags)
        members = [
            [(node_id(named_sub(part, "name")) or "", named_sub(part, "type")) for part in _parts(record.type_node, "components")]
            for record in records
        ]
        names = [[name for name, _ in listed] for listed in members]
        is_one_text = records[0].where() == records[1].where()
        if names[0] != names[1] and not (is_one_text and len(names[0]) == len(names[1])):
            places = " and ".join(record.where() for record in records)
            return f"the members of {_spelled(pair.here)} are not the same ({places})"
        record = _spelled(pair.here)
        return [_Pair(here, there, f"member {name} of {record}") for (name, here), (_, there) in zip(*members)]


def _names_no_parameters(function: Any) -> bool:
    is_open = named_sub(function, IMPLICIT_KEY) is not None or named_sub(named_sub(function, "parameters"), "ellipsis") is not None
    return is_open and not _parts(function, "parameters")


def _following_in_functions(pair: _Pair) -> list[_Pair] | str:
    results = _Pair(*(named_sub(node, "return_type") for node in pair.nodes), pair.its("result"))
    if any(map(_names_no_parameters, pair.nodes)):
        return [results]
    parameters = [[named_sub(part, "type") for part in _parts(node, "parameters")] for node in pair.nodes]
    take_more = {named_sub(named_sub(node, "parameters"), "ellipsis") is not None for node in pair.nodes}
    if len(parameters[0]) != len(parameters[1]) or len(take_more) > 1:
        return f"{pair.its('parameters')} are not the same in number"
    return [results, *(_Pair(*types, pair.its(f"parameter {position}")) for position, types in enumerate(zip(*parameters), 1))]


def incompatible_declarations(units: Sequence[UnitTable]) -> list[str]:
    found = []
    for name, holders in holders_of_shared_names(units).items():
        with_the_definition_first = sorted(holders, key=lambda unit: not unit.symbols[name].defines)
        for here, there in combinations(with_the_definition_first, 2):
            difference = _Comparison(here.symbols, there.symbols).difference(here.symbols[name], there.symbols[name])
            if difference is not None:
                found.append(f"{shown_in_both(name, here, there)}: {difference}")
                break
    return found


def constants_declared_as_variables(units: Sequence[UnitTable]) -> list[str]:
    found = []
    for name, holders in holders_of_shared_names(units).items():
        constant = [unit for unit in holders if is_constant_type(unit.symbols[name].type_node)]
        owner = next((unit for unit in constant if unit.symbols[name].defines), None)
        if owner is not None:
            found += [shown_in_both(name, owner, unit) for unit in holders if unit not in constant][:1]
    return found
