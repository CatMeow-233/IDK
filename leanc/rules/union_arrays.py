from __future__ import annotations

import re
from collections.abc import Collection, Iterator, Mapping
from dataclasses import dataclass, replace
from functools import reduce

from leanc.rules.c_text import LITERAL, without_directives
from leanc.rules.clang_nodes import CALL, PARAMETER_DECL, is_automatic
from leanc.rules.clang_tree import (
    BIT_FIELD_MARK, INITIALISER_LIST, INT, RECORD_DECL, RefusedCode, Wrap, children, end_offset, has_source, hidden_definitions, nodes, shortened, source_offset,
    spelled_type,
)
from leanc.rules.declared_types import POINTER_SIZE, UNKNOWN_POINTER, DeclaredTypes, is_a_definition, members, rounded_up
from leanc.rules.initialisers import DESIGNATOR_STARTS, INITIALISED_MEMBER_OF_A_UNION, OPEN, without_digraphs
from leanc.rules.inserted_checks import INSERTED_PREFIX
from leanc.rules.library_models import MOVING_ALLOCATOR
from leanc.rules.memory_places import STRING_LITERAL
from leanc.rules.pointer_bytes import library_name
from leanc.rules.retyped_pointers import PointerReads, pointers_beside_others, pointers_between_units, pointers_read_as_others

__all__ = ["ADDED_MEMBER", "CAST", "MARK_OF_AN_ADDED_RECORD", "MISREAD_UNION", "NO_END", "START_OF_A_STRUCT", "UnionText", "UnionTexts", "union_texts"]

ADDED_MEMBER = f"{INSERTED_PREFIX}union_"
MARK_OF_AN_ADDED_RECORD, START_OF_A_STRUCT = f"{ADDED_MEMBER}mark_", f"{ADDED_MEMBER}start_"
ROOM, ALIGNMENT, LONGEST_FIRST, PART = (f"{ADDED_MEMBER}{name}_" for name in ("room", "alignment", "longest", "part"))
INSIDE, HIDDEN = "of_", "at_"
UNION, ENUM, CLOSE, DESIGNATED, CAST_TO_A_UNION = "union", "enum ", "}", ("=", ":"), "ToUnion"
PACKED, PACKED_BY_A_PRAGMA, ALIGNED = "PackedAttr", "MaxFieldAlignmentAttr", "AlignedAttr"
BLOCKS_WITH_OPEN_BYTES = frozenset({"malloc", MOVING_ALLOCATOR})
MISREAD_UNION = (
    "CBMC can read a wrong value from a union that has an array, or pointers of different types, among its members, and Lean C could not set these "
    "members apart; define the union type and the types of its members on their own first, not inside an expression or a parameter list, give each "
    "member a declaration of its own, and give an aligned member a size that is a multiple of its alignment"
)
CAST = (
    "CBMC cannot convert `{code}`: Lean C sets the members of this union apart in the copy that CBMC reads; name the member instead, as in "
    "`({union}){{.{member} = ...}}`"
)
NO_END = "the end of the declaration `{code}` cannot be found; write a `;` behind it"
_DECLARATION_TOKEN_RE = re.compile(rf"{LITERAL}|(?P<open>[({{[])|(?P<close>[)}}\]])|(?P<end>;)")
_NEXT_RE = re.compile(r"[\s;]*")
_ONLY_ZEROS_RE = re.compile(r"[{}0\s]*")


def _declared_together(record: dict) -> dict[int, list[dict]]:
    declared: dict[int, list[dict]] = {}
    for member in members(record):
        declared.setdefault(source_offset(member), []).append(member)
    return declared


def _is_a_union(record: dict) -> bool:
    return record["tagUsed"] == UNION


def _has(record: dict, *attributes: str) -> bool:
    return any(part["kind"] in attributes for part in children(record))


def _room_for_numbers(size: int, name: str) -> str:
    room = f"char {ROOM}{name}[{rounded_up(size, POINTER_SIZE)}]; long {ALIGNMENT}{name};"
    return f"{UNION} {{ {room} char {MARK_OF_AN_ADDED_RECORD}{name} : 1; }};"


@dataclass(frozen=True)
class UnionText:
    apart: tuple[Wrap, ...]
    pointers: frozenset[str] = frozenset()
    beside_pointers: tuple[Wrap, ...] | None = None

    def beside(self, reads: PointerReads) -> tuple[Wrap, ...]:
        return self.apart if self.beside_pointers is None or not reads.leave_the_names_of(self.pointers) else self.beside_pointers


@dataclass(frozen=True)
class UnionTexts:
    unions: tuple[UnionText, ...] = ()
    reads: PointerReads = PointerReads()

    @property
    def pointers(self) -> frozenset[str]:
        return frozenset().union(*(union.pointers for union in self.unions if union.beside_pointers is not None))

    def beside(self, reads: PointerReads) -> tuple[Wrap, ...]:
        return tuple(wrap for union in self.unions for wrap in union.beside(reads))


@dataclass
class _Unit:
    types: DeclaredTypes
    code: str

    def written(self, begin: int, end: int) -> str:
        return " ".join(self.code[begin:end].encode("latin-1").decode("utf-8").split())

    def end_of_the_declaration(self, begin: int) -> int:
        depth = 0
        for token in _DECLARATION_TOKEN_RE.finditer(self.code, begin):
            depth += (token["open"] is not None) - (token["close"] is not None)
            if depth < 0:
                break
            if token["end"] and depth == 0:
                return token.end()
        raise RefusedCode(NO_END.format(code=shortened(self.code[begin:])), begin)

    def name_in_the_union(self, member: dict) -> str:
        if member.get("name"):
            return member["name"]
        record = self.types.meaning(member).record
        inside = next(filter(None, map(self.name_in_the_union, members(record) if record else ())), "")
        return f"{INSIDE}{inside}"

    def _is_a_pointer(self, member: dict) -> bool:
        is_an_array, pointer, *_ = self.types.meaning(member)
        return bool(pointer) and not is_an_array

    def _holds_only_pointers(self, member: dict) -> bool:
        struct = self.types.meaning(member).record
        parts = [] if struct is None or _is_a_union(struct) else members(struct)
        return self._is_a_pointer(member) or (bool(parts) and all(map(self._is_a_pointer, parts)))

    def pointers_beside(self, member: dict) -> str:
        struct, name = self.types.meaning(member).record, self.name_in_the_union(member)
        if struct is None or _is_a_union(struct) or _has(struct, PACKED, PACKED_BY_A_PRAGMA):
            return ""
        shown, numbers = [], 0
        for begin, together in _declared_together(struct).items():
            if all(map(self._is_a_pointer, together)) and not any(_has(part, ALIGNED) for part in together):
                room = [_room_for_numbers(numbers, f"{name}_{len(shown)}")] if numbers else []
                shown += [*room, self.written(begin, self.end_of_the_declaration(begin))]
                numbers = 0
                continue
            layouts = [self.types.layout(part) for part in together]
            if None in layouts:
                break
            numbers = reduce(lambda at, layout: layout.end(at), layouts, numbers)
        is_marked = any(MARK_OF_AN_ADDED_RECORD in part for part in shown)
        return " ".join(shown if is_marked else [*shown, _room_for_numbers(POINTER_SIZE, name)]) if shown else ""

    def with_its_own_braces(self, initialiser: dict, designator: str = "") -> Iterator[Wrap]:
        for value in filter(has_source, children(initialiser)):
            begin, end = self._with_the_braces_of_a_string(initialiser, value)
            is_named = self.code.startswith(DESIGNATOR_STARTS, begin) or self.code[:begin].rstrip().endswith(DESIGNATED)
            if not is_named:
                inner = 1 if value["kind"] == INITIALISER_LIST and not self.code.startswith(OPEN, begin) else 0
                yield Wrap(begin, end, f"{OPEN}{designator}{OPEN * inner}", CLOSE * (1 + inner))

    def _with_the_braces_of_a_string(self, initialiser: dict, value: dict) -> tuple[int, int]:
        begin, end = source_offset(value), end_offset(value)
        opened = len(self.code[:begin].rstrip()) - 1
        is_in_braces = value["kind"] == STRING_LITERAL and self.code[opened] == OPEN and opened > source_offset(initialiser)
        return (opened, self.code.index(CLOSE, end) + 1) if is_in_braces else (begin, end)

    def longest_member_first(self, union: dict) -> str:
        first, *others = members(union)
        layouts = [(self.types.layout(member), member) for member in (first, *others)]
        if not first.get("name") or None in (layout for layout, _ in layouts):
            return ""
        size = max(layout.size for layout, _ in layouts)
        longest = [(self.types.held(member), member) for layout, member in layouts if layout.size == size]
        with_pointers = [member for held, member in longest if held.pointers]
        shows_numbers_only = any(held.arrays and not held.pointers for held, _ in longest)
        if not with_pointers or shows_numbers_only or with_pointers[0] is first or size % layouts[0][0].alignment:
            return ""
        return self.types.written_out(with_pointers[0], f"{LONGEST_FIRST}{self.name_in_the_union(with_pointers[0])}", PART) + " "

    def read_a_union(self, union: dict, initialisers: dict[str, list[dict]]) -> UnionText | None:
        held = self.types.held_by_the_members(union)
        with_pointers = [part.pointers for part in held if part.pointers]
        pointers, has_arrays = frozenset().union(*with_pointers), any(part.arrays for part in held)
        if not has_arrays and not pointers:
            return None
        is_packed = _has(union, PACKED_BY_A_PRAGMA)
        longest = self.longest_member_first(union) if pointers else ""
        apart, beside = [], []
        for begin, together in _declared_together(union).items():
            name = self.name_in_the_union(together[0]) + "_packed" * is_packed
            wrap = self.set_apart(begin, name, "" if is_packed else self.room_of_bit_fields(together, name))
            values = [(member, value) for member in together for value in initialisers.get(member["id"], ())]
            braces = [brace for _, value in values for brace in self.with_its_own_braces(value)]
            if longest and not apart:
                named = [brace for member, value in values for brace in self.with_its_own_braces(value, f".{member.get('name')} = ")]
                apart += [replace(wrap, opening=f"{wrap.opening}{longest}"), *named]
            else:
                apart += [wrap, *braces]
            if has_arrays and not all(map(self._holds_only_pointers, together)):
                start = self.pointers_beside(together[0])
                beside += [replace(wrap, closing=f"{wrap.closing} struct {{ {start} }} {START_OF_A_STRUCT}{name};") if start else wrap, *braces]
        are_apart = UNKNOWN_POINTER not in pointers and 1 in (len(pointers), len(with_pointers))
        may_be_shown = are_apart and not is_packed and not any(part.arrays_of_pointers for part in held)
        return UnionText(tuple(apart), pointers, tuple(beside) if may_be_shown else None)

    def set_apart(self, begin: int, name: str, room: str = "") -> Wrap:
        return Wrap(begin, self.end_of_the_declaration(begin), f"{UNION} {{ ", f"{room} char {MARK_OF_AN_ADDED_RECORD}{name} : 1; }};")

    def room_of_bit_fields(self, together: list[dict], name: str) -> str:
        number = self.types.meaning(together[0]).number
        declared = INT.name if number.startswith(ENUM) else number
        return f" {declared} {ROOM}{name};" if any(member.get(BIT_FIELD_MARK) for member in together) else ""

    def read_a_hidden_union(self, begin: int) -> list[Wrap]:
        found, end = [], self.code.index(OPEN, begin) + 1
        while not self.code.startswith(CLOSE, begin := _NEXT_RE.match(self.code, end).end()):
            found.append(self.set_apart(begin, f"{HIDDEN}{len(found)}"))
            end = found[-1].end
        return found

    def refuse_a_cast(self, cast: dict, unions: Mapping[str, UnionText]) -> None:
        union, [operand] = self.types.meaning(cast).record, children(cast)
        if union is not None and union["id"] not in unions:
            return
        named = members(union) if union else []
        member = next((member["name"] for member in named if spelled_type(member["type"]) == spelled_type(operand["type"])), "member")
        code = shortened(self.written(source_offset(cast), end_offset(cast)))
        raise RefusedCode(CAST.format(code=code, member=member, union=cast["type"]["qualType"]), source_offset(cast))

    def holds_a_union(self, node: dict, unions: Collection[str]) -> bool:
        record = self.types.meaning(node).record
        return record is not None and (record["id"] in unions or any(self.holds_a_union(member, unions) for member in members(record)))

    def starts_open(self, node: dict, unions: Collection[str]) -> bool:
        if node["kind"] == CALL:
            return library_name(node) in BLOCKS_WITH_OPEN_BYTES
        if node["kind"] == PARAMETER_DECL or not is_automatic(node) or not self.holds_a_union(node, unions):
            return False
        start = next((part for part in children(node) if part["kind"] == INITIALISER_LIST), None)
        return "init" not in node or (start is not None and _ONLY_ZEROS_RE.fullmatch(self.code, source_offset(start), end_offset(start)) is None)


def union_texts(root: dict, text: str) -> UnionTexts:
    code = without_directives(without_digraphs(text.encode("utf-8").decode("latin-1")))
    unit = _Unit(DeclaredTypes(root, code), code)
    written = list(nodes(root))
    initialisers: dict[str, list[dict]] = {}
    for node in written:
        if node["kind"] == INITIALISER_LIST and INITIALISED_MEMBER_OF_A_UNION in node:
            initialisers.setdefault(node[INITIALISED_MEMBER_OF_A_UNION].get("id"), []).append(node)
    unions = {node["id"]: unit.read_a_union(node, initialisers) for node in written if is_a_definition(node) and _is_a_union(node)}
    apart = {union: read for union, read in unions.items() if read is not None}
    hidden = [wrap for begin, _ in hidden_definitions(root, code) if code.startswith(UNION, begin) for wrap in unit.read_a_hidden_union(begin)]
    shown = {member["id"] for node in written if node["kind"] == RECORD_DECL for member in members(node)}
    hidden += [brace for member, values in initialisers.items() if member not in shown for value in values for brace in unit.with_its_own_braces(value)]
    for cast in (node for node in written if node.get("castKind") == CAST_TO_A_UNION):
        unit.refuse_a_cast(cast, apart)
    texts = [*apart.values(), *([UnionText(tuple(hidden))] if hidden else [])]
    start_open = frozenset(library_name(node) if node["kind"] == CALL else node["name"] for node in written if unit.starts_open(node, apart))
    beside, between = pointers_beside_others(written, unit.types, initialisers), pointers_between_units(written, unit.types)
    return UnionTexts(tuple(texts), PointerReads(pointers_read_as_others(written, unit.types), beside, between, start_open))
