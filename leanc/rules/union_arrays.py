from __future__ import annotations

import re
from collections.abc import Iterator, Mapping
from dataclasses import dataclass, field, replace
from functools import reduce

from leanc.rules.c_text import LITERAL, without_directives
from leanc.rules.clang_tree import (
    BIT_FIELD_MARK, INITIALISER_LIST, INT, RECORD_DECL, RefusedCode, Wrap, children, end_offset, has_source, hidden_definitions, nodes, shortened, source_offset,
    spelled_type,
)
from leanc.rules.declared_types import POINTER, POINTER_SIZE, RECORDS, UNKNOWN_POINTER, DeclaredTypes, is_a_definition, members, rounded_up
from leanc.rules.initialisers import DESIGNATOR_STARTS, INITIALISED_MEMBER_OF_A_UNION, OPEN, without_digraphs
from leanc.rules.inserted_checks import INSERTED_PREFIX
from leanc.rules.memory_places import STRING_LITERAL
from leanc.rules.retyped_pointers import NamedUnions, PointerReads, listed_pointers, pointer_reads

__all__ = ["ADDED_MEMBER", "CAST", "MARK_OF_AN_ADDED_RECORD", "MISREAD_UNION", "NO_END", "START_OF_A_STRUCT", "UnionText", "UnionTexts", "union_texts"]

ADDED_MEMBER = f"{INSERTED_PREFIX}union_"
MARK_OF_AN_ADDED_RECORD, START_OF_A_STRUCT = f"{ADDED_MEMBER}mark_", f"{ADDED_MEMBER}start_"
ROOM, ALIGNMENT, LONGEST_FIRST, PART = (f"{ADDED_MEMBER}{name}_" for name in ("room", "alignment", "longest", "part"))
INSIDE, HIDDEN = "of_", "at_"
UNION, ENUM, CLOSE, CAST_TO_A_UNION = "union", "enum ", "}", "ToUnion"
PACKED, PACKED_BY_A_PRAGMA, ALIGNED = "PackedAttr", "MaxFieldAlignmentAttr", "AlignedAttr"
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


def _declared_together(record: dict) -> dict[int, list[dict]]:
    declared: dict[int, list[dict]] = {}
    for member in members(record):
        declared.setdefault(source_offset(member), []).append(member)
    return declared


def _is_a_union(record: dict) -> bool:
    return record["tagUsed"] == UNION


def _has(record: dict, *attributes: str) -> bool:
    return any(part["kind"] in attributes for part in children(record))


def _leads_to_a_record(pointer: str) -> bool:
    return pointer.startswith(RECORDS) and pointer.endswith(POINTER)


def _room_for_numbers(size: int, name: str) -> str:
    room = f"char {ROOM}{name}[{rounded_up(size, POINTER_SIZE)}]; long {ALIGNMENT}{name};"
    return f"{UNION} {{ {room} char {MARK_OF_AN_ADDED_RECORD}{name}; }};"


@dataclass(frozen=True)
class UnionText:
    apart: tuple[Wrap, ...]
    pointers: frozenset[str] = frozenset()
    beside_pointers: tuple[Wrap, ...] | None = None

    def beside(self, reads: PointerReads) -> tuple[Wrap, ...]:
        return self.apart if self.beside_pointers is None or not reads.leave_the_names_of(self.pointers) else self.beside_pointers


@dataclass(frozen=True)
class _MemberApart:
    designator: str = ""
    pointers: frozenset[str] = frozenset()
    is_apart_beside_pointers: bool | None = None

    def braces(self, begin: int, end: int) -> UnionText:
        beside = None if self.is_apart_beside_pointers is None else (Wrap(begin, end, OPEN, CLOSE),) * self.is_apart_beside_pointers
        return UnionText((Wrap(begin, end, f"{OPEN}{self.designator}", CLOSE),), self.pointers, beside)


@dataclass(frozen=True)
class UnionTexts:
    unions: tuple[UnionText, ...] = ()
    reads: PointerReads = PointerReads()

    @property
    def pointers(self) -> frozenset[str]:
        return frozenset(listed_pointers(union.pointers) for union in self.unions if union.beside_pointers is not None)

    def beside(self, reads: PointerReads) -> list[Wrap]:
        around: dict[tuple[int, int], Wrap] = {}
        for wrap in (wrap for union in self.unions for wrap in union.beside(reads)):
            outer = around.get((wrap.begin, wrap.end), replace(wrap, opening="", closing=""))
            around[wrap.begin, wrap.end] = replace(outer, opening=f"{outer.opening}{wrap.opening}", closing=f"{wrap.closing}{outer.closing}")
        return list(around.values())


@dataclass
class _Unit:
    types: DeclaredTypes
    code: str
    members_apart: dict[str, _MemberApart] = field(default_factory=dict)
    named: NamedUnions = field(default_factory=NamedUnions)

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

    def _is_elided(self, value: dict) -> bool:
        is_written = value["kind"] == INITIALISER_LIST and has_source(value)
        return is_written and not self.code.startswith((OPEN, *DESIGNATOR_STARTS), source_offset(value))

    def _member_apart(self, initialiser: dict) -> _MemberApart | None:
        return self.members_apart.get(initialiser.get(INITIALISED_MEMBER_OF_A_UNION, {}).get("id"))

    def _leads_to_a_union(self, value: dict) -> bool:
        return self._is_elided(value) and (self._member_apart(value) is not None or any(map(self._leads_to_a_union, children(value))))

    def _is_named(self, initialiser: dict, value: int) -> bool:
        begin = source_offset(initialiser)
        starts_with_a_name = any(self.code.startswith(DESIGNATOR_STARTS, place) for place in (begin, value))
        return starts_with_a_name or (self.code.startswith(OPEN, begin) and bool(self.code[begin + 1 : value].strip()))

    def _with_the_braces_of_a_string(self, initialiser: dict, value: dict) -> tuple[int, int]:
        begin, end = source_offset(value), end_offset(value)
        opened = len(self.code[:begin].rstrip()) - 1
        is_in_braces = value["kind"] == STRING_LITERAL and self.code[opened] == OPEN and opened > source_offset(initialiser)
        return (opened, self.code.index(CLOSE, end) + 1) if is_in_braces else (begin, end)

    def braces_in(self, initialiser: dict) -> Iterator[UnionText]:
        apart = self._member_apart(initialiser)
        for value in filter(has_source, children(initialiser)):
            begin, end = self._with_the_braces_of_a_string(initialiser, value)
            if apart and not self._is_named(initialiser, begin):
                yield apart.braces(begin, end)
            if (apart and self._is_elided(value)) or self._leads_to_a_union(value):
                yield UnionText((Wrap(begin, end, OPEN, CLOSE),))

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

    def read_a_union(self, union: dict) -> UnionText | None:
        held = self.types.held_by_the_members(union)
        pointers, has_arrays = frozenset().union(*(part.pointers for part in held)), any(part.arrays for part in held)
        if not has_arrays and not pointers:
            return None
        is_packed = _has(union, PACKED_BY_A_PRAGMA)
        may_be_shown = not is_packed and UNKNOWN_POINTER not in pointers and not any(part.arrays_of_pointers for part in held)
        longest = self.longest_member_first(union) if pointers else ""
        if may_be_shown:
            self.name_the_pointers(union, pointers)
        apart, beside = [], []
        for begin, together in _declared_together(union).items():
            name = self.name_in_the_union(together[0]) + "_packed" * is_packed
            wrap = self.set_apart(begin, name, "" if is_packed else self.room_of_bit_fields(together, name))
            is_apart_beside_pointers = has_arrays and not all(map(self._holds_only_pointers, together))
            for member in together:
                designator = f".{member.get('name')} = " if longest and not apart else ""
                self.members_apart[member["id"]] = _MemberApart(designator, pointers, is_apart_beside_pointers if may_be_shown else None)
            if is_apart_beside_pointers:
                start = self.pointers_beside(together[0])
                beside.append(replace(wrap, closing=f"{wrap.closing} struct {{ {start} }} {START_OF_A_STRUCT}{name};") if start else wrap)
            apart.append(wrap if apart else replace(wrap, opening=f"{wrap.opening}{longest}"))
        return UnionText(tuple(apart), pointers, tuple(beside) if may_be_shown else None)

    def name_the_pointers(self, union: dict, pointers: frozenset[str]) -> None:
        self.named.ids.add(union["id"])
        for member in self.types.second_pointers(union) if len(pointers) > 1 else ():
            self.named.second_pointers[member].add(listed_pointers(pointers))
        size = self.types.layout_of(union)
        for member in members(union):
            layout = self.types.layout(member)
            is_short = size is None or layout is None or layout.size < size.size
            if is_short and any(map(_leads_to_a_record, self.types.held(member).pointers)):
                self.named.open_links.add(member["id"])

    def set_apart(self, begin: int, name: str, room: str = "") -> Wrap:
        return Wrap(begin, self.end_of_the_declaration(begin), f"{UNION} {{ ", f"{room} char {MARK_OF_AN_ADDED_RECORD}{name}; }};")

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


def union_texts(root: dict, text: str) -> UnionTexts:
    code = without_directives(without_digraphs(text.encode("utf-8").decode("latin-1")))
    unit = _Unit(DeclaredTypes(root, code), code)
    written = list(nodes(root))
    unions = {node["id"]: unit.read_a_union(node) for node in written if is_a_definition(node) and _is_a_union(node)}
    apart = {union: read for union, read in unions.items() if read is not None}
    hidden = [wrap for begin, _ in hidden_definitions(root, code) if code.startswith(UNION, begin) for wrap in unit.read_a_hidden_union(begin)]
    shown = {member["id"] for node in written if node["kind"] == RECORD_DECL for member in members(node)}
    lists = [node for node in written if node["kind"] == INITIALISER_LIST]
    initialised = {node[INITIALISED_MEMBER_OF_A_UNION].get("id") for node in lists if INITIALISED_MEMBER_OF_A_UNION in node}
    unit.members_apart.update(dict.fromkeys(initialised - shown, _MemberApart()))
    for cast in (node for node in written if node.get("castKind") == CAST_TO_A_UNION):
        unit.refuse_a_cast(cast, apart)
    braces = [brace for node in lists for brace in unit.braces_in(node)]
    return UnionTexts((*apart.values(), *([UnionText(tuple(hidden))] if hidden else []), *braces), pointer_reads(unit.types, unit.named))
