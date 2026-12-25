from __future__ import annotations

import re

from leanc.rules.clang_tree import Wrap, end_offset, source_offset

__all__ = [
    "BEYOND_THE_BIT_FIELD",
    "BEYOND_THE_FLOAT",
    "BEYOND_THE_NARROW_TYPE",
    "BYTE",
    "CHECKED_VALUE",
    "INSERTED_NAME_RE",
    "INSERTED_PREFIX",
    "KNOWN_OBJECT",
    "LEFT_VALUE",
    "NOT_A_NUMBER",
    "NOT_NULL",
    "NO_TRUTH_VALUE",
    "OUTSIDE_THE_ARRAY",
    "OUT_OF_RANGE",
    "PROPERTY_CLASS_OF_INSERTED_CHECKS",
    "RIGHT_VALUE",
    "TEXT_BEYOND_THE_ARRAY",
    "WRITES_TO_A_LITERAL",
    "ZERO_DIVISOR",
    "asserted_before",
    "checked_byte",
    "checked_place",
    "checked_value",
    "size_of_an_element",
    "without_inserted_sizes",
]

INSERTED_PREFIX, BYTE = "lean_c_", "unsigned char"
INSERTED_NAME_RE = re.compile(rf"(?<![\w$]){INSERTED_PREFIX}\w*")
SIZE_MARK = f"/*{INSERTED_PREFIX}size*/"
INSERTED_SIZE_RE = re.compile(rf"{re.escape(SIZE_MARK)}.*?{re.escape(SIZE_MARK)}")
CHECKED_VALUE, LEFT_VALUE, RIGHT_VALUE = f"{INSERTED_PREFIX}value", f"{INSERTED_PREFIX}left", f"{INSERTED_PREFIX}right"
OUT_OF_RANGE = "arithmetic overflow on float to integer type conversion (the value does not fit the type, or is not a number)"
OUTSIDE_THE_ARRAY = "array index outside the bounds of the array that the expression names"
TEXT_BEYOND_THE_ARRAY = "text written beyond the end of the array that the expression names"
ZERO_DIVISOR = "division by zero (floating point, a zero of either sign)"
NOT_A_NUMBER = "NaN on * (zero times infinity)"
BEYOND_THE_FLOAT = "arithmetic overflow on floating-point narrowing"
BEYOND_THE_BIT_FIELD = "arithmetic overflow on integer to bit-field type conversion"
BEYOND_THE_NARROW_TYPE = "arithmetic overflow on type conversion of the result of ++ or --"
NO_TRUTH_VALUE = "a _Bool whose byte is neither 0 nor 1"
WRITES_TO_A_LITERAL = "write to a string literal, which stops the compiled program"
NOT_NULL = "a pointer that the program uses is not NULL"
KNOWN_OBJECT = "CBMC knows the place that a pointer of the program points to"
PROPERTY_CLASS_OF_INSERTED_CHECKS = {
    OUT_OF_RANGE: "overflow",
    OUTSIDE_THE_ARRAY: "array_bounds",
    TEXT_BEYOND_THE_ARRAY: "array_bounds",
    ZERO_DIVISOR: "division-by-zero",
    NOT_A_NUMBER: "NaN",
    BEYOND_THE_FLOAT: "overflow",
    BEYOND_THE_BIT_FIELD: "overflow",
    BEYOND_THE_NARROW_TYPE: "overflow",
    NO_TRUTH_VALUE: "truth-value",
    WRITES_TO_A_LITERAL: "string-literal",
    NOT_NULL: "pointer_dereference",
    KNOWN_OBJECT: "pointer_dereference",
}


def _around(node: dict, opening: str, closing: str) -> Wrap:
    return Wrap(source_offset(node), end_offset(node), opening, closing)


def _asserted(condition: str, failure: str) -> str:
    return f'); __CPROVER_assert({condition}, "{failure}"); {CHECKED_VALUE}; }})'


def asserted_before(node: dict, condition: str, failure: str) -> Wrap:
    return _around(node, f'(__CPROVER_assert({condition}, "{failure}"), (', "))")


def checked_value(node: dict, type_name: str, condition: str, failure: str) -> Wrap:
    return _around(node, f"({{ {type_name} {CHECKED_VALUE} = (", _asserted(condition, failure))


def checked_byte(place: dict, condition: str, failure: str) -> Wrap:
    return _around(place, f"({{ {BYTE} {CHECKED_VALUE} = *({BYTE} *)&(", _asserted(condition, failure))


def checked_place(place: dict, type_name: str, condition: str, failure: str) -> Wrap:
    return _around(place, f"(*({{ {type_name} *{CHECKED_VALUE} = ({type_name} *)&(", f"{_asserted(condition, failure)})")


def size_of_an_element(array: str) -> str:
    return f"{SIZE_MARK}sizeof(({array})[0]){SIZE_MARK}"


def without_inserted_sizes(text: str) -> str:
    return INSERTED_SIZE_RE.sub(lambda size: " " * len(size[0]), text)
