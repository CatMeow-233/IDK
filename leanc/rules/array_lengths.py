from __future__ import annotations

import re
from collections.abc import Callable, Collection, Iterable, Iterator, Mapping
from dataclasses import dataclass, field
from itertools import chain, zip_longest

from leanc.lang.clang_ast import EXTERN_STORAGE, FUNCTION_DECL, PLACE_KEY, STATIC_STORAGE, STORAGE_CLASS_KEY, VAR_DECL
from leanc.rules import clang_nodes
from leanc.rules.c_text import group_spans, without_groups
from leanc.rules.clang_nodes import ADDRESS_OF, BINARY_OPERATOR, DEREFERENCE, REFERENCE, SUBSCRIPT, UNARY_OPERATOR
from leanc.rules.clang_tree import (
    CASTS, IMPLICIT_CAST, PARENTHESES, POINTER_CAST, MisreadCode, Wrap, children, end_of_the_name, has_source, nodes, source_offset, spelled_type, without_casts,
)
from leanc.rules.member_arrays import records_by_name, type_name

__all__ = [
    "CHANGED_BY_A_LENGTH", "NO_LENGTH", "OWN_RECORD", "TWO_LENGTHS", "UNKNOWN", "UNKNOWN_LENGTH_BEHIND_A_POINTER", "OUTSIDE_FUNCTIONS", "UNWRITTEN_LENGTH", "Lengths",
    "array_type", "length_of", "lengths_by_name", "listed_for", "listed_lengths", "places_of_two_lengths", "refuse_another_program", "refuse_unwritten_lengths",
    "start_of_the_lengths", "uses_of_unknown_objects", "written_lengths",
]

Lengths = Mapping[str, frozenset[str]]
UNKNOWN, OUTSIDE_FUNCTIONS = "", ""
COUNTS, ONLY_EDITABLE_CODE_SAYS_SO = "=", "?"
SUMS, COMPARISONS = frozenset({"+", "-"}), frozenset({"-", "<", ">", "<=", ">=", "==", "!=", "&&", "||"})
NULL_TEST, NOT, POINTER, BRACKET = "PointerToBoolean", "!", "*", "["
NO_CHANGE_OF_A_VALUE = frozenset({POINTER_CAST, "NoOp"})
UNWRITTEN_LENGTH = (
    "code reads the array `{name}` where its length is not declared yet, and CBMC then loses stores to it and never checks its upper bound; "
    "write the length at each declaration of `{name}`, as in `extern int {name}[4];` (a type name does not show it)"
)
TWO_LENGTHS = "the array `{name}` has two lengths, {lengths}; write the same length at each declaration, in every file and in the harness"
UNKNOWN_LENGTH_BEHIND_A_POINTER = (
    "CBMC cannot read an element through a pointer to an array without a length; write the length in the type of the pointer, or point to the elements"
)
NO_LENGTH = (
    "no file that is checked defines the array `{name}`, and no header gives it a length, so nothing can check its bounds; write the length at its "
    "declaration in the header, or define the array in the harness (a length that only an editable file declares does not count)"
)
OWN_RECORD = (
    "no file that is checked defines the object `{name}`, and only an editable file says what its type holds, so nothing can check its bounds; "
    "define the type in the header, or the object in the harness"
)
CHANGED_BY_A_LENGTH = (
    "the length of an array that the file completes further down changes other code above, for example a typeof of that array; write the length "
    "at each declaration of the array"
)
_PLACE_OF_AN_UNNAMED_TYPE_RE = re.compile(r"\((?:unnamed|anonymous) .*?:\d+:\d+\)")
_CODE_IN_A_TYPE_RE = re.compile(r"\btypeof ?(?=\()")
_LISTED_RE = re.compile(rf"([^{COUNTS}{ONLY_EDITABLE_CODE_SAYS_SO}]*)(.)(.*)")
_POINTERS_AROUND_THE_ARRAY_RE = re.compile(r"(?:\([*^][^()\[]*)+")
_EMPTY_BRACKETS_RE = re.compile(rb"[\s)]*(?:\[|<:)(?=\s*(?:\]|:>))")


def start_of_the_lengths(spelled: str) -> int | None:
    pointers = _POINTERS_AROUND_THE_ARRAY_RE.search(spelled)
    start = pointers.end() if pointers else spelled.find(BRACKET)
    return start if start >= 0 and spelled.startswith(BRACKET, start) else None


def array_type(node: dict) -> str:
    spelled = _PLACE_OF_AN_UNNAMED_TYPE_RE.sub("", spelled_type(node.get("type")))
    return without_groups(spelled, group_spans(spelled, _CODE_IN_A_TYPE_RE, []))


def length_of(node: dict) -> str | None:
    spelled = array_type(node)
    start = start_of_the_lengths(spelled)
    return None if start is None else spelled[start + len(BRACKET) :].partition("]")[0]


@dataclass(frozen=True)
class _Variable:
    name: str
    is_shared: bool
    declarations: list[dict] = field(default_factory=list)

    @property
    def is_defined(self) -> bool:
        return any(node.get(STORAGE_CLASS_KEY) != EXTERN_STORAGE or node.get("init") for node in self.declarations)

    @property
    def is_an_array(self) -> bool:
        return length_of(self.declarations[0]) is not None

    def told_by(self, records: Mapping[str, dict]) -> dict | None:
        if self.is_an_array:
            return next(filter(length_of, self.declarations), None)
        return records.get(type_name(spelled_type(self.declarations[0]["type"])))

    def length(self, elsewhere: Lengths) -> str:
        lengths = {length for length in map(length_of, self.declarations) if length}
        if self.is_shared:
            lengths |= elsewhere.get(self.name, frozenset())
        if len(lengths) > 1:
            raise MisreadCode(TWO_LENGTHS.format(name=self.name, lengths=" and ".join(sorted(lengths))), source_offset(self.declarations[0]))
        return next(iter(lengths), UNKNOWN)


def _variables(declarations: list[dict]) -> dict[str, _Variable]:
    outside_functions = {node["id"]: node for node in declarations if node["kind"] == VAR_DECL}
    of_this_file = {node["name"] for node in outside_functions.values() if node.get(STORAGE_CLASS_KEY) == STATIC_STORAGE}
    by_name: dict[str, _Variable] = {}
    found: dict[str, _Variable] = {}
    for node in chain.from_iterable(map(nodes, declarations)):
        if node["kind"] == VAR_DECL:
            name, variable = node["name"], _Variable(node["name"], is_shared=False)
            if node["id"] in outside_functions or node.get(STORAGE_CLASS_KEY) == EXTERN_STORAGE:
                variable = by_name.setdefault(name, _Variable(name, name not in of_this_file))
            variable.declarations.append(node)
            found[node["id"]] = variable
    return found


def _is_open(node: dict) -> bool:
    return node["kind"] == REFERENCE and length_of(node) == UNKNOWN


def _read_too_early(root: dict, elsewhere: Lengths) -> Iterator[tuple[dict, _Variable, str]]:
    references = [node for node in nodes(root) if _is_open(node)]
    arrays = _variables(children(root)) if references else {}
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


def _code(root: dict) -> Iterator[tuple[dict, str, str]]:
    numbers: dict[str, int] = {}
    for node in nodes(root):
        if node["kind"] != IMPLICIT_CAST or node["castKind"] not in NO_CHANGE_OF_A_VALUE:
            spelled = _PLACE_OF_AN_UNNAMED_TYPE_RE.sub(lambda place: f"#{numbers.setdefault(place[0], len(numbers))}", spelled_type(node.get("type")))
            yield node, " ".join(str(node.get(key)) for key in ("kind", "name", "opcode", "castKind", "value")), spelled


def refuse_another_program(root: dict, with_lengths: dict) -> None:
    for (node, code, before), (_, other_code, after) in zip_longest(_code(root), _code(with_lengths), fillvalue=(root, None, "")):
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
        if is_compared or node.get("castKind") == NULL_TEST or (node["kind"] == UNARY_OPERATOR and node["opcode"] == NOT):
            yield from map(_array_whose_address, children(node))


def uses_of_unknown_objects(declarations: list[dict], listed: Collection[str]) -> Iterator[tuple[str, dict]]:
    known, told = lengths_by_name(listed), _told(listed, COUNTS + ONLY_EDITABLE_CODE_SAYS_SO)
    unknown = {
        identity
        for identity, variable in _variables(declarations).items()
        if variable.is_shared and variable.name not in known and (variable.is_an_array or variable.name in told)
    }
    for declaration in declarations:
        function = declaration["name"] if declaration["kind"] == FUNCTION_DECL else OUTSIDE_FUNCTIONS
        references = (node for node in clang_nodes.nodes(declaration) if node["kind"] == REFERENCE)
        named = [node for node in references if _is_open(node) or node["referencedDecl"]["id"] in unknown]
        numbers = set(map(id, _addresses_that_stay_numbers(declaration))) if named else set()
        yield from ((function, node) for node in named if id(node) not in numbers)


def listed_lengths(root: dict, is_editable: Callable[[str], bool]) -> frozenset[str]:
    listed: set[str] = set()
    named = records_by_name(children(root)).items()
    records = {name: record for name, same in named for record in same if record.get("completeDefinition")}
    for variable in _variables(children(root)).values():
        told = variable.told_by(records) if variable.is_shared else None
        if told is not None:
            is_of_editable_code = PLACE_KEY in told and is_editable(told[PLACE_KEY][0])
            if variable.is_defined or variable.is_an_array or is_of_editable_code:
                mark = ONLY_EDITABLE_CODE_SAYS_SO if is_of_editable_code and not variable.is_defined else COUNTS
                listed.add(f"{variable.name}{mark}{variable.length({})}")
    return frozenset(listed)


def _told(listed: Iterable[str], marks: str) -> dict[str, frozenset[str]]:
    lengths: dict[str, frozenset[str]] = {}
    for name, mark, length in (_LISTED_RE.fullmatch(entry).groups() for entry in listed):
        if mark in marks:
            lengths[name] = lengths.get(name, frozenset()) | {length}
    return lengths


def lengths_by_name(listed: Iterable[str]) -> dict[str, frozenset[str]]:
    return _told(listed, COUNTS)


def listed_for(declarations: list[dict], listed: Iterable[str]) -> frozenset[str]:
    names = {array.name for array in _variables(declarations).values() if array.is_shared}
    return frozenset(entry for entry in listed if _LISTED_RE.fullmatch(entry)[1] in names)


def places_of_two_lengths(declarations: list[dict], listed: Iterable[str]) -> Iterator[tuple[dict, str]]:
    told = {name: lengths for name, lengths in _told(listed, COUNTS + ONLY_EDITABLE_CODE_SAYS_SO).items() if len(lengths) > 1}
    for array in _variables(declarations).values() if told else ():
        if array.is_shared and array.name in told:
            lengths = " and ".join(sorted(told[array.name]))
            yield next(filter(length_of, array.declarations), array.declarations[0]), TWO_LENGTHS.format(name=array.name, lengths=lengths)
