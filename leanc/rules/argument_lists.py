from __future__ import annotations

from collections.abc import Iterator
from functools import partial
from itertools import takewhile
from typing import NamedTuple

from leanc.lang.clang_ast import FUNCTION_BODY_KIND, FUNCTION_DECL, VAR_DECL
from leanc.rules.clang_nodes import (
    ADDRESS_OF, ARRAY_DECAY, CALL, LOAD, PARAMETER_DECL, REFERENCE, UNARY_OPERATOR, VARIABLE_ARGUMENT, called_function, functions_of_several_units, inner,
    is_automatic, is_scalar, nodes,
)
from leanc.rules.clang_tree import MisreadCode, Wrap, end_offset, shown_code, source_offset, spelled_type, without_casts
from leanc.rules.constant_values import EvaluatedCode
from leanc.rules.float_quotients import may_be_read_again
from leanc.rules.inserted_checks import CHECKED_VALUE, INSERTED_PREFIX, instead_of
from leanc.rules.memory_places import ASSIGNMENT, FUNCTIONS_OF_THEIR_ARGUMENTS
from leanc.rules.object_lifetimes import LABEL

__all__ = ["LIST_NAMED_WITH_EFFECTS", "LIST_USED_AGAIN", "STARTS_BEHIND_NO_NAME", "STARTS_ELSEWHERE", "USED_AS_A_POINTER", "argument_lists"]

LIST = "struct __va_list_tag *"
TO_VOID = "ToVoid"
START, COPY, END = "__builtin_va_start", "__builtin_va_copy", "__builtin_va_end"
HANDED_LIST, USED_UP = f"{INSERTED_PREFIX}list", "(__builtin_va_list)8"
LIST_USED_AGAIN = "a va_list is used again after it was handed to a function, which may have read arguments from it (C17 7.16p3)"
LIST_NAMED_WITH_EFFECTS = "`{code}` changes something while it names the va_list it uses; keep a pointer to the list in a variable first"
STARTS_ELSEWHERE = (
    "`{code}` names another object than the last parameter `{name}`, of which the function also has a variable of the same name: CBMC starts behind "
    "the object that is named, the build behind the last parameter; give the variable another name"
)
STARTS_BEHIND_NO_NAME = (
    "`{code}` names an earlier parameter, and the last one has no name: CBMC starts behind the object that is named, the build behind the last "
    "parameter; give the last parameter a name"
)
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
        for position, argument in enumerate(arguments[: 1 if function == START else None]):
            if function in (START, COPY, END):
                yield _Use(argument, node, starts_anew=not position)
            elif _is_a_list(argument):
                yield _Use(argument, node, handed_to=(function, position))


def _place(use: _Use) -> dict:
    return without_casts(use.value)


def _body(function: dict) -> dict | None:
    return next((part for part in inner(function) if part["kind"] == FUNCTION_BODY_KIND), None)


def _parameters(function: dict) -> list[dict]:
    return [part for part in inner(function) if part["kind"] == PARAMETER_DECL]


def _named_object(node: dict) -> str:
    return without_casts(node).get("referencedDecl", {}).get("id", "")


def _leaves_other_lists_alone(statement: dict, own: set[str]) -> bool:
    code = list(nodes(statement))
    calls = {id(call): called_function(call) for call in code if call["kind"] == CALL}
    copies = (call for call in code if calls.get(id(call)) == COPY)
    return (
        all(node["kind"] not in (VARIABLE_ARGUMENT, LABEL) and (node.get("opcode") != ASSIGNMENT or is_scalar(node)) for node in code)
        and FUNCTIONS_OF_THEIR_ARGUMENTS | {COPY} >= {*calls.values()}
        and all(_named_object(inner(call)[1]) in own for call in copies)
    )


def _copies_it_first(functions: dict[str, dict], handed_to: tuple[str, int], own: set[str]) -> bool:
    name, position = handed_to
    parameters = _parameters(functions[name]) if name in functions else []
    if position >= len(parameters):
        return False
    beginning = takewhile(partial(_leaves_other_lists_alone, own=own), inner(_body(functions[name])))
    copied = {id(_place(use)) for statement in beginning for use in _uses(list(nodes(statement))) if use.is_a_copy}
    named = (node for node in nodes(functions[name]) if node["kind"] == REFERENCE and node["referencedDecl"]["id"] == parameters[position]["id"])
    return all(id(node) in copied for node in named)


def _start(functions: dict[str, dict], call: dict, text: str) -> Iterator[Wrap]:
    *_, named = inner(call)
    [function] = (function for function in functions.values() if source_offset(function) <= source_offset(call) < end_offset(function))
    *_, last = _parameters(function)
    if _named_object(named) == last["id"]:
        return
    if "name" not in last:
        raise MisreadCode(STARTS_BEHIND_NO_NAME.format(code=shown_code(text, call)), source_offset(call))
    if any(node["kind"] == VAR_DECL and node.get("name") == last["name"] for node in nodes(function)):
        raise MisreadCode(STARTS_ELSEWHERE.format(code=shown_code(text, call), name=last["name"]), source_offset(call))
    yield instead_of(source_offset(named), end_offset(named), last["name"])


def _within_the_limit(condition: str) -> str:
    return f'__CPROVER_assert({condition}, "{LIST_USED_AGAIN}"); __CPROVER_assume({condition});'


def _checked(use: _Use, text: str) -> Iterator[Wrap]:
    begin, end = source_offset(use.value), end_offset(use.value)
    if not may_be_read_again(_place(use)):
        raise MisreadCode(LIST_NAMED_WITH_EFFECTS.format(code=shown_code(text, use.whole)), begin)
    place = f"({text.encode('utf-8')[begin:end].decode('utf-8')})".replace("\n", " ")
    before, after, result = f"{_within_the_limit(f'{place} != {USED_UP}')} ", "", ""
    if use.handed_to is not None:
        handed = f"({{ __builtin_va_list {HANDED_LIST} = (", f"); {_within_the_limit(f'{HANDED_LIST} != {USED_UP}')} {place} = {USED_UP}; {HANDED_LIST}; }})"
        yield Wrap(begin, end, *handed)
        has_a_value = spelled_type(use.whole["type"]) != "void"
        before, result = (f"__auto_type {CHECKED_VALUE} = ", f" {CHECKED_VALUE};") if has_a_value else ("", "")
        after = f" {_within_the_limit(f'{place} == {USED_UP}')}"
    yield Wrap(source_offset(use.whole), end_offset(use.whole), f"({{ {before}", f";{after}{result} }})")


def argument_lists(code: EvaluatedCode) -> tuple[Wrap, ...]:
    lists = [node for node in code.executed if _is_a_list(node)]
    if not lists:
        return ()
    uses = list(_uses(list(code.executed)))
    starts = [node for node in code.executed if node["kind"] == CALL and called_function(node) == START]
    not_read = (part for node in code.executed if node.get("castKind") == TO_VOID for part in inner(node))
    known = {id(value) for value in (*(use.value for use in uses), *(inner(call)[-1] for call in starts), *not_read)}
    taken = [node for node in code.executed if node["kind"] == UNARY_OPERATOR and node["opcode"] == ADDRESS_OF]
    misused = [node for node in lists if id(node) not in known] + [node for node in taken if spelled_type(inner(node)[0].get("type")) == LIST]
    for node in misused:
        raise MisreadCode(USED_AS_A_POINTER.format(code=shown_code(code.text, node)), source_offset(node))
    functions = {node["name"]: node for node in inner(code.root) if node["kind"] == FUNCTION_DECL and _body(node)}
    own = {node["id"] for function in functions.values() for node in nodes(function) if node["kind"] == VAR_DECL and is_automatic(node)}
    in_several_units = functions_of_several_units(code.root)
    shared, seen_everywhere = {id(node) for function in in_several_units for node in nodes(function)}, {function["name"] for function in in_several_units}

    def is_left_alone(use: _Use) -> bool:
        is_one_text = use.handed_to is not None and (id(use.whole) not in shared or use.handed_to[0] in seen_everywhere)
        return is_one_text and _copies_it_first(functions, use.handed_to, own)

    checked = (use for use in uses if not (use.starts_anew or is_left_alone(use)))
    return (
        *(named for call in starts for named in _start(functions, call, code.text)),
        *(wrap for use in checked for wrap in _checked(use, code.text)),
    )
