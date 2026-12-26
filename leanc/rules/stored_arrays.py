from __future__ import annotations

from collections.abc import Collection, Iterable, Iterator
from dataclasses import dataclass, field
from itertools import permutations
from typing import Any

from leanc.lang.clang_ast import FUNCTION_DECL, RECORD_DECL
from leanc.rules.array_flows import (
    ARRAY, CHECKED_CALL, FIRST_MEMBER, MEMORY, NOT_A_STRUCT, RESULT, TEXTS_IN_MEMORY, Origins, flow, from_a_first_member, holders_of, is_from_memory,
    slot, through_a_pointer,
)
from leanc.rules.array_indexes import UNION, TextArrays
from leanc.rules.c_names import LIBC_NAMES
from leanc.rules.clang_nodes import CALL, REFERENCE, called_function, nodes
from leanc.rules.clang_tree import FIELD_DECL, RefusedCode, Wrap, children, end_offset, source_offset, without_casts
from leanc.rules.inserted_checks import CHECKED_VALUE, INSERTED_PREFIX, copied
from leanc.rules.object_lifetimes import COMPOUND_LITERAL, Kept, declared_in
from leanc.rules.pointer_sources import OTHER_TYPE, PointerVariables, Source, is_a_pointer, sources, table_of
from leanc.rules.stored_pointers import (
    holder_of, initialisers, is_a_copy, is_a_place_without_an_array, is_static, moved_pointers, points_to_an_object, stored_pointers,
)

__all__ = [
    "APPENDING", "ELEMENT_FITS", "PROTOTYPES", "StoredArrays", "flows_between_types", "function_pointer_flows", "prototype", "stored_before_the_start",
]

DECLARATION, RETURN, AS_A_PLACE, NOTHING, LOST = "DeclStmt", "ReturnStmt", "(const char *)", ("0", "0"), "~0ul"
ARRAY_STORED, POINTER_MOVED, ELEMENT_FITS = "__VERIFIER_array_stored", "__VERIFIER_pointer_moved", "__VERIFIER_element_fits"
STORED_AT_THE_START = "\n__attribute__((constructor)) static void __VERIFIER_stored_at_the_start{number}(void) {{ {declared}{code}}}\n"
APPENDING = frozenset({"strcat", "strncat"})
APPENDS_THROUGH_A_POINTER = (
    "`{name}` is used as a value, and the program keeps or passes on pointers to member arrays in ways in which Lean C cannot see where "
    "{name}() ends then; write a function that calls {name}() by its name and use that one"
)
_PLACE, _SIZE = "const char *", "unsigned long"
PROTOTYPES = {
    ARRAY_STORED: ("void", _PLACE, _PLACE, _SIZE, _PLACE, _SIZE, _SIZE, "_Bool"),
    POINTER_MOVED: ("void", _PLACE, _PLACE, _SIZE),
}


def prototype(name: str, kinds: tuple[str, ...]) -> str:
    result, *given = kinds
    return f"{result} {name}({', '.join(given)}); "


def _functions_used_as_values(root: dict) -> dict[str, dict]:
    calls = [node for node in nodes(root) if node["kind"] == CALL and called_function(node) is not None]
    called = {id(without_casts(children(call)[0])) for call in calls}
    references = (node for node in nodes(root) if node["kind"] == REFERENCE and id(node) not in called)
    return {node["referencedDecl"]["name"]: node for node in references if node["referencedDecl"]["kind"] == FUNCTION_DECL}


def _types_of_one_place(node: dict, texts: TextArrays) -> list[dict]:
    if node["kind"] == RECORD_DECL and node.get("tagUsed") == UNION:
        return [part for part in children(node) if part["kind"] == FIELD_DECL and points_to_an_object(part)]
    if node.get("castKind") != OTHER_TYPE:
        return []
    kept = [{"type": {"qualType": texts.pointed_to(pointer)}} for pointer in (node, *children(node))]
    return kept if all(map(points_to_an_object, kept)) else []


def flows_between_types(root: dict, texts: TextArrays) -> Iterator[str]:
    origins = Origins(root, PointerVariables(), texts)
    for node in nodes(root):
        yield from (flow(one, other) for one, other in permutations(set(map(origins.memory, _types_of_one_place(node, texts))), 2))


def function_pointer_flows(root: dict, texts: TextArrays, followed: Collection[str]) -> Iterator[str]:
    used = _functions_used_as_values(root)
    for name in APPENDING & used.keys():
        if TEXTS_IN_MEMORY in followed:
            raise RefusedCode(APPENDS_THROUGH_A_POINTER.format(name=name), source_offset(used[name]))
        yield flow(TEXTS_IN_MEMORY, CHECKED_CALL)
    used = used.keys() - LIBC_NAMES
    for function in (node for node in nodes(root) if used and node["kind"] == FUNCTION_DECL and node["name"] in used):
        name, origins = function["name"], Origins(function, PointerVariables(), texts)
        for at, parameter in enumerate(origins.declared):
            if is_a_pointer(parameter):
                yield flow(origins.memory(parameter), slot(name, at))
        yield flow(slot(name, RESULT), through_a_pointer(name))
        yield from (flow(through_a_pointer(name), memory) for memory in MEMORY)


def _kinds(origins: Origins, read: list[Source], places: Collection[str], followed: Collection[str]) -> tuple[str, str]:
    may_start_a_struct = FIRST_MEMBER in places or any(from_a_first_member(place) in followed for place in places)
    kind = NOT_A_STRUCT if any(map(origins.passes_a_struct, read)) else origins.one_kind_of(read)
    return kind, f"{may_start_a_struct:d}"


def _constant_arrays(origins: Origins, value: dict, followed: Collection[str]) -> Iterator[tuple[str, ...]]:
    spelled = origins.texts.arrays.on_one_line
    for source in sources(value):
        if not origins.names_an_array(source):
            if is_a_place_without_an_array(source):
                yield f"{AS_A_PLACE}({spelled(value)})", *NOTHING, *NOTHING, origins.kind(value), NOTHING[0]
            continue
        table = next(filter(origins.names_an_array, table_of(source.array)), None) if source.is_a_row else source
        named = [spelled(part.array) for part in (source, table) if part is not None]
        sizes = [part for array in named for part in (f"{AS_A_PLACE}&({array})[0]", copied(f"sizeof({array})"))]
        yield f"{AS_A_PLACE}({spelled(value)})", *sizes, *(NOTHING if table is None else ()), *_kinds(origins, [source], origins.of([source]), followed)


def _stored_by_initialisers(origins: Origins, declarations: Iterable[dict], followed: Collection[str], flows: set[str]) -> str:
    code = ""
    for value in (value for declaration in declarations for value in initialisers(declaration)):
        arrays, memory = list(_constant_arrays(origins, value, followed)), origins.memory(value)
        flows.update(flow(ARRAY, memory) for _ in filter(origins.names_an_array, sources(value)))
        code += "".join(f"{ARRAY_STORED}({', '.join(given)}); " for given in arrays if memory in followed)
    return code


def stored_before_the_start(root: dict, texts: TextArrays, followed: Collection[str], flows: set[str]) -> Iterator[Wrap]:
    code = _stored_by_initialisers(Origins(root, PointerVariables(), texts), children(root), followed, flows)
    if code:
        end = len(texts.arrays.data)
        yield Wrap(end, end, STORED_AT_THE_START.format(number=end, declared=prototype(ARRAY_STORED, PROTOTYPES[ARRAY_STORED]), code=code), "")


@dataclass
class StoredArrays:
    function: Any
    flows: set[str] = field(default_factory=set)
    parameters: list[Wrap] = field(default_factory=list)
    held: dict[str, Any] = field(default_factory=dict)

    @property
    def origins(self) -> Origins:
        return self.function.origins

    @property
    def code(self) -> dict:
        return self.origins.function

    def store(self, pointer: dict, place: str, given: Iterable[str], places: Collection[str] | None = None) -> str:
        read = list(sources(pointer))
        kind, may_start_a_struct = _kinds(self.origins, read, self.origins.of(read) if places is None else places, self.function.followed)
        kind = kind if any(map(self.function.is_followed, read)) or places else self.origins.kind(pointer)
        return self.function.call(ARRAY_STORED, f"{AS_A_PLACE}{place}", *given, kind, may_start_a_struct)

    def is_noted(self, pointer: dict) -> bool:
        return self.origins.memory(pointer) in self.function.followed

    def check(self, assumed: Collection[int]) -> None:
        kept = self.function.pointers.blocks
        for pointer in (*stored_pointers(self.code, kept), *self.lost_on_the_way()):
            if id(pointer) not in assumed:
                self.keep(pointer)
        for move in moved_pointers(self.code, kept):
            if self.is_noted(move) and id(move) not in assumed:
                self.move(move)
        for statement in nodes(self.code):
            static = filter(is_static, children(statement) if statement["kind"] == DECLARATION else ())
            if stored := _stored_by_initialisers(self.origins, static, self.function.followed, self.flows):
                self.function.called.add(ARRAY_STORED)
                self.function.declarations.append(Wrap(end_offset(statement), end_offset(statement), "", f" {stored.rstrip()}"))
        self.parameters += self.kept_parameters()

    def taken(self, place: str, at: int) -> str:
        parameter = self.origins.declared[at]
        value = f"{AS_A_PLACE}{parameter['name']}" if is_from_memory(place, self.function.followed) else NOTHING[0]
        return f"{self.function.taken(place, at, value)}; "

    def lost_pointer(self, source: Source, ends: list[Any]) -> Wrap:
        names = [variable.name for end in ends for variable in end.variables]
        first, spelled = names[0], self.function.type_of_a_cast(source.node)
        kept = "".join([*(f"{start} = {first}, " for start in names[2::2]), *(f"{size} = {LOST}, " for size in names[1::2])])
        return Wrap(source_offset(source.node), end_offset(source.node), f"({first} = {AS_A_PLACE}(", f"), {kept}({spelled}){first})")

    def is_lost_on_the_way(self, argument: dict) -> bool:
        return is_a_pointer(argument) and any(map(self.origins.passes_a_struct, sources(argument)))

    def lost_on_the_way(self) -> Iterator[dict]:
        for node in nodes(self.code):
            name = called_function(node) if node["kind"] == CALL else None
            handed = [(slot(name, at), argument) for at, argument in enumerate(children(node)[1:] if name not in LIBC_NAMES | {None} else ())]
            for place, pointer in handed or [(self.origins.result, value) for value in children(node) if node["kind"] == RETURN]:
                if self.is_lost_on_the_way(pointer):
                    self.flows.add(flow(self.origins.memory(pointer), place))
                    yield pointer

    def is_news(self, source: Source, is_a_copy: bool) -> bool:
        if self.function.is_known(source):
            return True
        return not is_a_copy if self.function.may_be_lost(source) else is_a_place_without_an_array(source)

    def keep(self, pointer: dict) -> None:
        function, read, memory = self.function, list(sources(pointer)), self.origins.memory(pointer)
        self.flows.update(flow(origin, memory) for origin in self.origins.of(read) - {memory})
        copied_whole = is_a_copy(pointer, function.pointers.blocks)
        if memory in function.followed and any(self.is_news(one, copied_whole) for one in read):
            end = function.new_end()
            if any(node["kind"] == COMPOUND_LITERAL for node in nodes(pointer)):
                self.keep_beside_a_literal(pointer, read, end)
            else:
                function.keep(pointer, read, end, self.store(pointer, CHECKED_VALUE, (variable.name for variable in end.variables)))

    def keep_beside_a_literal(self, pointer: dict, read: list[Source], end: Any) -> None:
        function, value = self.function, Kept(self.function.declared_type(pointer), f"{CHECKED_VALUE}{end.number}")
        function.follow(read, end)
        function.declarations.append(declared_in(function.block_of(pointer), "".join(f"{kept.declared}; " for kept in (*end.variables, value))))
        started = "".join(f"{kept.name} = {kept.value}, " for kept in end.variables)
        stored = self.store(pointer, value.name, (kept.name for kept in end.variables))
        function.calls.append(Wrap(source_offset(pointer), end_offset(pointer), f"({started}{value.name} = (", f"), {stored}, {value.name})"))

    def move(self, moved: dict) -> None:
        function, number, kind = self.function, self.function.next_number(), self.function.declared_type(moved)
        place, before, pointer = f"{INSERTED_PREFIX}pointer{number}", f"{INSERTED_PREFIX}before{number}", children(moved)[0]
        noted = function.call(POINTER_MOVED, f"{AS_A_PLACE}{before}", f"{AS_A_PLACE}*{place}", self.origins.kind(moved))
        opening = f"({{ {kind} *{place}; {kind} {before}; {kind} {CHECKED_VALUE} = ("
        function.calls += (
            Wrap(source_offset(moved), end_offset(moved), opening, f"); {noted}; {CHECKED_VALUE}; }})"),
            Wrap(source_offset(pointer), end_offset(pointer), f"(*({place} = &(", f"), {before} = *{place}, {place}))"),
        )

    def kept_parameters(self) -> Iterator[Wrap]:
        function = self.function
        for at, parameter in enumerate(self.origins.declared):
            if "name" in parameter and is_a_pointer(parameter) and parameter["id"] not in function.pointers.blocks:
                place, memory = self.origins.parameter(at), self.origins.memory(parameter)
                self.flows.add(flow(place, memory))
                if memory in function.followed and function.is_taken(place):
                    given = (variable.value for variable in function.taken_ends(function.new_end()))
                    stored = self.store(parameter, parameter["name"], given, {place})
                    yield declared_in(function.blocks[0], f"{self.taken(place, at)}{stored}; ")

    def returned(self, pointer: dict, end: Any) -> str:
        is_noted = through_a_pointer(self.code["name"]) in self.function.followed
        return f"; {self.store(pointer, CHECKED_VALUE, (variable.name for variable in end.variables))}" if is_noted else ""

    def may_have_a_lost_holder(self, source: Source) -> bool:
        holders = self.origins.behind(source, self.origins.variables).holders
        return any(is_from_memory(place, self.function.followed) for place in holders)

    def hold(self, source: Source) -> None:
        if source.array is not None and source.node["id"] not in self.held and self.may_have_a_lost_holder(source):
            self.held[source.node["id"]] = end = self.function.new_end()
            self.function.follow(holders_of(source), end)
            declared = "".join(f"{kept.declared} = {kept.value}; " for kept in end.variables)
            self.function.declarations.append(declared_in(self.function.blocks[0], declared))

    def without_a_table(self, source: Source, array: str, sizes: Iterable[str]) -> str:
        if source.node["id"] not in self.held:
            return ""
        function, end, kind = self.function, self.held[source.node["id"]], self.origins.kind(holder_of(source.array))
        start, _, table, rows = (variable.value for variable in function.taken_ends(end))
        is_inside = function.found(end, None, kind, function.call(ELEMENT_FITS, array, start, table, rows, "1"))
        return f"({is_inside} ? (void)0 : (void)({''.join(f'{size} = ' for size in sizes)}0ul)), "
