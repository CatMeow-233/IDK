from __future__ import annotations

import re
from collections.abc import Iterator
from dataclasses import dataclass
from functools import cached_property

from leanc.rules.clang_nodes import CALL, VARIABLE_ARGUMENT, called_function
from leanc.rules.clang_tree import ENUM_WORD, INTEGERS, WIDE_INTEGERS, MisreadCode, Wrap, children, end_offset, shown_code, source_offset, spelled_type, typedefs_of
from leanc.rules.constant_values import DOUBLE, FLOAT, EvaluatedCode
from leanc.rules.declared_types import POINTER, UNKNOWN, DeclaredTypes, members
from leanc.rules.inserted_checks import OTHER_ARGUMENT, asserted_before, copied
from leanc.rules.library_models import FORMAT_ARGUMENT
from leanc.rules.memory_places import POINTER_TYPE_RE
from leanc.rules.union_arrays import ADDED_MEMBER

__all__ = ["PASSED_IN_AN_UNKNOWN_WAY", "TWO_LISTS_OF_PARAMETERS", "ArgumentsOfAnyType", "arguments_of_any_type", "extra_arguments"]

OF_THE_TOOLS = ("__builtin_", "__CPROVER_")
FLOATING, WITHOUT_A_FLOATING_NUMBER = 1, 2
FLOATING_NUMBERS, OTHER_FLOATING_TYPE_RE = frozenset({"_Float16", FLOAT, DOUBLE}), re.compile(r"\b(?:long double|__float128|_Complex)\b|vector")
MORE_ARGUMENTS = "..."
PASSED_IN_AN_UNKNOWN_WAY = (
    "`{code}` is an argument behind the list of parameters whose type has no name, or holds floating-point numbers beside other members, so Lean C "
    "cannot check that it is read as what it was passed as; pass a pointer to it, or its members one by one"
)
TWO_LISTS_OF_PARAMETERS = (
    "two function types with different lists of parameters have the name `{name}` in this file, so Lean C cannot tell which arguments of this call "
    "stand behind the list; give the types different names"
)
_PARAMETERS_RE, _TOKEN_RE = re.compile(r"\((?!\*)"), re.compile(r"[(),]|\.\.\.")
_NAME_OF_A_TYPE_RE, _READ_TYPE_RE = re.compile(r"(?:(?:struct|union) )?[\w$]+"), re.compile(r"\s*,([^{}]+)\)")


def _parameters_before_the_others(spelled: str) -> int | None:
    begin = _PARAMETERS_RE.search(spelled)
    depth = parameters = 0
    for token in _TOKEN_RE.finditer(spelled, begin.end()) if begin else ():
        if token[0] == MORE_ARGUMENTS and depth == 0:
            return parameters
        if token[0] == ")" and depth == 0:
            return None
        parameters += token[0] == "," and depth == 0
        depth += (token[0] == "(") - (token[0] == ")")
    return None


def extra_arguments(call: dict, typedefs: dict[str, set[str]]) -> list[dict]:
    function, (callee, *given) = called_function(call) or "", children(call)
    if function in FORMAT_ARGUMENT:
        return given[FORMAT_ARGUMENT[function] + 1 :]
    if function.startswith(OF_THE_TOOLS):
        return []
    spelled = spelled_type(callee.get("type"))
    name = spelled.removesuffix(POINTER).strip()
    [parameters, *others] = set(map(_parameters_before_the_others, typedefs.get(name, {spelled})))
    if others:
        raise MisreadCode(TWO_LISTS_OF_PARAMETERS.format(name=name), source_offset(call))
    return [] if parameters is None else given[parameters:]


@dataclass(frozen=True)
class ArgumentsOfAnyType:
    passed: tuple[Wrap, ...] = ()
    read: tuple[Wrap, ...] = ()
    promoted: tuple[Wrap, ...] = ()

    @property
    def unmarked(self) -> ArgumentsOfAnyType:
        return ArgumentsOfAnyType(self.promoted)


@dataclass
class _Unit:
    code: EvaluatedCode

    @cached_property
    def types(self) -> DeclaredTypes:
        return DeclaredTypes(self.code.root, self.code.text.encode("utf-8").decode("latin-1"))

    def written(self, begin: int, end: int) -> str:
        return self.code.text.encode("utf-8")[begin:end].decode("utf-8").replace("\n", " ")

    def refusal(self, node: dict) -> MisreadCode:
        return MisreadCode(PASSED_IN_AN_UNKNOWN_WAY.format(code=shown_code(self.code.text, node)), source_offset(node))

    def holds_floating_numbers(self, node: dict) -> Iterator[bool]:
        meaning = self.types.meaning(node)
        if meaning == UNKNOWN or OTHER_FLOATING_TYPE_RE.search(meaning.number):
            yield from (True, False)
        elif meaning.record is None:
            yield meaning.number in FLOATING_NUMBERS
        else:
            for member in members(meaning.record):
                yield from self.holds_floating_numbers(member)

    def mark(self, node: dict) -> int:
        spelled = spelled_type(node["type"])
        if spelled in FLOATING_NUMBERS:
            return FLOATING
        if spelled in INTEGERS or spelled in WIDE_INTEGERS or spelled.startswith(f"{ENUM_WORD} ") or POINTER_TYPE_RE.search(spelled):
            return 0
        found = set(self.holds_floating_numbers(node))
        if len(found) != 1 or _NAME_OF_A_TYPE_RE.fullmatch(self.name(node)) is None:
            raise self.refusal(node)
        return FLOATING if True in found else WITHOUT_A_FLOATING_NUMBER

    def name(self, node: dict) -> str:
        return spelled_type({"qualType": node["type"]["qualType"]})

    def passed(self, argument: dict) -> Iterator[Wrap]:
        mark = self.mark(argument)
        if mark:
            name = self.name(argument)
            members_of_the_mark = f"{name} {ADDED_MEMBER}value; char {ADDED_MEMBER}kind[3 * {copied(f'sizeof({name})')} + {mark}];"
            opening = f"((struct {{ {members_of_the_mark} }} __attribute__((packed))){{("
            yield Wrap(source_offset(argument), end_offset(argument), opening, ")})")

    def read(self, node: dict) -> Wrap:
        [place] = children(node)
        begin, end = source_offset(place), end_offset(place)
        read = _READ_TYPE_RE.fullmatch(self.written(end, end_offset(node)))
        if read is None:
            raise self.refusal(node)
        size, mark = copied(f"sizeof({read[1].strip()})"), self.mark(node)
        expected = f"4 * {size} + {mark}" if mark else size
        return asserted_before(node, f"__CPROVER_OBJECT_SIZE(*({self.written(begin, end)})) == {expected}", OTHER_ARGUMENT)


def arguments_of_any_type(code: EvaluatedCode) -> ArgumentsOfAnyType:
    unit, typedefs = _Unit(code), typedefs_of(code.root)
    calls = [node for node in code.executed if node["kind"] == CALL and called_function(node) not in FORMAT_ARGUMENT]
    given = [argument for call in calls for argument in extra_arguments(call, typedefs)]
    passed = tuple(mark for argument in given for mark in unit.passed(argument))
    promoted = (argument for argument in given if spelled_type(argument["type"]) in FLOATING_NUMBERS)
    return ArgumentsOfAnyType(
        passed,
        tuple(unit.read(node) for node in code.executed if node["kind"] == VARIABLE_ARGUMENT),
        tuple(Wrap(source_offset(argument), end_offset(argument), f"(({DOUBLE})(", "))") for argument in promoted),
    )
