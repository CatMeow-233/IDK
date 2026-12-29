from __future__ import annotations

import re
from collections.abc import Callable, Iterable
from enum import Enum
from functools import cached_property
from itertools import chain
from typing import NamedTuple

from leanc.lang.clang_ast import (
    ASM_LABEL_KIND, EXTERN_STORAGE, FUNCTION_DECL, KIND_KEY, NAME_KEY, RECORD_DECL, STATIC_STORAGE, STORAGE_CLASS_KEY, VAR_DECL,
    is_constant_object,
)
from leanc.rules.c_names import CHARACTER_FUNCTIONS, CHARACTER_TABLES
from leanc.rules.clang_nodes import (
    ADDRESS_OF, ARRAY_DECAY, CALL, CASTS, COMPOUND_ASSIGNMENT, DEREFERENCE, LOAD, MEMBER, PARAMETER_DECL, PARENTHESES, REFERENCE, STEPS, SUBSCRIPT, UNARY_OPERATOR,
    FunctionKey, Unit, called_function, inner, is_automatic, is_scalar, nodes, taken_addresses, type_text, variables, without_parentheses,
)
from leanc.rules.clang_tree import BIT_FIELD_MARK, FIELD_DECL, source_offset, without_casts
from leanc.rules.library_models import CHARACTER_TABLE, ERRNO_FUNCTION

__all__ = [
    "ALL_MEMORY", "ANY_MEMBER", "ASSIGNMENT", "CBMC", "COMPOUND_LITERAL", "INLINE_ASSEMBLY", "NOT_AN_ORDINARY_OBJECT_RE", "POINTER_TYPE_RE", "WP", "Effects", "FunctionPlaces", "Location", "PlaceKind",
    "Program", "Verifier", "argument_at", "is_a_null_pointer", "is_variable", "is_written_out", "joined", "overlap",
]

ASSIGNMENT = "="
OFFSETS = frozenset({"+", "-"})
INLINE_ASSEMBLY = "AsmStmt"
ASSEMBLY = (INLINE_ASSEMBLY, "AsmDecl")
COMPOUND_LITERAL = "CompoundLiteralExpr"
QUALIFIER_CAST = "NoOp"
POINTER_CAST = "BitCast"
STRING_LITERAL = "StringLiteral"
NOT_AN_ORDINARY_OBJECT_RE = re.compile(r"\b(?:volatile|_Atomic)\b|vector_(?:size|type)")
VOLATILE = "volatile"
STRUCT = "struct"
SECOND_NAME_ATTRIBUTES = frozenset({ASM_LABEL_KIND, "AliasAttr"})
POINTER_TYPE_RE = re.compile(r"\*[^*()]*$|\(\*")
ARRAY_WITHOUT_A_LENGTH_RE = re.compile(r"\[0?\]")
POINTERS = "*"
QUALIFIERS = frozenset({"const", "volatile"})
SAME_MEMORY = {"signed char": "char", "long long": "long", "unsigned long long": "unsigned long"}
INTEGER_SUFFIXES = ("", "l", "ll")
FLOATING_SUFFIXES = ("", "f", "l")
FUNCTIONS_OF_THEIR_ARGUMENTS = frozenset(
    {
        "abs", "labs", "llabs", "div", "ldiv", "lldiv", "__assert_fail", "__errno_location",
        "htons", "htonl", "ntohs", "ntohl", "__bswap_16", "__bswap_32", "__bswap_64",
        "__builtin_bswap16", "__builtin_bswap32", "__builtin_bswap64", "__builtin_expect", "__builtin_constant_p",
        "__builtin_isnan", "__builtin_isinf", "__builtin_isinf_sign", "__builtin_isfinite", "__builtin_isnormal",
        "__builtin_fpclassify", "__builtin_isgreater", "__builtin_isgreaterequal", "__builtin_isless", "__builtin_islessequal", "__builtin_islessgreater",
        "__builtin_isunordered",
        *CHARACTER_TABLES, *CHARACTER_FUNCTIONS,
        *(f"__builtin_{name}{suffix}" for name in ("clz", "ctz", "popcount", "parity", "ffs") for suffix in INTEGER_SUFFIXES),
        *(f"__builtin_{name}{suffix}" for name in ("inf", "nan", "huge_val", "signbit") for suffix in FLOATING_SUFFIXES),
        *(
            prefix + name + suffix
            for name in ("fabs", "copysign", "fmin", "fmax", "floor", "ceil", "trunc", "round")
            for prefix in ("", "__builtin_")
            for suffix in FLOATING_SUFFIXES
        ),
    }
)
ALLOCATORS = frozenset({"malloc", "calloc"})
CHECKS_OF_THE_HARNESS = frozenset({"__CPROVER_assume", "__CPROVER_assert"})
PRINTERS = frozenset({"printf", "puts", "putchar", "putchar_unlocked", "fprintf", "fputs", "fputc", "putc"})
RELEASES = "free"


class PlaceKind(Enum):
    PRIVATE = "an object that is never changed or that no pointer reaches"
    LOCAL = "another local variable"
    SHARED = "another variable"
    OUTSIDE = "what a parameter that is never replaced points to, no variable of the same call"
    POINTEE = "what another pointer variable points to"
    ARGUMENT = "what an argument of a call points to"
    UNKNOWN = "any memory"


class Member(NamedTuple):
    name: str
    position: int


BEHIND_A_VARIABLE = frozenset({PlaceKind.OUTSIDE, PlaceKind.POINTEE})
UNKNOWN_FUNCTION: FunctionKey = (None, None)


class HeldPointer(NamedTuple):
    unit: str
    parameter: str
    path: tuple[Member, ...]
    declared_at: int

    @property
    def spelled(self) -> str:
        return "->" + ".".join(member.name for member in self.path if member.name)


class Location(NamedTuple):
    kind: PlaceKind = PlaceKind.UNKNOWN
    name: str = ""
    path: tuple[Member, ...] = ()
    memory: str = ""
    behind: HeldPointer | None = None


class Effects(NamedTuple):
    reads: frozenset[Location] = frozenset()
    writes: frozenset[Location] = frozenset()
    unfinished: frozenset[Location] = frozenset()


APART = ({PlaceKind.LOCAL}, {PlaceKind.SHARED}, {PlaceKind.LOCAL, PlaceKind.SHARED}, {PlaceKind.LOCAL, PlaceKind.OUTSIDE})
ANY_MEMBER = Member("*", 0)
ALL_MEMORY = Location()
ERRNO = Location(PlaceKind.PRIVATE, ERRNO_FUNCTION)
LITERAL = Location(PlaceKind.PRIVATE, STRING_LITERAL)


def joined(parts: Iterable[Effects]) -> Effects:
    return Effects(*(frozenset(chain.from_iterable(sets)) for sets in zip(Effects(), *parts)))


def overlap(one: Location, other: Location) -> bool:
    if one[:2] == other[:2] and one.kind is not PlaceKind.UNKNOWN:
        return all(ANY_MEMBER in pair or pair[0].name == pair[1].name for pair in zip(one.path, other.path))
    kinds, memories = {one.kind, other.kind}, {one.memory, other.memory}
    return PlaceKind.PRIVATE not in kinds and kinds not in APART and ("" in memories or len(memories) == 1)


def is_variable(node: dict) -> bool:
    return node[KIND_KEY] == REFERENCE and node["referencedDecl"][KIND_KEY] in (VAR_DECL, PARAMETER_DECL)


def is_written_out(node: dict) -> bool:
    begin, end = ((node.get("range") or {}).get(key) or {} for key in ("begin", "end"))
    return isinstance(begin.get("offset"), int) and isinstance(end.get("offset"), int) and isinstance(end.get("tokLen"), int)


def is_a_null_pointer(node: dict) -> bool:
    return without_casts(node).get("value") == "0"


def argument_at(position: str, arguments: list[dict]) -> dict | None:
    return arguments[int(position)] if position.isdigit() and int(position) < len(arguments) else None


def _held_literal(lvalue: dict) -> dict | None:
    while lvalue[KIND_KEY] in (PARENTHESES, MEMBER) and not lvalue.get("isArrow"):
        lvalue = inner(lvalue)[0]
    return lvalue if lvalue[KIND_KEY] == COMPOUND_LITERAL else None


def _wp_memory(lvalue: dict) -> str:
    spelled = type_text(lvalue)
    if not is_scalar(lvalue) or "enum" in spelled:
        return ""
    if POINTERS in spelled:
        return POINTERS
    name = " ".join(word for word in spelled.split() if word not in QUALIFIERS)
    return SAME_MEMORY.get(name, name)


class Verifier(NamedTuple):
    memory_of: Callable[[dict], str]
    reads_every_caller: bool
    keeps_literals_apart: bool


WP = Verifier(_wp_memory, reads_every_caller=False, keeps_literals_apart=False)
CBMC = Verifier(lambda lvalue: "", reads_every_caller=True, keeps_literals_apart=True)


class Program:
    def __init__(self, units: list[Unit], verifier: Verifier):
        self.memory_of = verifier.memory_of
        self.keeps_literals_apart = verifier.keeps_literals_apart
        self.names = {unit.name: UnitNames(unit) for unit in units}
        whole = units if verifier.reads_every_caller else []
        in_units = [node for unit in whole for node in unit.nodes()]
        uses_of_errno = [node for node in in_units if _names_a_function(node) and node["referencedDecl"][NAME_KEY] == ERRNO_FUNCTION]
        self.errno = ERRNO if whole and not _has_a_pointer_to_errno(uses_of_errno, in_units) else ALL_MEMORY
        own = frozenset().union(*(unit.functions for unit in units))
        self.allocators = ALLOCATORS - own if whole else frozenset()
        self.printers = PRINTERS - own if whole else frozenset()
        self.releases = {RELEASES: 0} if whole and RELEASES not in own else {}
        self.constant_tables = {CHARACTER_TABLE} - own
        self.changed_errno = frozenset({self.errno}) if uses_of_errno else frozenset()
        allocation = Effects(writes=self.changed_errno)
        without_effects = FUNCTIONS_OF_THEIR_ARGUMENTS | (CHECKS_OF_THE_HARNESS if whole else frozenset())
        self.library = {**dict.fromkeys(without_effects, Effects()), **dict.fromkeys(self.allocators, allocation)}
        self.used_as_values = {key for unit in whole for key in _functions_used_as_values(unit, self.names[unit.name].second_names)}
        unreached = (Location(PlaceKind.PRIVATE, name) for names in self.names.values() for name in names.unreached)
        everything = frozenset({ALL_MEMORY, self.errno, *unreached})
        self.unknown_code = Effects(everything, everything)


class UnitNames:
    def __init__(self, unit: Unit):
        in_unit = list(unit.nodes())
        structs = [node for node in in_unit if node[KIND_KEY] == RECORD_DECL and node.get("tagUsed") == STRUCT]
        self.members: dict[str, Member] = {}
        self.declared_at: dict[str, int] = {}
        for struct in structs:
            fields = [part for part in inner(struct) if part[KIND_KEY] == FIELD_DECL]
            stored = [field for field in fields if NAME_KEY in field or BIT_FIELD_MARK not in field]
            self.members.update({field["id"]: Member(field.get(NAME_KEY, ""), at) for at, field in enumerate(stored)})
            self.declared_at.update({field["id"]: source_offset(field) for field in stored if is_written_out(field)})
        self.addressable_members = frozenset(node["id"] for node in in_unit if node[KIND_KEY] == FIELD_DECL and BIT_FIELD_MARK not in node)
        self.second_names = frozenset(
            node[NAME_KEY]
            for node in in_unit
            if node[KIND_KEY] in (VAR_DECL, FUNCTION_DECL)
            and any(child[KIND_KEY] in SECOND_NAME_ATTRIBUTES for child in inner(node))
        )
        self.variables = {node["referencedDecl"]["id"]: node["referencedDecl"][NAME_KEY] for node in in_unit if is_variable(node)}
        self.constants = {node["id"] for node in in_unit if _is_a_constant(node)}
        assembly = any(node[KIND_KEY].endswith(ASSEMBLY) for node in in_unit)
        self.unreached = frozenset() if self.second_names or assembly else _unreached_static_variables(unit, in_unit)


def _is_a_constant(node: dict) -> bool:
    return node[KIND_KEY] == VAR_DECL and "init" in node and is_constant_object(node) and VOLATILE not in type_text(node)


def _reached_variables(root: dict) -> list[dict]:
    assembly = (node for node in nodes(root) if node[KIND_KEY].endswith(ASSEMBLY))
    reachable = chain.from_iterable(inner(node) for node in chain(taken_addresses(root), assembly))
    return [variable for lvalue in reachable for variable in variables(lvalue)]


def _unreached_static_variables(unit: Unit, in_unit: list[dict]) -> frozenset[str]:
    declared = [node for node in in_unit if node[KIND_KEY] == VAR_DECL]
    static = {node[NAME_KEY] for node in declared if node.get(STORAGE_CLASS_KEY) == STATIC_STORAGE}
    at_file_scope = {id(node) for node in unit.declarations}
    external = {
        node[NAME_KEY]
        for node in declared
        if node.get(STORAGE_CLASS_KEY) == EXTERN_STORAGE or (id(node) in at_file_scope and node.get(STORAGE_CLASS_KEY) != STATIC_STORAGE)
    }
    reached = {variable[NAME_KEY] for declaration in unit.declarations for variable in _reached_variables(declaration)}
    return frozenset(static - external - reached)


def _names_a_function(node: dict) -> bool:
    return node[KIND_KEY] == REFERENCE and node["referencedDecl"][KIND_KEY] == FUNCTION_DECL


def _has_a_pointer_to_errno(uses: list[dict], in_units: list[dict]) -> bool:
    around = {id(part): node for node in in_units for part in inner(node)} if uses else {}

    def user_of(node: dict) -> dict:
        user = around[id(node)]
        while user[KIND_KEY] in CASTS | {PARENTHESES}:
            user = around[id(user)]
        return user

    def is_read_or_assigned(use: dict) -> bool:
        call = user_of(use)
        if call[KIND_KEY] != CALL or called_function(call) != ERRNO_FUNCTION:
            return False
        place = user_of(call)
        return is_unary(place, DEREFERENCE) and not is_unary(user_of(place), ADDRESS_OF)

    return not all(map(is_read_or_assigned, uses))


def is_unary(node: dict, opcode: str) -> bool:
    return node[KIND_KEY] == UNARY_OPERATOR and node["opcode"] == opcode


def _functions_used_as_values(unit: Unit, second_names: frozenset[str]) -> Iterable[FunctionKey]:
    in_unit = list(unit.nodes())
    called = {id(without_casts(inner(node)[0])) for node in in_unit if node[KIND_KEY] == CALL}
    for node in in_unit:
        if _names_a_function(node) and id(node) not in called:
            name = node["referencedDecl"][NAME_KEY]
            yield UNKNOWN_FUNCTION if name in second_names else unit.key(name)


class FunctionPlaces:
    def __init__(self, unit: Unit, body: dict, program: Program):
        self.unit = unit
        self.body = body
        self.names = program.names[unit.name]
        self.program = program
        in_function = list(nodes(body))
        self.automatic = {node["id"] for node in in_function if is_automatic(node)}
        self.private = self.automatic - {variable["id"] for variable in _reached_variables(body)}
        assignments = [inner(node) for node in in_function if node.get("opcode") == ASSIGNMENT]
        replaced = {variable["id"] for target, _ in assignments for variable in variables(target)}
        parameters = [part["id"] for part in inner(body) if part[KIND_KEY] == PARAMETER_DECL]
        self.positions = {name: str(at) for at, name in enumerate(parameters) if name in self.private - replaced}
        moving = (inner(node)[0] for node in in_function if node.get("opcode") in STEPS or node[KIND_KEY] == COMPOUND_ASSIGNMENT)
        self.kept = self.positions.keys() - {variable["id"] for target in moving for variable in variables(target)}
        stored = [(variable["id"], value) for target, value in assignments for variable in variables(target)]
        declared = [node for node in in_function if node[KIND_KEY] == VAR_DECL]
        stored += [(node["id"], inner(node)[0]) for node in declared if "init" in node]
        others = {name for name, value in stored if not self._is_a_new_block(value)}
        self.own = self.private & {node["id"] for node in declared}
        self.fresh = ({name for name, _ in stored} - others) & self.own
        self.stored = [(name, value) for name, value in stored if not is_a_null_pointer(value)]

    @cached_property
    def enclosing(self) -> dict[int, dict]:
        return {id(part): node for node in nodes(self.body) for part in inner(node)}

    @cached_property
    def inside_a_parameter(self) -> dict[str, str]:
        known = dict.fromkeys(self.own & {name for name, _ in self.stored}, "")
        parameters = {name: name for name in self.positions}
        behind = [(name, self._pointee(value) or ALL_MEMORY) for name, value in self.stored if name in known]
        starts = [(name, place.name if place.kind in BEHIND_A_VARIABLE else "") for name, place in behind]
        for _ in known:
            roots: dict[str, set[str]] = {}
            for name, start in starts:
                if start != name:
                    roots.setdefault(name, set()).add((parameters | known).get(start, ""))
            found = {name: min(sources) if len(sources) == 1 else "" for name, sources in roots.items()}
            if found == known:
                break
            known = found
        return parameters | known

    def _is_a_new_block(self, value: dict) -> bool:
        call = without_casts(value)
        return is_a_null_pointer(value) or (call[KIND_KEY] == CALL and called_function(call) in self.program.allocators)

    def _is_in_a_constant_table(self, pointer: dict) -> bool:
        call = without_parentheses(inner(pointer)[0]) if is_unary(pointer, DEREFERENCE) else pointer
        return call[KIND_KEY] == CALL and called_function(call) in self.program.constant_tables

    def locations(self, lvalue: dict) -> frozenset[Location]:
        literal = _held_literal(lvalue) if self.program.keeps_literals_apart else None
        location = Location(PlaceKind.PRIVATE, literal["id"]) if literal else self._location(lvalue)
        named = [part["referencedDecl"] for part in nodes(lvalue) if is_variable(part)] if location is None else []
        found = {location or ALL_MEMORY, *map(self._variable, named)}
        return frozenset(place._replace(memory=self.program.memory_of(lvalue)) for place in found)

    def behind(self, pointer: dict) -> Location:
        return self._pointee(pointer) or ALL_MEMORY

    def changes_what_it_initialises(self, variable: dict, effects: Effects) -> bool:
        named = (part["referencedDecl"]["id"] for part in nodes(variable) if is_variable(part))
        return variable["id"] in named and any(overlap(self._variable(variable), written) for written in effects.writes)

    def shown(self, location: Location) -> str:
        if location.kind is PlaceKind.UNKNOWN:
            return "what a pointer points to"
        name = "errno" if location == self.program.errno else self.names.variables.get(location.name, location.name)
        path = ".".join(member.name for member in location.path if member.name and member is not ANY_MEMBER)
        if location.kind in BEHIND_A_VARIABLE:
            return f"{name}->{path}" if path else f"*{name}"
        return f"{name}.{path}" if path else name

    def holds_from(self, position: int, target: Location, read: Location) -> bool:
        depth = len(target.path)
        if target.kind is PlaceKind.UNKNOWN or read[:2] != target[:2] or read.path[:depth] != target.path or len(read.path) == depth:
            return False
        return read.path[depth].position >= position

    def seen_by_the_caller(self, effects: Effects) -> Effects:
        reachable = (
            [self._for_the_caller(location, effects.writes) for location in locations if location.name not in self.fresh]
            for locations in (effects.reads, effects.writes)
        )
        return Effects(*(frozenset(location for location in locations if location.name not in self.automatic) for locations in reachable))

    def _for_the_caller(self, location: Location, writes: frozenset[Location]) -> Location:
        if location.kind in BEHIND_A_VARIABLE:
            return Location(PlaceKind.ARGUMENT, self.positions.get(self.inside_a_parameter.get(location.name, ""), ""))
        if location.behind is None:
            return location
        pointer = Location(PlaceKind.OUTSIDE, location.behind.parameter, location.behind.path)
        is_replaced = any(overlap(pointer, write) for write in writes)
        return location._replace(behind=None if is_replaced else location.behind._replace(parameter=self.positions[pointer.name]))

    def seen_in_a_call(self, location: Location, arguments: list[dict]) -> Location:
        if location.kind is PlaceKind.ARGUMENT:
            argument = argument_at(location.name, arguments)
            behind = None if argument is None else self._pointee(argument)
            return ALL_MEMORY if behind is None else behind._replace(path=())
        if location.behind is None:
            return location
        argument = argument_at(location.behind.parameter, arguments)
        variable = inner(argument)[0] if argument is not None and argument.get("castKind") == LOAD else None
        is_passed_on = variable is not None and is_variable(variable) and variable["referencedDecl"]["id"] in self.kept
        if not is_passed_on:
            return location._replace(behind=None)
        return location._replace(behind=location.behind._replace(parameter=variable["referencedDecl"]["id"]))

    def _variable(self, declaration: dict) -> Location:
        if declaration[NAME_KEY] in self.names.second_names:
            return ALL_MEMORY
        if declaration["id"] in self.automatic:
            return Location(PlaceKind.PRIVATE if declaration["id"] in self.private else PlaceKind.LOCAL, declaration["id"])
        is_out_of_reach = declaration["id"] in self.names.constants or declaration[NAME_KEY] in self.names.unreached
        return Location(PlaceKind.PRIVATE if is_out_of_reach else PlaceKind.SHARED, declaration[NAME_KEY])

    def _location(self, lvalue: dict) -> Location | None:
        if is_variable(lvalue):
            return self._variable(lvalue["referencedDecl"])
        kind = lvalue[KIND_KEY]
        if kind == STRING_LITERAL:
            return LITERAL
        if kind == PARENTHESES:
            return self._location(inner(lvalue)[0])
        if kind == MEMBER:
            return self._member(lvalue)
        if kind == SUBSCRIPT:
            return self._behind_an_offset(lvalue)
        return self._pointee(inner(lvalue)[0]) if lvalue.get("opcode") == DEREFERENCE else None

    def _member(self, member: dict) -> Location | None:
        base = inner(member)[0]
        holder = self._pointee(base) if member.get("isArrow") else self._location(base)
        if holder is None or ANY_MEMBER in holder.path:
            return holder
        if ARRAY_WITHOUT_A_LENGTH_RE.search(type_text(member)):
            return holder._replace(path=(ANY_MEMBER,))
        return holder._replace(path=(*holder.path, self.names.members.get(member["referencedMemberDecl"], ANY_MEMBER)))

    def _behind_an_offset(self, node: dict) -> Location | None:
        pointers = [operand for operand in inner(node) if POINTER_TYPE_RE.search(type_text(operand))]
        behind = self._pointee(pointers[0]) if pointers else None
        if behind is None or not behind.path or (node[KIND_KEY] == SUBSCRIPT and pointers[0].get("castKind") == ARRAY_DECAY):
            return behind
        return behind._replace(path=(ANY_MEMBER,))

    def _pointee(self, pointer: dict) -> Location | None:
        value = without_parentheses(pointer)
        while value.get("castKind") == QUALIFIER_CAST:
            value = without_parentheses(inner(value)[0])
        if value.get("castKind") == POINTER_CAST:
            behind = self._pointee(inner(value)[0])
            return behind and behind._replace(path=(ANY_MEMBER,))
        if value.get("castKind") == ARRAY_DECAY or is_unary(value, ADDRESS_OF):
            return self._location(inner(value)[0])
        if value[KIND_KEY] == CALL and called_function(value) == ERRNO_FUNCTION:
            return self.program.errno
        if value.get("opcode") in OFFSETS:
            return self._behind_an_offset(value)
        source = without_parentheses(inner(value)[0]) if value.get("castKind") == LOAD or value.get("opcode") in STEPS else value
        if self._is_in_a_constant_table(source):
            return LITERAL
        if not is_variable(source):
            return self._behind_a_member(source)
        name = source["referencedDecl"]["id"]
        return Location(PlaceKind.OUTSIDE if name in self.positions else PlaceKind.POINTEE, name)

    def _behind_a_member(self, pointer: dict) -> Location:
        is_named = all(node[KIND_KEY] in (REFERENCE, MEMBER, PARENTHESES) or node.get("castKind") == LOAD for node in nodes(pointer))
        place = self._location(pointer) if is_named and NOT_AN_ORDINARY_OBJECT_RE.search(type_text(pointer)) is None else None
        if place is None or place.kind is not PlaceKind.OUTSIDE or place.name not in self.kept or not place.path or ANY_MEMBER in place.path:
            return ALL_MEMORY
        *_, outermost = (node["referencedMemberDecl"] for node in nodes(pointer) if node[KIND_KEY] == MEMBER)
        declared_at = self.names.declared_at.get(outermost)
        return ALL_MEMORY._replace(behind=None if declared_at is None else HeldPointer(self.unit.name, place.name, place.path, declared_at))
