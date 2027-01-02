from __future__ import annotations

import re
from collections.abc import Iterable, Iterator
from dataclasses import dataclass

from leanc.lang.clang_ast import FUNCTION_DECL, VAR_DECL, is_constant_object
from leanc.rules import clang_tree
from leanc.rules.c_names import C23_STRING_TO_NUMBER_FUNCTIONS, STRING_TO_NUMBER_FUNCTIONS
from leanc.rules.clang_nodes import (
    ADDRESS_OF, ARRAY_DECAY, BINARY_OPERATOR, CALL, DEREFERENCE, LOAD, REFERENCE, STEPS, SUBSCRIPT, UNARY_OPERATOR, called_function,
    callee_name, inner, nodes, type_text, variables,
)
from leanc.rules.clang_tree import (
    CASTS, CODE_IN_A_TYPE, COMPOUND_ASSIGNMENT, EXTENSION, MEMBER, PARENTHESES, SELECTIONS, TYPEDEF_DECL, RefusedCode, Wrap, children, end_offset,
    source_offset,
)
from leanc.rules.constant_values import EvaluatedCode
from leanc.rules.inserted_checks import CHECKED_VALUE, LEFT_VALUE, WRITES_TO_A_LITERAL, checked_value, copied
from leanc.rules.library_models import CPROVER_NAME_PREFIX, EXACT_QUOTIENTS, FORMAT_ARGUMENT, HIDDEN_PLACE, MEASURED_MODELS, OWN_MODELS, TEXT_ENDS, TEXT_WRITERS
from leanc.rules.named_arrays import ARRAY_CHECK_FUNCTIONS
from leanc.rules.object_lifetimes import COMPOUND_LITERAL, STATEMENTS_THAT_ARE_BLOCKS

__all__ = [
    "ASSIGNMENTS", "ATOMIC_ACCESS", "LITERAL_TEST", "MAY_WRITE_TO_A_LITERAL", "PART_OF_A_NUMBER", "POINTER_TO_A_CONSTANT", "READERS",
    "VECTOR_LENGTH", "WRITERS", "WRITERS_OF_BYTES", "LiteralWrite", "constant_variables", "has_an_unknown_element_type", "kept_addresses",
    "literal_test", "literal_writes", "literals_behind_pointers", "may_be_written_through", "pointers_to", "refuse_added_names",
    "writers_used_as_values", "written_through",
]

STRING_LITERAL, NAME_OF_THE_FUNCTION = "StringLiteral", "PredefinedExpr"
LITERALS = frozenset({STRING_LITERAL, NAME_OF_THE_FUNCTION})
ATOMIC_ACCESS = "AtomicExpr"
CONDITIONAL = "ConditionalOperator"
READ_WITHOUT_ITS_PARTS = frozenset({MEMBER, SUBSCRIPT, COMPOUND_LITERAL, NAME_OF_THE_FUNCTION})
ONLY_THE_LAST, OFFSETS = ",", frozenset({"+", "-"})
READS_NO_MORE_THAN_THE_ADDRESS = frozenset({"==", "!=", "<", ">", "<=", ">=", "&&", "||", "!"})
CASTS_THAT_KEEP_NO_POINTER = frozenset({LOAD, "PointerToBoolean", "PointerToIntegral", "ToVoid"})
AROUND_A_PLACE = frozenset({PARENTHESES, MEMBER, SUBSCRIPT, *CASTS, *SELECTIONS})
PART_OF_A_NUMBER = frozenset({"__real", "__imag", EXTENSION})
ASSIGNMENTS = STEPS | {"="}
VECTOR_LENGTH = " * sizeof("
CONST, TYPE_SUFFIX = "const", "Type"
REFERS_TO_ANOTHER_TYPE = frozenset({"PointerType", "BlockPointerType", "FunctionProtoType", "FunctionNoProtoType"})
LITERAL_TEST = "__VERIFIER_in_a_literal"
POINTER_TO_A_CONSTANT = "__VERIFIER_constant_"
DECLARED = f"_Bool {LITERAL_TEST}(const void *);"
SIZE_TYPE = "unsigned long"
POSITION_OF_THE_SIZE = {
    "memcpy": 2, "memmove": 2, "memset": 2, "__builtin_memset": 2, "strncpy": 2, "bzero": 1, "__CPROVER_havoc_slice": 1,
    "snprintf": 1,
}
STORES_ITS_ARGUMENT = STRING_TO_NUMBER_FUNCTIONS | C23_STRING_TO_NUMBER_FUNCTIONS
WRITERS_OF_BYTES: frozenset[str] = frozenset(
    {"strcpy", "strcat", "strncat", "sprintf", "__atomic_clear", "__atomic_test_and_set", "__CPROVER_havoc_object", *POSITION_OF_THE_SIZE}
)
WRITERS: frozenset[str] = WRITERS_OF_BYTES | STORES_ITS_ARGUMENT | {"time"}
WRITTEN_ARGUMENTS = dict.fromkeys(STORES_ITS_ARGUMENT, (1,)) | {
    "__atomic_load_n": (), "__atomic_load": (1,), "__atomic_exchange": (0, 2), "__atomic_compare_exchange": (0, 1),
    "__atomic_compare_exchange_n": (0, 1),
}
READERS: frozenset[str] = (OWN_MODELS | MEASURED_MODELS | {"__assert_fail"}) - {"strchr", "strrchr"} - STORES_ITS_ARGUMENT
MAY_WRITE_TO_A_LITERAL = (
    "a string literal or a const object goes through a function pointer to a parameter that is no pointer to const, and the program uses a "
    "library function that writes, such as strcpy, as a value: the call may write to it"
)
_ATOMIC_RE, _OVERFLOW_CHECK_RE = re.compile(r"__(?:atomic|sync)_\w+"), re.compile(r"__builtin_\w+_overflow")
_POINTER_TO_CONST_RE = re.compile(r"\bconst\b[^*]*\*[^*]*$")
_NO_POINTER_TO_DATA_RE = re.compile(r"\)\(|__va_list_tag|^[^*]*$")
_ELEMENT_RE = re.compile(r"(?P<qualifiers>(?:(?:const|volatile) )*)(?P<name>[\w ]+|typeof ?\(.*\))(?:\[\d*\])+")
_FUNCTION_RE = re.compile(r'\w+(?=\(|"$)')


def _flows_on(node: dict) -> list[dict]:
    parts = children(node)
    if node["kind"] in (*CASTS, PARENTHESES, SUBSCRIPT, MEMBER) or node.get("opcode") in (ADDRESS_OF, DEREFERENCE):
        return parts
    if node["kind"] == CONDITIONAL or node.get("opcode") == ONLY_THE_LAST:
        return parts[1:]
    return parts if node["kind"] == BINARY_OPERATOR and node["opcode"] in OFFSETS else []


def _with_what_flows_into(node: dict) -> Iterator[dict]:
    return clang_tree.nodes(node, _flows_on)


def _pointer_type(node: dict) -> str:
    return type_text(node).replace(VECTOR_LENGTH, "")


def _is_a_pointer(node: dict) -> bool:
    return "*" in _pointer_type(node)


def may_be_written_through(pointer: dict) -> bool:
    spelled = _pointer_type(pointer)
    return _POINTER_TO_CONST_RE.search(spelled) is None and _NO_POINTER_TO_DATA_RE.search(spelled) is None


def _uses_that_keep_no_pointer(node: dict) -> list[dict]:
    parts = children(node)
    if node["kind"] in CASTS:
        return parts if node.get("castKind") in CASTS_THAT_KEEP_NO_POINTER else []
    if node["kind"] in STATEMENTS_THAT_ARE_BLOCKS or node.get("opcode") in READS_NO_MORE_THAN_THE_ADDRESS:
        return parts
    if node["kind"] == CONDITIONAL or node.get("opcode") == ONLY_THE_LAST:
        return parts[:1]
    called, name = (called_function(node), callee_name(node) or "") if node["kind"] == CALL else (None, "")
    if called in TEXT_WRITERS:
        return parts[2:]
    if called in FORMAT_ARGUMENT or name.startswith(CPROVER_NAME_PREFIX) and name not in WRITERS:
        return parts[1:]
    return [part for part in parts[1:] if not may_be_written_through(part)] if called in READERS else []


def _takes_an_address(node: dict) -> bool:
    return node.get("castKind") == ARRAY_DECAY or (node["kind"] == UNARY_OPERATOR and node["opcode"] == ADDRESS_OF)


def _inside_the_array(node: dict) -> list[dict]:
    return [] if node["kind"] in READ_WITHOUT_ITS_PARTS or node.get("opcode") == DEREFERENCE else children(node)


def _written(text: str, node: dict) -> str:
    return text.encode("utf-8")[source_offset(node) : end_offset(node)].decode("utf-8").replace("\n", " ")


def _object_in_cbmc(text: str, literal: dict) -> str:
    if literal["kind"] == STRING_LITERAL:
        return _written(text, literal)
    [spelled] = children(literal)
    function = _FUNCTION_RE.search(spelled["value"])
    return spelled["value"] if function is None else f'"{function[0]}"'


def _described_type(node: dict) -> dict | None:
    return next((part for part in children(node) if part["kind"].endswith(TYPE_SUFFIX)), None)


def _names_a_constant_type(typedef: dict) -> bool:
    described = _described_type(typedef)
    while described is not None and described["kind"] not in REFERS_TO_ANOTHER_TYPE:
        if CONST in described.get("qualifiers", "").split():
            return True
        described = _described_type(described)
    return False


def constant_variables(root: dict) -> set[str]:
    declared = [node for node in nodes(root) if node["kind"] in (VAR_DECL, TYPEDEF_DECL)]
    constant_types = {node["name"] for node in declared if node["kind"] == TYPEDEF_DECL and _names_a_constant_type(node)}

    def is_constant(node: dict) -> bool:
        element = _ELEMENT_RE.fullmatch(type_text(node))
        return is_constant_object(node) or (element is not None and (CONST in element["qualifiers"] or element["name"] in constant_types))

    return {node["id"] for node in declared if node["kind"] == VAR_DECL and is_constant(node)}


def has_an_unknown_element_type(array: dict) -> bool:
    element = _ELEMENT_RE.fullmatch(type_text(array))
    return element is not None and "(" in element["name"] and CONST not in element["qualifiers"]


def kept_addresses(root: dict) -> list[dict]:
    dropped = {id(part) for node in nodes(root) for use in _uses_that_keep_no_pointer(node) for part in _with_what_flows_into(use)}
    return [node for node in nodes(root) if _takes_an_address(node) and id(node) not in dropped]


def literals_behind_pointers(root: dict, text: str) -> frozenset[str]:
    arrays = (part for node in kept_addresses(root) for part in clang_tree.nodes(children(node)[0], _inside_the_array))
    return frozenset(_object_in_cbmc(text, part) for part in arrays if part["kind"] in LITERALS)


def writers_used_as_values(root: dict) -> frozenset[str]:
    calls = [node for node in nodes(root) if node["kind"] == CALL and called_function(node) in WRITERS]
    called = {id(part) for call in calls for part in nodes(inner(call)[0])}
    functions = (
        node["referencedDecl"].get("name")
        for node in nodes(root)
        if node["kind"] == REFERENCE and node["referencedDecl"]["kind"] == FUNCTION_DECL and id(node) not in called
    )
    return WRITERS.intersection(functions)


def pointers_to(place: dict) -> list[dict]:
    parts = children(place)
    if place["kind"] in LITERALS:
        return [place]
    if place.get("isArrow") or place.get("opcode") == DEREFERENCE:
        return parts
    if place["kind"] == SUBSCRIPT:
        parts = list(filter(_is_a_pointer, parts)) or parts[:1]
        if parts[0].get("castKind") != ARRAY_DECAY and _is_a_pointer(parts[0]):
            return parts
    is_around = place["kind"] in AROUND_A_PLACE or place.get("opcode") in PART_OF_A_NUMBER
    return [pointer for part in parts for pointer in pointers_to(part)] if is_around else []


def _names_a_writable_object(pointer: dict, constants: set[str]) -> bool:
    parts = children(pointer)
    if _takes_an_address(pointer):
        return not pointers_to(parts[0]) and constants.isdisjoint(declared["id"] for declared in variables(parts[0]))
    if pointer["kind"] == BINARY_OPERATOR and pointer["opcode"] in OFFSETS:
        return any(_names_a_writable_object(part, constants) for part in filter(_is_a_pointer, parts))
    return pointer["kind"] in (PARENTHESES, *CASTS) and _names_a_writable_object(parts[0], constants)


@dataclass(frozen=True)
class LiteralWrite:
    pointer: dict
    type_name: str
    is_certain: bool = True
    call: dict | None = None
    size: dict | None = None

    @property
    def checks(self) -> tuple[Wrap, ...]:
        if self.size is None:
            failure = WRITES_TO_A_LITERAL if self.is_certain else MAY_WRITE_TO_A_LITERAL
            return (checked_value(self.pointer, f"{DECLARED} __typeof__({copied(self.type_name)})", f"!{LITERAL_TEST}({CHECKED_VALUE})", failure),)
        writes_elsewhere = f"{CHECKED_VALUE} == 0 || !{LITERAL_TEST}({LEFT_VALUE})"
        return (
            _around(self.call, f"({{ void *{LEFT_VALUE} = 0; ", "; })"),
            _around(self.pointer, f"({LEFT_VALUE} = (", "))"),
            checked_value(self.size, f"{DECLARED} {SIZE_TYPE}", writes_elsewhere, WRITES_TO_A_LITERAL),
        )


def refuse_added_names(text: str) -> None:
    for name in (LITERAL_TEST, POINTER_TO_A_CONSTANT, TEXT_ENDS, HIDDEN_PLACE, *EXACT_QUOTIENTS, *ARRAY_CHECK_FUNCTIONS):
        if name in text:
            raise RefusedCode(f"the text holds the name {name}, which Lean C gives to something that it adds to the program")


def _any_of(conditions: list[str]) -> str:
    half = len(conditions) // 2
    return f"({_any_of(conditions[:half])} || {_any_of(conditions[half:])})" if half else "".join(conditions) or "0"


def literal_test(literals: Iterable[str]) -> str:
    kept = sorted(literals)
    constants = [f"extern const void *const *const {name};\n" for name in kept if name.startswith(POINTER_TO_A_CONSTANT)]
    objects = [f"*{name}" if name.startswith(POINTER_TO_A_CONSTANT) else name for name in kept]
    in_one_of_them = _any_of([f"__CPROVER_same_object({CHECKED_VALUE}, {name})" for name in objects])
    body = f"{{\n__CPROVER_HIDE:;\n    return {in_one_of_them};\n}}\n"
    return f'#line 1 "<builtin-library-{LITERAL_TEST}>"\n{"".join(constants)}_Bool {LITERAL_TEST}(const void *{CHECKED_VALUE})\n{body}'


def _around(node: dict, opening: str, closing: str) -> Wrap:
    return Wrap(source_offset(node), end_offset(node), opening, closing)


def written_through(called: str | None, arguments: list[dict]) -> list[dict]:
    if called is None:
        return arguments
    if called in WRITTEN_ARGUMENTS:
        return [arguments[position] for position in WRITTEN_ARGUMENTS[called] if position < len(arguments)]
    if called in WRITERS or _ATOMIC_RE.fullmatch(called):
        return arguments[:1]
    return arguments[-1:] if _OVERFLOW_CHECK_RE.fullmatch(called) else []


def _writes(node: dict, text: str) -> Iterator[LiteralWrite]:
    parts = children(node)
    if node["kind"] == COMPOUND_ASSIGNMENT or node.get("opcode") in ASSIGNMENTS:
        for pointer in pointers_to(parts[0]):
            yield LiteralWrite(pointer, f"&*({_written(text, pointer)})")
    elif node["kind"] in (CALL, ATOMIC_ACCESS):
        is_call = node["kind"] == CALL
        called, arguments = (called_function(node), parts[1:]) if is_call else (node.get("name"), sorted(parts, key=source_offset))
        if POSITION_OF_THE_SIZE.get(called, len(arguments)) < len(arguments):
            yield LiteralWrite(arguments[0], "void *", call=node, size=arguments[POSITION_OF_THE_SIZE[called]])
        else:
            for pointer in filter(may_be_written_through, written_through(called, arguments)):
                spelled = type_text(pointer)
                yield LiteralWrite(pointer, f"&*({_written(text, pointer)})" if CODE_IN_A_TYPE in spelled else spelled, called is not None)


def literal_writes(code: EvaluatedCode) -> tuple[LiteralWrite, ...]:
    constants = constant_variables(code.root)
    return tuple(write for node in code.executed for write in _writes(node, code.text) if not _names_a_writable_object(write.pointer, constants))
