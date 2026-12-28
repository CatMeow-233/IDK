from __future__ import annotations

from collections.abc import Iterator
from typing import NamedTuple

from leanc.lang.clang_ast import FUNCTION_BODY_KIND, FUNCTION_DECL
from leanc.rules.clang_nodes import (
    ADDRESS_OF, ARRAY_DECAY, CALL, LOAD, PARAMETER_DECL, REFERENCE, UNARY_OPERATOR, VARIABLE_ARGUMENT, called_function, inner, nodes, without_parentheses,
)
from leanc.rules.clang_tree import MisreadCode, Wrap, end_offset, shown_code, source_offset, spelled_type
from leanc.rules.constant_values import EvaluatedCode
from leanc.rules.float_quotients import may_be_read_again
from leanc.rules.inserted_checks import INSERTED_PREFIX

__all__ = ["LIST_NAMED_WITH_EFFECTS", "LIST_USED_AGAIN", "USED_AS_A_POINTER", "argument_lists"]

LIST = "struct __va_list_tag *"
START, COPY, END = "__builtin_va_start", "__builtin_va_copy", "__builtin_va_end"
HANDED_LIST, USED_UP = f"{INSERTED_PREFIX}list", "(__builtin_va_list)8"
LIST_USED_AGAIN = "a va_list is used again after it was handed to a function, which may have read arguments from it (C17 7.16p3)"
LIST_NAMED_WITH_EFFECTS = "`{code}` changes something while it names the va_list it uses; keep a pointer to the list in a variable first"
USED_AS_A_POINTER = (
    "`{code}` uses a va_list otherwise than in va_start, va_arg, va_copy, va_end or as the argument for a va_list: CBMC keeps a list as a plain "
    "pointer, the build as an array; make a copy with va_copy()"
)


class _Use(NamedTuple):
    value: dict
    whole: dict
    starts_anew: bool = False
    handed_to: tuple[str, int] | None = None

    @property
    def is_a_copy(self) -> bool:
        return self.whole["kind"] == CALL and not self.starts_anew and self.handed_to is None


def _is_a_list(node: dict) -> bool:
    return node.get("castKind") in (ARRAY_DECAY, LOAD) and spelled_type(node.get("type")) == LIST


def _uses(code: list[dict]) -> Iterator[_Use]:
    for node in code:
        if node["kind"] == VARIABLE_ARGUMENT:
            yield _Use(inner(node)[0], node)
        function, arguments = (called_function(node) or "", inner(node)[1:]) if node["kind"] == CALL else ("", [])
        for position, argument in enumerate(arguments):
            if function in (START, COPY, END):
                yield _Use(argument, node, starts_anew=function != COPY or not position)
            elif _is_a_list(argument):
                yield _Use(argument, argument, handed_to=(function, position))


def _place(use: _Use) -> dict:
    return without_parentheses(inner(use.value)[0])


def _only_copies_it(functions: dict[str, dict], handed_to: tuple[str, int]) -> bool:
    name, position = handed_to
    parameters = [part["id"] for part in inner(functions[name]) if part["kind"] == PARAMETER_DECL] if name in functions else []
    if position >= len(parameters):
        return False
    code = list(nodes(functions[name]))
    copied = {id(_place(use)) for use in _uses(code) if use.is_a_copy}
    return all(id(node) in copied for node in code if node["kind"] == REFERENCE and node["referencedDecl"]["id"] == parameters[position])


def _can_be_read(place: str) -> str:
    return f'__CPROVER_assert({place} != {USED_UP}, "{LIST_USED_AGAIN}"); __CPROVER_assume({place} != {USED_UP});'


def _checked(use: _Use, text: str, may_be_moved: bool) -> Wrap:
    begin, end = source_offset(use.value), end_offset(use.value)
    if not may_be_read_again(_place(use)):
        raise MisreadCode(LIST_NAMED_WITH_EFFECTS.format(code=shown_code(text, use.whole)), begin)
    place = f"({text.encode('utf-8')[begin:end].decode('utf-8')})".replace("\n", " ")
    if not may_be_moved:
        return Wrap(source_offset(use.whole), end_offset(use.whole), f"({{ {_can_be_read(place)} ", "; })")
    return Wrap(begin, end, f"({{ __builtin_va_list {HANDED_LIST} = (", f"); {_can_be_read(HANDED_LIST)} {place} = {USED_UP}; {HANDED_LIST}; }})")


def argument_lists(code: EvaluatedCode) -> tuple[Wrap, ...]:
    lists = [node for node in code.executed if _is_a_list(node)]
    if not lists:
        return ()
    uses = [use for use in _uses(list(code.executed))]
    known = {id(use.value) for use in uses}
    taken = [node for node in code.executed if node["kind"] == UNARY_OPERATOR and node["opcode"] == ADDRESS_OF]
    misused = [node for node in lists if id(node) not in known] + [node for node in taken if spelled_type(inner(node)[0].get("type")) == LIST]
    for node in misused:
        raise MisreadCode(USED_AS_A_POINTER.format(code=shown_code(code.text, node)), source_offset(node))
    declared = (node for node in inner(code.root) if node["kind"] == FUNCTION_DECL)
    functions = {node["name"]: node for node in declared if any(part["kind"] == FUNCTION_BODY_KIND for part in inner(node))}
    return tuple(
        _checked(use, code.text, may_be_moved=use.handed_to is not None and not _only_copies_it(functions, use.handed_to))
        for use in uses if not use.starts_anew
    )
