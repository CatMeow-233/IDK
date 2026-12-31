from __future__ import annotations

import re
from collections.abc import Collection, Iterator
from dataclasses import dataclass

from leanc.rules.array_lengths import length_of
from leanc.rules.c_text import LITERAL
from leanc.rules.clang_tree import (
    BIT_FIELD_MARK, ENUM_DECL, FIELD_DECL, INITIALISER_LIST, RECORD_DECL, MisreadCode, RefusedCode, children, end_offset, enumerators_of, has_source,
    nodes, shown_code, source_offset, spelled_type, without_casts, without_parentheses,
)

__all__ = [
    "BEHIND_AN_UNNAMED_BIT_FIELD", "DESIGNATOR_STARTS", "INITIALISED_MEMBER_OF_A_UNION", "MISPLACED", "MISREAD", "OPEN", "REPEATED", "REPLACED",
    "refuse_misread_initialisers", "without_digraphs",
]

REPLACED_IN_PART = "DesignatedInitUpdateExpr"
INITIALISED_MEMBER_OF_A_UNION = "field"
NO_UNION = ""
OPEN, SEPARATOR, QUOTE, ARRAY_END = "{", ",", '"', "]"
DESIGNATOR_STARTS = (".", "[")
STRING = "StringLiteral"
ZERO, ZEROS = "0", ("0", 0)
MOST_ELEMENTS_CBMC_LISTS = 1000
CHARACTERS = frozenset({"char", "signed char", "unsigned char"})
DIGRAPHS = {"<%": "{ ", "%>": " }", "<:": "[ ", ":>": " ]"}
MISREAD = (
    "CBMC does not set the values of `{code}` as clang does, because a union in it shares its braces with other values or a later "
    "value may replace a part of a string; name each element once and give each union, and the array or structure in it, braces of its "
    "own with one member, for example `.u = {{.a = {{1, 2}}}}`"
)
MISPLACED = (
    "clang stores the string `{code}` in the character array in which the designator before it names an element, CBMC in the next member or "
    "element; write a designator before the string too"
)
REPEATED = (
    f"CBMC gives the first value of an array with more than {MOST_ELEMENTS_CBMC_LISTS} elements to every element that `{{code}}` does not set, because the "
    "array has no braces of its own; write them, for example `{{{{1, 2}}}}` for the only member of a structure"
)
REPLACED = (
    "`{code}` is given as a whole and replaced in part by a later value of the list; CBMC stores that value elsewhere or stops, and gcc drops the "
    "whole value; give each member once, or assign the member after the declaration"
)
BEHIND_AN_UNNAMED_BIT_FIELD = (
    "CBMC gives the first value of `{code}` to the unnamed bit-field at the start of the union, clang to the first member with a name; name the "
    "member, for example `{{.value = 1}}`"
)
_DESIGNATED_RE = re.compile(r"[.\[]|[^\W\d][\w$]*\s*:")
_LAST_DESIGNATOR_RE = re.compile(r"(?:\.[^.\[\]=]+|\[[^\[\]]*\])=?$|^[^.\[\]=]+:$")
_LIST_TOKEN_RE = re.compile(rf"{LITERAL}|(?P<open>[({{[])|(?P<close>[)}}\]])|,")


@dataclass(frozen=True, order=True)
class _Value:
    offset: int
    union: str


@dataclass(frozen=True)
class _Written:
    begin: int
    code: str

    @property
    def has_a_designator(self) -> bool:
        return _DESIGNATED_RE.match(self.code) is not None


def without_digraphs(text: str) -> str:
    for digraph, meaning in DIGRAPHS.items():
        text = text.replace(digraph, meaning)
    return text


def _holds_characters(node: dict) -> bool:
    return any(spelled_type(child.get("type")) in CHARACTERS for child in children(node))


def _is_an_array(node: dict) -> bool:
    return spelled_type(node.get("type")).endswith(ARRAY_END)


def _string_among_characters(node: dict) -> dict | None:
    if not _is_an_array(node) or not _holds_characters(node):
        return None
    return next(filter(_is_an_array, children(node)), None)


def _union_in(node: dict, around: str = NO_UNION) -> str:
    return around or (node["id"] if INITIALISED_MEMBER_OF_A_UNION in node else NO_UNION)


def _is_a_long_array(node: dict) -> bool:
    length = length_of(node) or ""
    return length.isdecimal() and int(length) > MOST_ELEMENTS_CBMC_LISTS


def _starts_with_zero(array: dict, zeros: Collection[str]) -> bool:
    values = (node for node in nodes(array) if node["kind"] != INITIALISER_LIST and has_source(node))
    first = without_casts(next(values, array))
    return first.get("value") in ZEROS or (first.get("referencedDecl") or {}).get("id") in zeros


def _members_behind_an_unnamed_bit_field(written: list[dict]) -> set[str]:
    members = ([part for part in children(node) if part["kind"] == FIELD_DECL] for node in written if node["kind"] == RECORD_DECL)
    return {member["id"] for first, *others in filter(None, members) if first.get(BIT_FIELD_MARK) and "name" not in first for member in others}


def _places_a_string_by_position(written: list[_Written]) -> bool:
    first_designator = next((index for index, item in enumerate(written) if item.has_a_designator), len(written))
    return any(QUOTE in item.code and not item.has_a_designator for item in written[first_designator:])


@dataclass(frozen=True)
class _Text:
    code: str
    zeros: Collection[str]

    def is_braced(self, node: dict) -> bool:
        return self.code.startswith(OPEN, source_offset(node))

    def is_implied(self, node: dict) -> bool:
        return node["kind"] == INITIALISER_LIST and not (has_source(node) and self.is_braced(node))

    def is_elided(self, node: dict) -> bool:
        return self.is_implied(node) and has_source(node) and not self.code.startswith(DESIGNATOR_STARTS, source_offset(node))

    def elides_braces_in_a_union(self, node: dict, around: str = NO_UNION) -> bool:
        union = _union_in(node, around)
        return any(
            (union and self.is_elided(part)) or self.elides_braces_in_a_union(part, union) for part in children(node) if self.is_implied(part)
        )

    def lists_characters(self, node: dict) -> bool:
        lists = [child for child in children(node) if child["kind"] == INITIALISER_LIST]
        return any(self.lists_characters(part) or (_holds_characters(part) and self.is_implied(part)) for part in lists)

    def is_filled_in_place(self, node: dict) -> bool:
        return node["kind"] == REPLACED_IN_PART or self.is_implied(node)

    def places(self, node: dict) -> Iterator[int]:
        for part in children(node):
            if self.is_filled_in_place(part):
                yield from self.places(part)
            elif has_source(part):
                yield source_offset(part)

    def long_arrays_entered_by_position(self, node: dict) -> Iterator[dict]:
        for part in filter(self.is_filled_in_place, children(node)):
            if _is_a_long_array(part) and self.is_elided(part):
                yield part
            yield from self.long_arrays_entered_by_position(part)

    def repeats_a_value(self, node: dict) -> bool:
        inside, entered = range(source_offset(node), end_offset(node)), list(self.long_arrays_entered_by_position(node))
        arrays = [*entered, node] if _is_a_long_array(node) else entered
        if any(place not in inside for array in arrays for place in self.places(array)):
            return True
        if not all(_starts_with_zero(array, self.zeros) for array in entered):
            return True
        return bool(entered) and len(self.written_values(node)) != len(set(self.places(node)).intersection(inside))

    def starts_by_position(self, node: dict) -> bool:
        if self.is_implied(node):
            return self.is_elided(node)
        written = self.written_values(node)
        return bool(written) and not written[0].has_a_designator

    def values(self, node: dict, around: str = NO_UNION) -> Iterator[_Value]:
        union = _union_in(node, around)
        for child in children(node):
            if self.is_implied(child):
                yield from self.values(child, union)
            elif has_source(child):
                yield _Value(source_offset(child), union)

    def values_at_any_depth(self, node: dict, around: str = NO_UNION) -> Iterator[_Value]:
        union = _union_in(node, around)
        for child in children(node):
            if child["kind"] in (INITIALISER_LIST, REPLACED_IN_PART):
                yield from self.values_at_any_depth(child, union)
            elif has_source(child):
                yield _Value(source_offset(child), union)

    def written_values(self, node: dict) -> list[_Written]:
        begin = source_offset(node) + len(OPEN)
        inside = self.code[begin : end_offset(node)]
        depth, start = 1, 0
        written: list[_Written] = []
        for token in _LIST_TOKEN_RE.finditer(inside):
            depth += (token["open"] is not None) - (token["close"] is not None)
            if depth == 0 or (depth == 1 and token.group() == SEPARATOR):
                written.append(_Written(begin + start, inside[start : token.start()].strip()))
                start = token.end()
        return [value for value in written if value.code]

    def is_filled_from_outside(self, node: dict) -> bool:
        begin, end = source_offset(node), end_offset(node)
        return any(value.union and not begin <= value.offset < end for value in self.values_at_any_depth(node))

    def fills_a_union_in_steps(self, values: list[_Value], written: list[_Written]) -> bool:
        parents: dict[str, str] = {}
        for value, item, following in zip(values, written, [*written[1:], None]):
            if not value.union:
                continue
            designator = "".join(self.code[item.begin : value.offset].split())
            parent = _LAST_DESIGNATOR_RE.sub("", designator)
            if parents.setdefault(value.union, parent) != parent:
                return True
            if designator and following is not None and not following.has_a_designator:
                return True
        return False

    def is_misread(self, node: dict) -> bool:
        if self.is_filled_from_outside(node):
            return True
        values, written = sorted(set(self.values(node))), self.written_values(node)
        may_replace_a_string = any(QUOTE in item.code for item in written) and (
            self.lists_characters(node) or _places_a_string_by_position(written)
        )
        if not may_replace_a_string and not any(value.union for value in values):
            return False
        if len(written) != len(values):
            return True
        shares_its_braces = self.elides_braces_in_a_union(node) and [item.code for item in written] != [ZERO]
        return shares_its_braces or self.fills_a_union_in_steps(values, written)


def _misread_by_cbmc(written: list[dict], source: _Text) -> Iterator[tuple[str, dict]]:
    behind = _members_behind_an_unnamed_bit_field(written)
    for node in written:
        if node["kind"] == REPLACED_IN_PART and has_source(node) and without_parentheses(children(node)[0])["kind"] != STRING:
            yield REPLACED, node
        elif node["kind"] == INITIALISER_LIST:
            if node.get(INITIALISED_MEMBER_OF_A_UNION, {}).get("id") in behind and source.starts_by_position(node):
                yield BEHIND_AN_UNNAMED_BIT_FIELD, node
            if not source.is_implied(node) and source.repeats_a_value(node):
                yield REPEATED, node


def refuse_misread_initialisers(root: dict, text: str) -> None:
    written = list(nodes(root))
    zeros = frozenset(constant["id"] for node in written if node["kind"] == ENUM_DECL for constant, value in enumerators_of(node) if value == 0)
    source = _Text(without_digraphs(text.encode("utf-8").decode("latin-1")), zeros)
    for why, node in _misread_by_cbmc(written, source):
        raise MisreadCode(why.format(code=shown_code(text, node)), source_offset(node))
    lists = [node for node in written if node["kind"] == INITIALISER_LIST]
    for misplaced in filter(None, map(_string_among_characters, lists)):
        raise RefusedCode(MISPLACED.format(code=shown_code(text, misplaced)), source_offset(misplaced))
    for node in lists:
        if not source.is_implied(node) and source.is_misread(node):
            raise RefusedCode(MISREAD.format(code=shown_code(text, node)), source_offset(node))
