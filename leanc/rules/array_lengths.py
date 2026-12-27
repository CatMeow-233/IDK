from __future__ import annotations

import re
from collections.abc import Iterable, Iterator, Mapping
from dataclasses import dataclass, field
from itertools import zip_longest

from leanc.lang.clang_ast import EXTERN_STORAGE, FUNCTION_DECL, STATIC_STORAGE, STORAGE_CLASS_KEY, VAR_DECL
from leanc.rules import clang_nodes
from leanc.rules.clang_nodes import ADDRESS_OF, BINARY_OPERATOR, DEREFERENCE, REFERENCE, SUBSCRIPT, UNARY_OPERATOR
from leanc.rules.clang_tree import (
    CASTS, IMPLICIT_CAST, PARENTHESES, POINTER_CAST, MisreadCode, Wrap, children, end_of_the_name, has_source, nodes, source_offset, spelled_type, without_casts,
)

__all__ = [
    "CHANGED_BY_A_LENGTH", "NO_LENGTH", "TWO_LENGTHS", "UNKNOWN_LENGTH_BEHIND_A_POINTER", "OUTSIDE_FUNCTIONS", "UNWRITTEN_LENGTH", "Lengths", "array_type",
    "length_of", "lengths_by_name", "listed_lengths", "refuse_another_program", "refuse_unwritten_lengths", "start_of_the_lengths", "uses_of_open_arrays",
    "written_lengths",
]

Lengths = Mapping[str, frozenset[str]]
UNKNOWN, OUTSIDE_FUNCTIONS, NAME_AND_LENGTH = "", "", "{name}={length}"
SUMS, COMPARISONS = frozenset({"+", "-"}), frozenset({"-", "<", ">", "<=", ">=", "==", "!=", "&&", "||"})
NUMBERS_OF_A_POINTER = frozenset({"PointerToIntegral", "PointerToBoolean"})
NOT, POINTER, BRACKET = "!", "*", "["
NO_CHANGE_OF_A_VALUE = frozenset({POINTER_CAST, "NoOp"})
UNWRITTEN_LENGTH = (
    "code reads the array `{name}` where its length is not declared yet, and CBMC then loses stores to it and never checks its upper bound; "
    "write the length at each declaration of `{name}`, as in `extern int {name}[4];` (a type name does not show it)"
)
TWO_LENGTHS = "the array `{name}` has two lengths, {lengths}; write the same length at each declaration"
UNKNOWN_LENGTH_BEHIND_A_POINTER = (
    "CBMC cannot read an element through a pointer to an array without a length; write the length in the type of the pointer, or point to the elements"
)
NO_LENGTH = (
    "no file that is checked gives the array `{name}` a length, so nothing checks its bounds and CBMC lets a value of one path hold on every path; "
    "write the length at its declaration, or define the array in the harness"
)
CHANGED_BY_A_LENGTH = (
    "the length of an array that the file completes further down changes other code above, for example a typeof of that array; write the length "
    "at each declaration of the array"
)
_PLACE_OF_AN_UNNAMED_TYPE_RE = re.compile(r"\((?:unnamed|anonymous) .* at .*?:\d+:\d+\)")
_POINTERS_AROUND_THE_ARRAY_RE = re.compile(r"(?:\([*^][^()\[]*)+")
_EMPTY_BRACKETS_RE = re.compile(rb"[\s)]*(?:\[|<:)(?=\s*(?:\]|:>))")


def start_of_the_lengths(spelled: str) -> int | None:
    pointers = _POINTERS_AROUND_THE_ARRAY_RE.search(spelled)
    start = pointers.end() if pointers else spelled.find(BRACKET)
    return start if start >= 0 and spelled.startswith(BRACKET, start) else None


def array_type(node: dict) -> str:
    return _PLACE_OF_AN_UNNAMED_TYPE_RE.sub("", spelled_type(node.get("type")))


def length_of(node: dict) -> str | None:
    spelled = array_type(node)
    start = start_of_the_lengths(spelled)
    return None if start is None else spelled[start + len(BRACKET) :].partition("]")[0]


@dataclass(frozen=True)
class _Array:
    name: str
    is_shared: bool
    declarations: list[dict] = field(default_factory=list)

    def length(self, elsewhere: Lengths) -> str:
        lengths = {length for length in map(length_of, self.declarations) if length}
        if self.is_shared:
            lengths |= elsewhere.get(self.name, frozenset())
        if len(lengths) > 1:
            raise MisreadCode(TWO_LENGTHS.format(name=self.name, lengths=" and ".join(sorted(lengths))), source_offset(self.declarations[0]))
        return next(iter(lengths), UNKNOWN)


def _arrays(root: dict) -> dict[str, _Array]:
    outside_functions = {node["id"]: node for node in children(root) if node["kind"] == VAR_DECL}
    of_this_file = {node["name"] for node in outside_functions.values() if node.get(STORAGE_CLASS_KEY) == STATIC_STORAGE}
    by_name: dict[str, _Array] = {}
    found: dict[str, _Array] = {}
    for node in nodes(root):
        if node["kind"] == VAR_DECL and length_of(node) is not None:
            name, array = node["name"], _Array(node["name"], is_shared=False)
            if node["id"] in outside_functions or node.get(STORAGE_CLASS_KEY) == EXTERN_STORAGE:
                array = by_name.setdefault(name, _Array(name, name not in of_this_file))
            array.declarations.append(node)
            found[node["id"]] = array
    return found


def _is_open(node: dict) -> bool:
    return node["kind"] == REFERENCE and length_of(node) == UNKNOWN


def _read_too_early(root: dict, elsewhere: Lengths) -> Iterator[tuple[dict, _Array, str]]:
    references = [node for node in nodes(root) if _is_open(node)]
    arrays = _arrays(root) if references else {}
    for reference in references:
        array = arrays[reference["referencedDecl"]["id"]]
        length = array.length(elsewhere)
        if length:
            yield reference, array, length


def written_lengths(root: dict, text: str, elsewhere: Lengths) -> tuple[Wrap, ...]:
    data = text.encode("utf-8")
    written: dict[int, Wrap] = {}
    for _, array, length in _read_too_early(root, elsewhere):
        for declaration in array.declarations:
            brackets = _EMPTY_BRACKETS_RE.match(data, end_of_the_name(declaration))
            if brackets:
                written[brackets.end()] = Wrap(brackets.end(), brackets.end(), length, "")
    return tuple(written.values())


def _elements_behind_a_pointer_to_an_open_array(root: dict) -> Iterator[dict]:
    for node in nodes(root):
        if node["kind"] == SUBSCRIPT:
            yield from (part for part in map(without_casts, children(node)) if part.get("opcode") == DEREFERENCE and length_of(part) == UNKNOWN)


def refuse_unwritten_lengths(root: dict, elsewhere: Lengths) -> None:
    for reference, array, _ in _read_too_early(root, elsewhere):
        raise MisreadCode(UNWRITTEN_LENGTH.format(name=array.name), source_offset(reference))
    for array in _elements_behind_a_pointer_to_an_open_array(root):
        raise MisreadCode(UNKNOWN_LENGTH_BEHIND_A_POINTER, source_offset(array))


def _code(root: dict) -> Iterator[tuple[dict, str]]:
    for node in nodes(root):
        if node["kind"] != IMPLICIT_CAST or node["castKind"] not in NO_CHANGE_OF_A_VALUE:
            yield node, " ".join(str(node.get(key)) for key in ("kind", "name", "opcode", "castKind", "value"))


def refuse_another_program(root: dict, with_lengths: dict) -> None:
    for (node, code), (other, other_code) in zip_longest(_code(root), _code(with_lengths), fillvalue=(root, None)):
        before, after = (spelled_type(described.get("type")) for described in (node, other))
        may_be_completed = re.escape(before).replace(r"\[\]", r"\[\d*\]")
        if code != other_code or re.fullmatch(may_be_completed, after) is None:
            raise MisreadCode(CHANGED_BY_A_LENGTH, source_offset(node) if has_source(node) else None)


def _pointer_among(operands: list[dict]) -> dict:
    return next((operand for operand in operands if POINTER in spelled_type(operand.get("type"))), operands[0])


def _array_whose_address(value: dict) -> dict:
    while True:
        parts = children(value)
        is_sum = value["kind"] == BINARY_OPERATOR and value["opcode"] in SUMS
        if value["kind"] in CASTS or value["kind"] == PARENTHESES:
            value = parts[0]
        elif value["kind"] == UNARY_OPERATOR and value["opcode"] == ADDRESS_OF:
            [value] = parts
            value = _pointer_among(children(value)) if value["kind"] == SUBSCRIPT else value
        elif is_sum:
            value = _pointer_among(parts)
        else:
            return value


def _addresses_that_stay_numbers(root: dict) -> Iterator[dict]:
    for node in nodes(root):
        is_compared = node["kind"] == BINARY_OPERATOR and node["opcode"] in COMPARISONS and POINTER not in spelled_type(node["type"])
        if is_compared or node.get("castKind") in NUMBERS_OF_A_POINTER or (node["kind"] == UNARY_OPERATOR and node["opcode"] == NOT):
            yield from map(_array_whose_address, children(node))


def uses_of_open_arrays(declarations: Iterable[dict]) -> Iterator[tuple[str, dict]]:
    for declaration in declarations:
        function = declaration["name"] if declaration["kind"] == FUNCTION_DECL else OUTSIDE_FUNCTIONS
        named = [node for node in clang_nodes.nodes(declaration) if _is_open(node)]
        numbers = set(map(id, _addresses_that_stay_numbers(declaration))) if named else set()
        yield from ((function, node) for node in named if id(node) not in numbers)


def listed_lengths(root: dict) -> frozenset[str]:
    shared = {array.name: array for array in _arrays(root).values() if array.is_shared}
    lengths = {name: array.length({}) for name, array in shared.items()}
    return frozenset(NAME_AND_LENGTH.format(name=name, length=length) for name, length in lengths.items() if length.isdigit())


def lengths_by_name(listed: Iterable[str]) -> dict[str, frozenset[str]]:
    lengths: dict[str, frozenset[str]] = {}
    for entry in listed:
        name, _, length = entry.partition(NAME_AND_LENGTH.format(name="", length=""))
        lengths[name] = lengths.get(name, frozenset()) | {length}
    return lengths
