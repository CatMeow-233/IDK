from __future__ import annotations

import re
from collections.abc import Iterator

from leanc.lang.clang_ast import FUNCTION_DECL, STATIC_STORAGE, STORAGE_CLASS_KEY, VAR_DECL
from leanc.rules.address_values import is_a_member_offset
from leanc.rules.clang_nodes import (
    ADDRESS_OF, ARRAY_DECAY, BINARY_OPERATOR, CALL, LOAD, REFERENCE, SUBSCRIPT, UNARY_OPERATOR, called_function, evaluated_nodes,
    functions_of_several_units, inner, is_automatic, nodes, parts_of_the_object, type_text,
)
from leanc.rules.clang_tree import CASTS, PARENTHESES, Wrap, end_offset, source_offset, typedefs_of, without_casts
from leanc.rules.harness_assumptions import ASSUME_BUILTINS
from leanc.rules.inserted_checks import CHECKED_VALUE, CUT_POINTER, INSERTED_PREFIX, checked_value, copied

__all__ = [
    "INTEGER_TO_POINTER", "VECTOR_LENGTH", "arbitrary_start_values", "compares_objects", "comparisons_as_written", "is_a_computed_address",
    "may_hold_a_pointer", "pointer_checks", "points_to_an_object", "points_to_data", "variables_that_start_arbitrary",
]

FIRST, SECOND, RESULT, ANY_RESULT = (f"{INSERTED_PREFIX}pointer_{name}" for name in ("first", "second", "result", "any"))
EQUAL = "=="
EQUALITIES = frozenset({EQUAL, "!="})
COMPARISONS = EQUALITIES | {"<", ">", "<=", ">=", "-"}
NULL_TO_POINTER, INTEGER_TO_POINTER = "NullToPointer", "IntegralToPointer"
NUMBERS_AS_POINTERS = frozenset({NULL_TO_POINTER, INTEGER_TO_POINTER})
VECTOR_LENGTH, SIZE_TYPE = " * sizeof(", "unsigned long"
ENTRY_POINT = "main"
COPIERS = frozenset({"memcpy", "memmove", "__builtin_memcpy", "__builtin_memmove"})
WHOLE_POINTERS = f"{CHECKED_VALUE} % {copied('sizeof(void *)')} == 0"
SWITCH, BLOCK, DECLARATIONS = "SwitchStmt", "CompoundStmt", "DeclStmt"
_POINTER_OR_RECORD_RE = re.compile(r"\*|\b(?:struct|union|typeof)\b")
_WORD_RE, _POINTER_TO_A_POINTER_RE = re.compile(r"\w+"), re.compile(r"\*[\s\w]*\*[\s\w]*$")
_FUNCTION_POINTER_RE = re.compile(r"\(\*(?:\s*(?:const|volatile|restrict))*\)\(")


def _end_meets_start(end: str, start: str) -> str:
    offset = f"__CPROVER_POINTER_OFFSET({end})"
    return f"{offset} != 0 && {offset} == __CPROVER_OBJECT_SIZE({end}) && __CPROVER_POINTER_OFFSET({start}) == 0"


OPERAND = "({name} = (const void *)("
OPENING = f"({{ const void *{FIRST}, *{SECOND}; int {ANY_RESULT}, {RESULT} = ("
CLOSING = (
    f"); !__CPROVER_same_object({FIRST}, {SECOND}) && {FIRST} && {SECOND} && "
    f"(({_end_meets_start(FIRST, SECOND)}) || ({_end_meets_start(SECOND, FIRST)})) ? {ANY_RESULT} != 0 : {RESULT}; }})"
)


def _wrap(node: dict, opening: str, closing: str) -> Wrap:
    return Wrap(source_offset(node), end_offset(node), opening, closing)


def _number_cast(pointer: dict) -> str | None:
    while pointer.get("castKind") not in NUMBERS_AS_POINTERS and pointer["kind"] in (PARENTHESES, *CASTS):
        [pointer] = inner(pointer)
    return pointer["castKind"] if pointer.get("castKind") in NUMBERS_AS_POINTERS else None


def points_to_data(operand: dict) -> bool:
    spelled = type_text(operand).replace(VECTOR_LENGTH, "")
    return "*" in spelled and _FUNCTION_POINTER_RE.search(spelled) is None


def points_to_an_object(operand: dict) -> bool:
    return points_to_data(operand) and _number_cast(operand) is None


def is_a_computed_address(node: dict) -> bool:
    return node.get("castKind") == INTEGER_TO_POINTER and any(part["kind"] == CALL or part.get("castKind") == LOAD for part in nodes(node))


def _compares_data(node: dict) -> bool:
    is_a_comparison = node["kind"] == BINARY_OPERATOR and node["opcode"] in COMPARISONS
    return is_a_comparison and all(points_to_data(operand) and _number_cast(operand) != NULL_TO_POINTER for operand in inner(node))


def compares_objects(node: dict) -> bool:
    return node["kind"] == BINARY_OPERATOR and node["opcode"] in EQUALITIES and all(map(points_to_an_object, inner(node)))


def _comparison(node: dict) -> tuple[Wrap, ...]:
    first, second = inner(node)
    return _wrap(node, OPENING, CLOSING), _wrap(first, OPERAND.format(name=FIRST), "))"), _wrap(second, OPERAND.format(name=SECOND), "))")


def _indexed_arrays(address: dict) -> Iterator[dict]:
    [place] = inner(address)
    for part in parts_of_the_object(place):
        if part["kind"] == SUBSCRIPT:
            for operand in inner(part):
                if operand.get("castKind") == ARRAY_DECAY:
                    yield operand


def _takes_an_address(node: dict, subscripted: set[int]) -> bool:
    if node["kind"] == UNARY_OPERATOR:
        return node["opcode"] == ADDRESS_OF and not is_a_member_offset(node)
    return node.get("castKind") == ARRAY_DECAY and id(node) not in subscripted


def _assumptions(root: dict) -> Iterator[dict]:
    return (node for node in nodes(root) if node["kind"] == CALL and called_function(node) in ASSUME_BUILTINS)


def _code_of_assumptions(root: dict) -> set[int]:
    assumed = {id(part) for assumption in _assumptions(root) for part in nodes(assumption)}
    used_by = [
        (node["referencedDecl"]["name"], declaration.get("name"))
        for declaration in inner(root)
        for node in nodes(declaration)
        if node["kind"] == REFERENCE and node["referencedDecl"]["kind"] == FUNCTION_DECL and id(node) not in assumed
    ]
    predicates = {node["name"] for node in inner(root) if node["kind"] == FUNCTION_DECL and node.get(STORAGE_CLASS_KEY) == STATIC_STORAGE}
    while called_elsewhere := {name for name, user in used_by if name in predicates and user not in predicates}:
        predicates -= called_elsewhere
    bodies = [node for node in inner(root) if node["kind"] == FUNCTION_DECL and node["name"] in predicates]
    return assumed | {id(part) for body in bodies for part in nodes(body)}


def _names_pointers(place: dict) -> bool:
    while place["kind"] in (PARENTHESES, *CASTS) and place.get("castKind") not in (LOAD, ARRAY_DECAY):
        [place] = inner(place)
    return _POINTER_TO_A_POINTER_RE.search(type_text(place).replace(VECTOR_LENGTH, "")) is not None


def _copies_pointers(node: dict) -> bool:
    return node["kind"] == CALL and called_function(node) in COPIERS and all(map(_names_pointers, inner(node)[1:3]))


def pointer_checks(root: dict) -> tuple[Wrap, ...]:
    checks: list[Wrap] = []
    subscripted: set[int] = set()
    assumed = _code_of_assumptions(root)
    for node, is_constant in evaluated_nodes(root):
        if node["kind"] == SUBSCRIPT:
            subscripted |= {id(operand) for operand in inner(node)}
        if is_constant or id(node) in assumed:
            continue
        if compares_objects(node):
            checks += _comparison(node)
        elif _copies_pointers(node):
            checks.append(checked_value(inner(node)[3], SIZE_TYPE, WHOLE_POINTERS, CUT_POINTER))
        elif _takes_an_address(node, subscripted):
            checks += [_wrap(array, "(", " + 0)") for array in _indexed_arrays(node)]
    return tuple(checks)


def _reads_a_variable(pointer: dict) -> bool:
    while pointer["kind"] in (PARENTHESES, *CASTS) and pointer.get("castKind") != LOAD:
        [pointer] = inner(pointer)
    return pointer.get("castKind") == LOAD


def _gives_a_pointer_its_value(assumed: dict) -> bool:
    return compares_objects(assumed) and assumed["opcode"] == EQUAL and any(map(_reads_a_variable, inner(assumed)))


def comparisons_as_written(root: dict) -> list[dict]:
    assumed, conditions = _code_of_assumptions(root), (without_casts(inner(assumption)[1]) for assumption in _assumptions(root))
    left_alone = {id(condition) for condition in conditions if _gives_a_pointer_its_value(condition)}
    compared = (node for node, is_constant in evaluated_nodes(root) if not is_constant and _compares_data(node))
    return [node for node in compared if id(node) not in left_alone and (id(node) in assumed or not compares_objects(node))]


def may_hold_a_pointer(spelled: str, typedefs: dict[str, set[str]]) -> bool:
    if _POINTER_OR_RECORD_RE.search(spelled):
        return True
    meanings = [(word, named) for word in _WORD_RE.findall(spelled) for named in typedefs.get(word, ())]
    is_named_by_its_typedef = any(word in _WORD_RE.findall(named) for word, named in meanings)
    return is_named_by_its_typedef or any(may_hold_a_pointer(named, typedefs) for _, named in meanings)


def _passed_to_a_call(declaration: dict) -> set[str]:
    initialised = [list(nodes(variable)) for variable in inner(declaration)]
    with_a_call = [parts for parts in initialised if any(part["kind"] == CALL for part in parts)]
    return {part["referencedDecl"]["id"] for parts in with_a_call for part in parts if part["kind"] == REFERENCE}


def variables_that_start_arbitrary(root: dict) -> list[tuple[dict, dict]]:
    functions = [node for node in inner(root) if node["kind"] == FUNCTION_DECL]
    is_a_harness = any(function["name"] == ENTRY_POINT for function in functions)
    if not is_a_harness and next(_assumptions(root), None) is None:
        functions = functions_of_several_units(root)
    typedefs = typedefs_of(root)
    code = [node for function in functions for node in nodes(function)]
    in_a_switch = {id(inner(node)[-1]) for node in code if node["kind"] == SWITCH}
    return [
        (declaration, variable)
        for block in code
        if block["kind"] == BLOCK and id(block) not in in_a_switch
        for declaration in inner(block)
        if declaration["kind"] == DECLARATIONS
        for variable in inner(declaration)
        if variable["kind"] == VAR_DECL and is_automatic(variable) and "init" not in variable
        if may_hold_a_pointer(type_text(variable), typedefs) and variable["id"] not in _passed_to_a_call(declaration)
    ]


def arbitrary_start_values(root: dict) -> tuple[Wrap, ...]:
    return tuple(
        _wrap(declaration, "", f" __CPROVER_havoc_object(&{variable['name']});") for declaration, variable in variables_that_start_arbitrary(root)
    )
