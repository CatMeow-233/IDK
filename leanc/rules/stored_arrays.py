from __future__ import annotations

from collections.abc import Collection, Iterable, Iterator
from dataclasses import dataclass, field
from typing import Any

from leanc.lang.clang_ast import FUNCTION_DECL
from leanc.rules.array_check_functions import (
    ARRAY_STORED, CHOSEN_BYTES_FIT, CHOSEN_FITS, ELEMENT_FITS, LENIENT, PART_ROOM, POINTER_MOVED, POINTERS_SEEN_EVERYWHERE, STRICT, prototypes,
)
from leanc.rules.array_flows import (
    ADDED_TO, BYTES_OF_A_STRUCT, CHECKED_CALL, COPIED, LAID_OVER, NOT_A_STRUCT, OF_ANY_KIND, RESULT, WITHOUT_A_CHECK, Origins, flow, holders_of,
    is_an_open_array, is_from_memory, slot, through_a_pointer,
)
from leanc.rules.array_indexes import TextArrays
from leanc.rules.c_names import LIBC_NAMES
from leanc.rules.clang_nodes import CALL, REFERENCE, called_function, nodes
from leanc.rules.clang_tree import RefusedCode, Wrap, children, end_offset, source_offset, without_casts
from leanc.rules.inserted_checks import CHECKED_VALUE, INSERTED_PREFIX, copied
from leanc.rules.pointer_places import MEMORY, MemoryPlaces, argument_through_a_pointer, place_in_memory
from leanc.rules.object_lifetimes import COMPOUND_LITERAL, Kept, declared_in
from leanc.rules.pointer_sources import PointerVariables, Source, is_a_pointer, sources, table_of
from leanc.rules.stored_pointers import (
    GIVE_BACK_AN_ARGUMENT, StoredPointer, holder_of, initialisers, is_a_copy, is_a_place_without_an_array, is_static, may_be_jumped_over, moved_pointers,
    points_to_an_object, stored_pointers,
)

__all__ = [
    "APPENDING", "StoredArrays", "flows_of_a_copy", "function_pointer_flows", "refuse_an_array_in_the_place_of_another", "refuse_structs_as_texts",
    "stored_before_the_start",
]

DECLARATION, RETURN, AS_A_PLACE, NOTHING, LOST = "DeclStmt", "ReturnStmt", "(const char *)", ("0", "0"), "~0ul"
STORED_AT_THE_START = "\n__attribute__((constructor)) static void __VERIFIER_stored_at_the_start{number}(void) {{ {declared}{code}}}\n"
APPENDING = frozenset({"strcat", "strncat"})
COPYING = APPENDING | {"strcpy", "strncpy"}
APPENDS_THROUGH_A_POINTER = (
    "`{name}` is used as a value, and the program keeps or passes on pointers to member arrays in ways in which Lean C cannot see where "
    "{name}() ends then; write a function that calls {name}() by its name and use that one"
)
APPENDS_TO_A_STRUCT = (
    "a pointer to a struct, to a row of a table or to a single member is used as a pointer to characters here, and it can reach strcat() or "
    "strncat(), where Lean C cannot see which array it stands for; name the array of characters itself, for example `person->name` or `names[i]`"
)
APPENDS_TO_AN_OPEN_ARRAY = (
    "the last array of a struct has the length [], [0] or [1] here, and strcat() or strncat() can reach it, but the program also puts such a "
    "struct in front of other data, so Lean C cannot see where the array ends; give the array its length"
)
ARRAYS_GIVEN_AT_ONCE = 16
TOO_MANY_PARAMETERS = (
    f"two arguments of this call whose numbers differ by {ARRAYS_GIVEN_AT_ONCE} point into arrays, and Lean C keeps one of them; "
    f"give the function {ARRAYS_GIVEN_AT_ONCE} parameters at most"
)
IN_A_FILE_SCOPE_LITERAL = (
    "a pointer that the program keeps points into a compound literal at file scope, which no other code can name; "
    "declare the struct as a variable of its own"
)
SKIPPED_START = (
    "a jump can skip the declaration of a static pointer to an array, and Lean C notes the array there; move the declaration to the start of the function"
)


def _functions_used_as_values(root: dict) -> dict[str, dict]:
    calls = [node for node in nodes(root) if node["kind"] == CALL and called_function(node) is not None]
    called = {id(without_casts(children(call)[0])) for call in calls}
    references = (node for node in nodes(root) if node["kind"] == REFERENCE and id(node) not in called)
    return {node["referencedDecl"]["name"]: node for node in references if node["referencedDecl"]["kind"] == FUNCTION_DECL}


def flows_of_a_copy(origins: Origins, name: str | None, arguments: list[dict], *, is_checked: bool) -> Iterator[str]:
    if name in COPYING:
        yield from () if is_checked else (flow(WITHOUT_A_CHECK, COPIED),)
        for argument in arguments[:2]:
            yield from origins.flows(sources(argument), COPIED)


def function_pointer_flows(root: dict, texts: TextArrays, followed: Collection[str]) -> Iterator[str]:
    used = _functions_used_as_values(root)
    if not COPYING.isdisjoint(used):
        yield from (flow(argument_through_a_pointer(at), COPIED) for at in range(2))
    for name in APPENDING & used.keys():
        both = [argument_through_a_pointer(at) for at in range(2)]
        if not followed.isdisjoint(both):
            raise RefusedCode(APPENDS_THROUGH_A_POINTER.format(name=name), source_offset(used[name]))
        yield from (flow(place, end) for place in both for end in (CHECKED_CALL, ADDED_TO))
    if not GIVE_BACK_AN_ARGUMENT.isdisjoint(used):
        yield flow(argument_through_a_pointer(0), MEMORY)
    used = used.keys() - LIBC_NAMES
    for function in (node for node in nodes(root) if used and node["kind"] == FUNCTION_DECL and node["name"] in used):
        name, origins = function["name"], Origins(function, PointerVariables(), texts)
        for at, parameter in enumerate(origins.declared):
            if is_a_pointer(parameter):
                yield flow(argument_through_a_pointer(at), slot(name, at))
        yield from (flow(slot(name, RESULT), through_a_pointer(name)), flow(through_a_pointer(name), MEMORY))


def refuse_structs_as_texts(root: dict, texts: TextArrays, followed: Collection[str]) -> None:
    origins, refused = Origins(root, PointerVariables(), texts), {place for place in followed if place == BYTES_OF_A_STRUCT or is_an_open_array(place)}
    if not refused:
        return
    read_at_once = {id(part) for call in nodes(root) if call["kind"] == CALL for part in children(call) if called_function(call) in LIBC_NAMES - APPENDING}
    for node in nodes(root):
        if is_a_pointer(node) and id(node) not in read_at_once and (found := refused & origins.places(sources(node))):
            raise RefusedCode(APPENDS_TO_A_STRUCT if BYTES_OF_A_STRUCT in found else APPENDS_TO_AN_OPEN_ARRAY, source_offset(node))


def refuse_an_array_in_the_place_of_another(call: dict, given: Collection[int]) -> None:
    if len({at % ARRAYS_GIVEN_AT_ONCE for at in given}) < len(given):
        raise RefusedCode(TOO_MANY_PARAMETERS, source_offset(call))


def _noted_at_the_start(origins: Origins, value: dict) -> Iterator[str]:
    spelled, is_in_a_literal = origins.texts.arrays.on_one_line, any(node["kind"] == COMPOUND_LITERAL for node in nodes(value))
    for source in sources(value):
        if not origins.names_an_array(source) and not is_a_place_without_an_array(source):
            continue
        place = f"{AS_A_PLACE}({spelled(value)})"
        if not origins.names_an_array(source):
            unknown = ", ".join((place, *NOTHING, *NOTHING, origins.kind(value)))
            yield f"{POINTERS_SEEN_EVERYWHERE}(); " if is_in_a_literal else f"{ARRAY_STORED}({unknown}); "
            continue
        if is_in_a_literal:
            raise RefusedCode(IN_A_FILE_SCOPE_LITERAL, source_offset(value))
        table = next(filter(origins.names_an_array, table_of(source.array)), None) if source.is_a_row else source
        named = [spelled(part.array) for part in (source, table) if part is not None]
        sizes = [part for array in named for part in (f"{AS_A_PLACE}&({array})[0]", copied(f"sizeof({array})"))]
        known = ", ".join((place, *sizes, *(NOTHING if table is None else ()), origins.kind_of_the_array(source)))
        yield f"{ARRAY_STORED}({known}); "


def _stored_by_initialisers(origins: Origins, stored: Iterable[StoredPointer], followed: Collection[str], flows: set[str]) -> str:
    code = ""
    for value, places in stored:
        flows.update(origins.kept_at(sources(value), places))
        if not followed.isdisjoint(places):
            code += "".join(_noted_at_the_start(origins, value))
    return code


def stored_before_the_start(root: dict, texts: TextArrays, places: MemoryPlaces, followed: Collection[str], flows: set[str]) -> Iterator[Wrap]:
    stored = (pointer for declaration in children(root) for pointer in initialisers(declaration, places))
    code = _stored_by_initialisers(Origins(root, PointerVariables(), texts), stored, followed, flows)
    if code:
        end = len(texts.arrays.data)
        declared = prototypes([name for name in (ARRAY_STORED, POINTERS_SEEN_EVERYWHERE) if name in code])
        yield Wrap(end, end, STORED_AT_THE_START.format(number=end, declared=declared, code=code), "")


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

    def store(self, pointer: dict, place: str, given: Iterable[str], kind: str | None = None) -> str:
        kinds = {self.origins.kind_of_the_array(source) for source in sources(pointer) if self.function.is_known(source)}
        kind = kind or (kinds.pop() if len(kinds) == 1 else self.origins.kind(pointer))
        return self.function.call(ARRAY_STORED, f"{AS_A_PLACE}{place}", *given, kind)

    def check(self) -> None:
        followed, variables = self.function.followed, self.function.pointers
        for stored in (*stored_pointers(self.code, variables.blocks, self.function.places), *self.lost_on_the_way()):
            self.keep(*stored)
        for move in moved_pointers(self.code, variables.blocks):
            place = place_in_memory(children(move)[0])
            self.flows.update(self.origins.kept_at((), (place,)))
            if place in followed:
                self.move(move)
        for statement in nodes(self.code):
            static = filter(is_static, children(statement) if statement["kind"] == DECLARATION else ())
            kept = (pointer for declaration in static for pointer in initialisers(declaration, self.function.places))
            if stored := _stored_by_initialisers(self.origins, kept, followed, self.flows):
                if may_be_jumped_over(statement, self.function.block_of(statement), self.code):
                    raise RefusedCode(SKIPPED_START, source_offset(statement))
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

    def lost_on_the_way(self) -> Iterator[StoredPointer]:
        for node in nodes(self.code):
            name = called_function(node) if node["kind"] == CALL else None
            handed = [(slot(name, at), argument) for at, argument in enumerate(children(node)[1:] if name not in LIBC_NAMES | {None} else ())]
            for place, pointer in handed or [(self.origins.result, value) for value in children(node) if node["kind"] == RETURN]:
                if self.is_lost_on_the_way(pointer):
                    self.flows.add(flow(MEMORY, place))
                    yield StoredPointer(pointer, {MEMORY})

    def is_news(self, source: Source, is_a_copy: bool) -> bool:
        if self.function.is_known(source):
            return True
        return not is_a_copy if self.function.may_be_lost(source) else is_a_place_without_an_array(source)

    def keep(self, pointer: dict, places: Collection[str]) -> None:
        function, read = self.function, list(sources(pointer))
        self.flows.update(self.origins.kept_at(read, places))
        copied_whole = is_a_copy(pointer, function.pointers)
        if not function.followed.isdisjoint(places) and any(self.is_news(one, copied_whole) for one in read):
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
            if "name" in parameter and points_to_an_object(parameter) and parameter["id"] not in function.pointers.blocks:
                place = self.origins.parameter(at)
                self.flows.add(flow(place, MEMORY))
                if MEMORY in function.followed:
                    is_taken = function.is_taken(place)
                    given = [variable.value for variable in function.taken_ends(function.new_end())] if is_taken else [*NOTHING, *NOTHING]
                    stored = self.store(parameter, parameter["name"], given, self.origins.kind(parameter))
                    yield declared_in(function.blocks[0], f"{self.taken(place, at) if is_taken else ''}{stored}; ")

    def returned(self, pointer: dict, end: Any) -> str:
        is_noted = self.function.is_taken(through_a_pointer(self.code["name"]))
        return f"; {self.store(pointer, CHECKED_VALUE, (variable.name for variable in end.variables))}" if is_noted else ""

    def may_have_a_lost_holder(self, source: Source) -> bool:
        reached, followed = self.origins.behind(source, self.origins.variables), self.function.followed
        return LAID_OVER in reached.places & followed or any(is_from_memory(place, followed) for place in reached.holders)

    def hold(self, source: Source) -> None:
        if source.array is not None and source.node["id"] not in self.held and self.may_have_a_lost_holder(source):
            self.held[source.node["id"]] = end = self.function.new_end()
            self.function.follow(holders_of(source), end)
            declared = "".join(f"{kept.declared} = {kept.value}; " for kept in end.variables)
            self.function.declarations.append(declared_in(self.function.blocks[0], declared))

    def size_of_the_struct(self, source: Source) -> str:
        return copied(f"sizeof(*({self.origins.texts.arrays.on_one_line(holder_of(source.array))}))")

    def stands_for_its_own_struct(self, source: Source) -> bool:
        holders = [self.origins.behind(holder, self.origins.variables) for holder in holders_of(source)]
        return any(holder.passes_a_struct for holder in holders) and not any(holder.is_foreign for holder in holders)

    def lies_in_its_table(self, end: Any, place: str, is_added_to: bool, used: str | None) -> str:
        function, (_, size, table, rows) = self.function, (variable.name for variable in end.variables)
        is_inside = function.call(CHOSEN_FITS, table, place, NOT_A_STRUCT, STRICT if is_added_to else LENIENT, "1")
        if used is not None:
            is_inside = function.call(CHOSEN_BYTES_FIT, table, place, OF_ANY_KIND, used)
        return function.unless_lost(size, "1", function.unless_lost(rows, is_inside, "1"))

    def without_a_table(self, source: Source, array: str, size: str, all_sizes: list[str], own_sizes: list[str]) -> str:
        if source.node["id"] not in self.held:
            return ""
        function, end, kind = self.function, self.held[source.node["id"]], self.origins.kind(holder_of(source.array))
        start, own_size, table, all_rows = (variable.name for variable in end.variables)
        moved = function.call(POINTER_MOVED, start, array, self.origins.kind(source.node))
        outside = "".join([*(f"{name} = 0ul, " for name in all_sizes), *(f"{name} = {function.unless_lost(own_size, size, '0ul')}, " for name in own_sizes)])
        if LAID_OVER in function.followed:
            whole, is_its_own = self.size_of_the_struct(source), f"{self.stands_for_its_own_struct(source):d}"
            room = function.call(PART_ROOM, array, size, start, own_size, table, all_rows, kind, whole, is_its_own)
            limited = "".join(f"{name} = " for name in (own_sizes if source.is_a_row else (*all_sizes, *own_sizes)))
            return f"(({limited}{room}) != 0 ? (void)0 : ({outside}{moved})), "
        behind, known = function.call(CHOSEN_FITS, start, array, kind, LENIENT, "1"), function.call(ELEMENT_FITS, array, start, table, all_rows, "1")
        return f"({function.unless_lost(own_size, behind, known)} ? (void)0 : ({outside}{moved})), "
