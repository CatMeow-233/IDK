from __future__ import annotations

import re

from leanc.rules.clang_tree import Wrap, end_offset, source_offset

__all__ = [
    "BEHIND_THE_OBJECT",
    "BEYOND_THE_BIT_FIELD",
    "BEYOND_THE_FLOAT",
    "BEYOND_THE_NARROW_TYPE",
    "BYTE",
    "COMMENT_START",
    "CUT_POINTER",
    "CHECKED_VALUE",
    "INSERTED_NAME_RE",
    "INSERTED_PREFIX",
    "KNOWN_OBJECT",
    "LEFT_VALUE",
    "MISSING_RETURN",
    "NOT_A_NUMBER",
    "NOT_NULL",
    "NO_LENGTH_OF_AN_ARRAY",
    "NO_TRUTH_VALUE",
    "OUTSIDE_THE_ARRAY",
    "OUTSIDE_THE_NAMED_ARRAY",
    "OUTSIDE_THE_POINTED_ARRAY",
    "OUT_OF_RANGE",
    "PROPERTY_CLASS_OF_INSERTED_CHECKS",
    "OPEN_ORDER",
    "OTHER_ARGUMENT",
    "REPLACED_MEMBER",
    "REPORTED_FAILURE",
    "RIGHT_VALUE",
    "TEXT_BEYOND_THE_ARRAY",
    "TEXT_WITHOUT_AN_END",
    "WRITES_TO_A_LITERAL",
    "ZERO_DIVISOR",
    "asserted_before",
    "can_be_read",
    "checked_byte",
    "checked_place",
    "checked_value",
    "copied",
    "instead_of",
    "places_are_apart",
    "size_in_bytes",
    "size_of_an_element",
    "taken_out",
    "without_inserted_sizes",
]

INSERTED_PREFIX, BYTE = "lean_c_", "unsigned char"
INSERTED_NAME_RE = re.compile(rf"(?<![\w$]){INSERTED_PREFIX}\w*")
COMMENT_START, COMMENT_END = "/* ", " */"
SIZE_MARK = f"/*{INSERTED_PREFIX}size*/"
INSERTED_SIZE_RE = re.compile(rf"{re.escape(SIZE_MARK)}.*?{re.escape(SIZE_MARK)}")
CHECKED_VALUE, LEFT_VALUE, RIGHT_VALUE = f"{INSERTED_PREFIX}value", f"{INSERTED_PREFIX}left", f"{INSERTED_PREFIX}right"
OUT_OF_RANGE = "arithmetic overflow on float to integer type conversion (the value does not fit the type or the bit-field, or is not a number)"
OUTSIDE_THE_ARRAY = "array index outside the bounds of the array that the expression names"
OUTSIDE_THE_NAMED_ARRAY = "a library function reads or writes outside the array that its argument names"
OUTSIDE_THE_POINTED_ARRAY = "a pointer reads or writes outside the array that it was made from"
BEHIND_THE_OBJECT = "a store behind the end of the object that the pointer points into"
TEXT_BEYOND_THE_ARRAY = "text that does not fit in the array that"
TEXT_WITHOUT_AN_END = "text that cannot be read to its end in the array that"
NO_LENGTH_OF_AN_ARRAY = "the length of a variable-length array is not positive, or too large"
ZERO_DIVISOR = "division by zero (floating point, a zero of either sign)"
NOT_A_NUMBER = "NaN on * (zero times infinity)"
BEYOND_THE_FLOAT = "arithmetic overflow on floating-point narrowing"
BEYOND_THE_BIT_FIELD = "arithmetic overflow on integer to bit-field type conversion"
BEYOND_THE_NARROW_TYPE = "arithmetic overflow on type conversion of the result of ++ or --"
NO_TRUTH_VALUE = "a _Bool whose byte is neither 0 nor 1"
WRITES_TO_A_LITERAL = "write to a string literal or a const object, which stops the compiled program"
NOT_NULL = "a pointer that the program uses is not NULL"
KNOWN_OBJECT = "CBMC knows the place that a pointer of the program points to"
CUT_POINTER = "a memory function writes a part of a pointer: count the pointers, not what they point to (sizeof p, not sizeof *p)"
OTHER_ARGUMENT = (
    "va_arg reads a type that the caller did not pass there (a char, short or _Bool arrives as int, a float as double), or reads behind the last argument"
)
OPEN_ORDER = "one part of an expression changes what another part reads or changes, in an open order; compute one part in a statement of its own first"
REPLACED_MEMBER = "a struct literal reads what an earlier member of it has replaced; store the literal in a second variable first"
REPORTED_FAILURE = "the harness reports a failure here: abort(), or a status other than 0 from exit() or main()"
MISSING_RETURN = "a function that returns a value ends here without returning one"
PROPERTY_CLASS_OF_INSERTED_CHECKS = {
    OUT_OF_RANGE: "overflow",
    OUTSIDE_THE_ARRAY: "array_bounds",
    OUTSIDE_THE_NAMED_ARRAY: "array_bounds",
    OUTSIDE_THE_POINTED_ARRAY: "array_bounds",
    BEHIND_THE_OBJECT: "pointer_dereference",
    TEXT_BEYOND_THE_ARRAY: "array_bounds",
    TEXT_WITHOUT_AN_END: "precondition_instance",
    NO_LENGTH_OF_AN_ARRAY: "array_bounds",
    ZERO_DIVISOR: "division-by-zero",
    NOT_A_NUMBER: "NaN",
    BEYOND_THE_FLOAT: "overflow",
    BEYOND_THE_BIT_FIELD: "overflow",
    BEYOND_THE_NARROW_TYPE: "overflow",
    NO_TRUTH_VALUE: "truth-value",
    WRITES_TO_A_LITERAL: "string-literal",
    NOT_NULL: "pointer_dereference",
    KNOWN_OBJECT: "pointer_dereference",
    CUT_POINTER: "pointer_dereference",
    OTHER_ARGUMENT: "variable-argument",
    OPEN_ORDER: "evaluation-order",
    REPLACED_MEMBER: "evaluation-order",
    REPORTED_FAILURE: "reported-failure",
    MISSING_RETURN: "missing-return",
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


def taken_out(code: bytes, begin: int, end: int, operator: str) -> Wrap | None:
    if code[begin:end].strip() != operator.encode():
        return None
    start = code.index(operator.encode(), begin)
    return Wrap(start, start + len(operator.removesuffix("=")), COMMENT_START, COMMENT_END)


def instead_of(begin: int, end: int, code: str = "") -> Wrap:
    return Wrap(begin, end, COMMENT_START, f"{COMMENT_END}{code}")


def copied(code: str) -> str:
    return f"{SIZE_MARK}{code}{SIZE_MARK}"


def _size_of(place: str) -> str:
    return copied(f"sizeof({place})")


def size_in_bytes(place: str) -> str:
    return f"(long){_size_of(place)}"


def size_of_an_element(array: str) -> str:
    return _size_of(f"({array})[0]")


def can_be_read(member: str, holder: str) -> str:
    size = f"__CPROVER_POINTER_OFFSET(&({member})) - __CPROVER_POINTER_OFFSET({holder}) + {_size_of(member)}"
    return f"__CPROVER_r_ok({holder}, {size})"


def places_are_apart(one: str, other: str, one_is_a_pointer: bool = False, other_is_a_pointer: bool = False) -> str:
    first, second = one if one_is_a_pointer else f"&({one})", other if other_is_a_pointer else f"&({other})"
    other_objects = f"!__CPROVER_same_object({first}, {second})"
    if one_is_a_pointer or other_is_a_pointer:
        return other_objects
    begin, end = f"__CPROVER_POINTER_OFFSET({first})", f"__CPROVER_POINTER_OFFSET({second})"
    return f"{other_objects} || {begin} + {_size_of(one)} <= {end} || {end} + {_size_of(other)} <= {begin}"


def without_inserted_sizes(text: str) -> str:
    return INSERTED_SIZE_RE.sub(lambda size: " " * len(size[0]), text)
