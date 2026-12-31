from __future__ import annotations

import re
from collections.abc import Iterator
from itertools import chain, product, repeat

from leanc.lang.clang_ast import VAR_DECL
from leanc.rules.array_lengths import array_type, start_of_the_lengths
from leanc.rules.array_sizes import VARIABLE_SIZE_RE, variable_size_in
from leanc.rules.c_text import LITERAL, WORD_RE, without_directives
from leanc.rules.clang_nodes import ADDRESS_OF, ARRAY_DECAY, BINARY_OPERATOR, REFERENCE, UNEVALUATED, type_text
from leanc.rules.clang_tree import (
    ATTRIBUTE_SUFFIX, CASTS, FIELD_DECL, INITIALISER_LIST, PARENTHESES, TYPEDEF_DECL, MisreadCode, Wrap, children, end_of_the_name, end_offset, has_source, nodes, shortened,
    shown_code, source_offset, with_shown_code,
)
from leanc.rules.constant_values import FLOAT_TO_INTEGER, EvaluatedCode
from leanc.rules.initialisers import without_digraphs
from leanc.rules.inserted_checks import NO_LENGTH_OF_AN_ARRAY, copied

__all__ = ["LENGTH_OF_A_VARIABLE", "QUOTIENT_IN_A_LENGTH", "SHARED_DECLARATION", "SHOWN_SIZE", "STEP_IN_A_LENGTH", "VARIABLE_ROWS", "lengths_of_constants", "refuse_hidden_quotients", "variable_array_checks"]

WITH_A_FIXED_TYPE, BRACKET, CONSTANT = frozenset({VAR_DECL, FIELD_DECL, TYPEDEF_DECL}), "[", "const "
DIVISION, DIVISIONS = "/", frozenset({"/", "/="})
DECLARATIONS, MOST_ELEMENTS = "DeclStmt", 0x7FFFFFFF
NO_EXPRESSIONS = ("Decl", "Type", "Attr")
WRITTEN_CAST = "CStyleCastExpr"
PARTS_OF_A_CONSTANT = CASTS | {INITIALISER_LIST, PARENTHESES, UNEVALUATED, BINARY_OPERATOR, "ConstantExpr", "ImplicitValueInitExpr", "StringLiteral"}
VARIABLE_ROWS = (
    "CBMC stores and reads the wrong elements, or stops, where the type `{type}` has a variable size; it is right only for a variable that is "
    "declared with one variable length, the first one, as in `char text[length][8];`; take a constant length, or a block of malloc"
)
STEP_IN_A_LENGTH = "`{length}` is the length of an array and changes a variable; write the change in a statement of its own"
SHARED_DECLARATION = (
    "the array `{array}` has a variable length and is declared together with `{name}`; CBMC can take the length before it computes the initial value of "
    "`{name}`, or lose the length there; declare the array in a statement of its own"
)
QUOTIENT_IN_A_LENGTH = (
    "`{length}` is a length or a place in an array type or an initialiser and divides floating-point numbers, which CBMC can round wrongly "
    "there; compute it in a variable first, or write the number"
)
SHOWN_SIZE = (
    "`{code}` is the size of a variable-length array, and CBMC can store to one element and read another one where the program compares it; use "
    "the variable that holds the length"
)
LENGTH_OF_A_VARIABLE = (
    "the variable `{name}` is the length of an array; the compiler takes its value, but CBMC keeps its name and can lose stores to such an array; "
    "make it an enumeration constant or a macro"
)
_OPENING_RE = re.compile(r"[\s)]*\[")
_STATEMENT_EXPRESSION_RE = re.compile(r"\(\s*\{")
_STEP_RE, _NAME_RE = re.compile(r"\+\+|--"), re.compile(r"[\w$]+")
_FLOATING_TYPE_RE, _FLOATING_NUMBER_RE = re.compile(r"\b(?:float|double)\b"), re.compile(r"(?<![\w$])(?:\d+\.\d*|\.\d+|\d+[eE][+-]?\d)|\b0[xX][\w.]*[pP]")
_BRACKET_RE = re.compile(rf"{LITERAL}|(?P<open>\[)|(?P<close>\])")
_BRACKET_OR_DIVISION_RE = re.compile(rf"{_BRACKET_RE.pattern}|(?P<division>/)")
_LENGTH_RE = re.compile(r"\[(\d+)\]")
_SIZEOF_RE = re.compile(r"\bsizeof\s*(?:\([^()]*\)|\w+)")
_SIZE_RE = re.compile(r"\b(?:sizeof|_Alignof|__alignof(?:__)?|__builtin_offsetof)\b\s*(?:(?P<open>\()|[*&\s]*\w+(?:\s*(?:\.|->)\s*\w+|\[[^][]*\])*)")
_PARENTHESIS_RE = re.compile(rf"{LITERAL}|(?P<open>\()|(?P<close>\))")
_OBJECT_SIZE_RE = re.compile(r"\b(?:__CPROVER_OBJECT_SIZE|__builtin_(?:dynamic_)?object_size)\b")


def _end_of_a_length(code: str, begin: int, brackets: re.Pattern[str] = _BRACKET_RE) -> int:
    depth = 1
    for bracket in brackets.finditer(code, begin):
        depth += (bracket["open"] is not None) - (bracket["close"] is not None)
        if depth == 0:
            return bracket.start()
    return len(code)


def _has_one_variable_length(declaration: dict) -> bool:
    spelled = array_type(declaration)
    begin = start_of_the_lengths(spelled) + 1
    return VARIABLE_SIZE_RE.search(spelled[_end_of_a_length(spelled, begin) :]) is None


def _refusal(node: dict) -> MisreadCode:
    return MisreadCode(VARIABLE_ROWS.format(type=shortened(with_shown_code(type_text(node)))), source_offset(node) if has_source(node) else None)


def _positive_length(declaration: dict, code: str) -> Wrap:
    opening = _OPENING_RE.match(code, end_of_the_name(declaration))
    if opening is None or not _has_one_variable_length(declaration):
        raise _refusal(declaration)
    begin, end = opening.end(), _end_of_a_length(code, opening.end())
    length = code[begin:end].encode("latin-1").decode("utf-8")
    if _STEP_RE.search(length):
        raise MisreadCode(STEP_IN_A_LENGTH.format(length=shortened(length)), begin)
    value = f"(long){copied(f'({" ".join(length.split())})')}"
    checked = f"__CPROVER_assert({value} > 0 && {value} <= {MOST_ELEMENTS}, \"{NO_LENGTH_OF_AN_ARRAY}\")"
    return Wrap(begin, end, f"({checked}, (unsigned long)(", "))")


def _reads_no_variable(value: dict, read: EvaluatedCode) -> bool:
    if read.value(value) is not None:
        return True
    is_an_address = value.get("castKind") == ARRAY_DECAY or value.get("opcode") == ADDRESS_OF
    is_a_constant = value["kind"] in PARTS_OF_A_CONSTANT and value.get("castKind") != FLOAT_TO_INTEGER and not variable_size_in(value.get("argType") or {})
    return (is_an_address or is_a_constant) and all((is_an_address and part["kind"] == REFERENCE) or _reads_no_variable(part, read) for part in children(value))


def _keeps_its_value(declared: dict, read: EvaluatedCode) -> bool:
    value = next((part for part in children(declared) if not part["kind"].endswith(ATTRIBUTE_SUFFIX)), None)
    return value is None or _reads_no_variable(value, read)


def _takes_the_length_away(declared: dict, code: str) -> bool:
    written = without_directives(code[end_of_the_name(declared) : end_offset(declared)])
    return _STATEMENT_EXPRESSION_RE.search(written) is not None or any(part["kind"] in (WRITTEN_CAST, UNEVALUATED) for part in nodes(declared))


def _refuse_a_shared_declaration(declared: list[dict], read: EvaluatedCode, code: str) -> None:
    variables = [node for node in declared if node["kind"] == VAR_DECL]
    arrays = [node for node in variables if variable_size_in(node.get("type") or {})]
    for array, other in product(arrays, variables):
        length = _NAME_RE.findall(read.text.encode("utf-8")[end_of_the_name(array) : end_offset(array)].decode("utf-8"))
        is_behind = end_of_the_name(array) < end_of_the_name(other)
        is_taken_early = other is not array and ((other.get("init") and other["name"] in length) or not _keeps_its_value(other, read))
        if is_taken_early or (is_behind and _takes_the_length_away(other, code)):
            raise MisreadCode(SHARED_DECLARATION.format(array=array["name"], name=other["name"]), source_offset(array))


def _checks(read: EvaluatedCode, code: str) -> Iterator[Wrap]:
    text = read.text
    for node in nodes(read.root):
        if node["kind"] == DECLARATIONS:
            _refuse_a_shared_declaration(children(node), read, code)
        if node["kind"] == UNEVALUATED and any(variable_size_in(operand.get("type") or {}) for operand in children(node)):
            raise MisreadCode(SHOWN_SIZE.format(code=shown_code(text, node)), source_offset(node))
        if not variable_size_in(node.get("type") or {}):
            continue
        is_an_array = start_of_the_lengths(array_type(node)) is not None
        if node["kind"] == VAR_DECL and is_an_array:
            yield _positive_length(node, code)
        elif not node["kind"].endswith(NO_EXPRESSIONS) and not (is_an_array and node["kind"] in (REFERENCE, PARENTHESES)):
            raise _refusal(node)


def _divisions_in_the_tree(root: dict, code: str) -> set[int]:
    divided = (children(node) for node in nodes(root) if node.get("opcode") in DIVISIONS)
    return {code.find(DIVISION, end_offset(dividend), source_offset(divisor)) for dividend, divisor in divided}


def _names_a_floating_number(code: str) -> bool:
    return _FLOATING_TYPE_RE.search(code) is not None or _FLOATING_NUMBER_RE.search(code) is not None


def _without_sizes(length: str) -> str:
    kept, end = [], 0
    while (size := _SIZE_RE.search(length, end)) is not None:
        kept.append(length[end : size.start()])
        end = _end_of_a_length(length, size.end(), _PARENTHESIS_RE) + 1 if size["open"] else size.end()
    return " ".join([*kept, length[end:]])


def refuse_hidden_quotients(root: dict, text: str) -> None:
    code = without_directives(_code(text))
    if not _names_a_floating_number(code):
        return
    shown, opened, divides = _divisions_in_the_tree(root, code), [0], set()
    floating = {node.get("name") for node in nodes(root) if _FLOATING_TYPE_RE.search(type_text(node))}
    for token in _BRACKET_OR_DIVISION_RE.finditer(code):
        if token["open"]:
            opened.append(token.end())
        elif token["close"] and len(opened) > 1:
            begin = opened.pop()
            numbers = _without_sizes(code[begin : token.start()]) if begin in divides else ""
            if _names_a_floating_number(numbers) or not floating.isdisjoint(WORD_RE.findall(numbers)):
                raise MisreadCode(QUOTIENT_IN_A_LENGTH.format(length=shortened(code[begin : token.start()])), begin)
        elif token["division"] and token.start() not in shown:
            divides.add(opened[-1])


def _own_lengths(declaration: dict, code: str) -> Iterator[tuple[int, int]]:
    end = end_of_the_name(declaration)
    while (opening := _OPENING_RE.match(code, end)) is not None:
        inside = _end_of_a_length(code, opening.end())
        yield opening.end(), inside
        end = inside + 1


def _numbers_for_constants(root: dict, code: str) -> Iterator[Wrap]:
    constants = {node["name"] for node in nodes(root) if node["kind"] == VAR_DECL and node.get("init") and type_text(node).startswith(CONSTANT)}
    declarations = [node for node in nodes(root) if node["kind"] in WITH_A_FIXED_TYPE and has_source(node)] if constants else []
    for declaration in declarations:
        spelled = array_type(declaration)
        if BRACKET not in spelled or variable_size_in(declaration["type"]):
            continue
        start = start_of_the_lengths(spelled)
        values = [] if start is None else _LENGTH_RE.findall(spelled, start)
        for (begin, end), value in zip(_own_lengths(declaration, code), chain(values, repeat(None))):
            named = constants.intersection(WORD_RE.findall(_SIZEOF_RE.sub("", code[begin:end])))
            if named and value is None:
                raise MisreadCode(LENGTH_OF_A_VARIABLE.format(name=min(named)), begin)
            if named:
                yield Wrap(begin, end, f"(1 ? {value} : (", "))")


def _code(text: str) -> str:
    return without_digraphs(text.encode("utf-8").decode("latin-1"))


def lengths_of_constants(root: dict, text: str) -> tuple[Wrap, ...]:
    return tuple(_numbers_for_constants(root, _code(text)))


def variable_array_checks(read: EvaluatedCode) -> tuple[Wrap, ...]:
    code = _code(read.text)
    checks = tuple(_checks(read, code))
    shown = _OBJECT_SIZE_RE.search(code) if checks else None
    if shown is not None:
        raise MisreadCode(SHOWN_SIZE.format(code=shown.group()), shown.start())
    return checks
