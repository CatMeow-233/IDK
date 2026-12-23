from __future__ import annotations

import re
from collections.abc import Iterator
from dataclasses import dataclass

from leanc.rules.c_text import LITERAL
from leanc.rules.clang_tree import (
    INITIALISER_LIST, RefusedCode, children, end_offset, has_source, nodes, shown_code, source_offset, spelled_type,
)

__all__ = ["MISPLACED", "MISREAD", "may_initialise_differently", "refuse_misread_initialisers"]

REPLACED_IN_PART = "DesignatedInitUpdateExpr"
INITIALISED_MEMBER_OF_A_UNION = "field"
NO_UNION = ""
OPEN, SEPARATOR, QUOTE, ARRAY_END = "{", ",", '"', "]"
DESIGNATOR_STARTS = (".", "[")
ZERO = "0"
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
_UNION_OR_DESIGNATOR_RE = re.compile(r"(?<![\w$])union(?![\w$])|[{,]\s*[.\[]")
_INITIALISED_RE = re.compile(r"=\s*\{")
_OPENED_RE, _CLOSED_RE = re.compile(r"\)\s*\{"), re.compile(r"\}|\(\s*\{")
_RECORD_WORD_RE = re.compile(r"(?<![\w$])(?:struct|union)(?![\w$])")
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


def _without_digraphs(text: str) -> str:
    for digraph, meaning in DIGRAPHS.items():
        text = text.replace(digraph, meaning)
    return text


def _holds_a_compound_literal(statement: str) -> bool:
    opened = _OPENED_RE.search(statement)
    if opened is None:
        return False
    defines_a_record = _RECORD_WORD_RE.search(statement, opened.end(), statement.rfind(OPEN)) is not None
    return defines_a_record or _CLOSED_RE.search(statement, opened.end()) is not None


def may_initialise_differently(code: str) -> bool:
    plain = _without_digraphs(code)
    if _UNION_OR_DESIGNATOR_RE.search(plain) is None:
        return False
    return _INITIALISED_RE.search(plain) is not None or any(map(_holds_a_compound_literal, plain.split(";")))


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


def _places_a_string_by_position(written: list[_Written]) -> bool:
    first_designator = next((index for index, item in enumerate(written) if item.has_a_designator), len(written))
    return any(QUOTE in item.code and not item.has_a_designator for item in written[first_designator:])


@dataclass(frozen=True)
class _Text:
    code: str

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


def refuse_misread_initialisers(root: dict, text: str) -> None:
    source = _Text(_without_digraphs(text.encode("utf-8").decode("latin-1")))
    lists = [node for node in nodes(root) if node.get("kind") == INITIALISER_LIST]
    for misplaced in filter(None, map(_string_among_characters, lists)):
        raise RefusedCode(MISPLACED.format(code=shown_code(text, misplaced)), source_offset(misplaced))
    for node in lists:
        if not source.is_implied(node) and source.is_misread(node):
            raise RefusedCode(MISREAD.format(code=shown_code(text, node)), source_offset(node))
