from __future__ import annotations

import struct
from dataclasses import replace
from typing import Any

import pytest

from leanc.backends.cbmc.replay_inputs import ALLOCATION_ID, InputKind, InputSites, MemoryImage, Place, memory_image, replay_inputs

HARNESS = "harness/h.c"
LIBRARY = "<builtin-library-{name}>"
SITES = InputSites(
    functions={"nondet_int": 1, "nondet_pair": 2},
    variables={Place(HARNESS, 4, "x"): 3, Place(HARNESS, 9, "i"): None},
    assigned={Place(HARNESS, 7, "x"): "nondet_int"},
)


def integer(value: int, width: int = 32, spelled: str = "signed int") -> dict:
    return {"name": "integer", "type": spelled, "width": width, "binary": format(value % (1 << width), f"0{width}b")}


def pointer(data: str) -> dict:
    return {"name": "pointer", "data": data, "type": "int *"}


def members(**values: dict) -> dict:
    return {"name": "struct", "members": [{"name": name, "value": value} for name, value in values.items()]}


def elements(*values: dict, first: int = 0) -> dict:
    return {"name": "array", "elements": [{"index": index, "value": value} for index, value in enumerate(values, first)]}


BIT_FIELDS = members(low=integer(-2, 3), high=integer(17, 5), rest=integer(0, 24))
FLOATING = {"name": "float", "width": 64, "binary": format(struct.unpack("<Q", struct.pack("<d", 2.5))[0], "064b")}


@pytest.mark.parametrize(
    ("value", "content", "shape"),
    [
        (integer(0x01020304), b"\4\3\2\1", b"s..."),
        (integer(-2, 16), b"\xfe\xff", b"s."),
        (integer(9, 16, "const unsigned short int"), b"\x09\0", b"u."),
        (integer(0b1001, 8, "_Bool"), b"\1", b"b"),
        (integer(0, 8, "const _Bool"), b"\0", b"b"),
        (FLOATING, struct.pack("<d", 2.5), b"f......."),
        (pointer("NULL"), bytes(8), b"p......."),
        (pointer("((int *)NULL)"), bytes(8), b"p......."),
        (members(a=integer(1, 8), pad=integer(0, 24), b=integer(5)), b"\1\0\0\0\5\0\0\0", b"ss..s..."),
        (BIT_FIELDS, bytes([0b110 | 17 << 3, 0, 0, 0]), b"us.."),
        (elements(integer(7, 8), integer(8, 8)), b"\7\x08", b"ss"),
        (elements(), b"", b""),
    ],
)
def test_the_image_of_a_value_is_its_bytes_in_memory(value, content, shape):
    assert memory_image(value) == MemoryImage(content, shape, exact=True)


@pytest.mark.parametrize(
    "value", [pointer("x!0@1"), pointer("((int *)NULL) + 3"), {"name": "unknown"}, {"name": "float", "width": 128, "binary": "1" * 128}]
)
def test_a_value_without_a_native_counterpart_is_zero_and_marked(value):
    image = memory_image(value)
    size = len(image.content)
    assert image == MemoryImage(bytes(size), b"p".ljust(size, b"."), exact=False) and size in (8, 16)


@pytest.mark.parametrize(
    "value",
    [
        {"name": "union", "member": {"name": "a", "value": integer(1)}},
        {"name": "boolean", "binary": "1", "data": True},
        elements(integer(1), first=1),
        integer(1, 3),
        {"name": "integer", "data": "5"},
        None,
        {},
    ],
)
def test_a_value_of_unknown_shape_has_no_image(value):
    assert memory_image(value) is None


def assigned(name: str, value: Any, line: int, file: str = HARNESS, hidden: bool = False) -> dict:
    return {
        "stepType": "assignment", "lhs": name, "value": value, "hidden": hidden, "sourceLocation": {"file": file, "line": str(line)},
    }


def edge(kind: str, name: str, file: str = HARNESS) -> dict:
    return {"stepType": f"function-{kind}", "function": {"displayName": name}, "sourceLocation": {"file": file, "line": "1"}}


def record(identifier: int, content: bytes = b"", shape: bytes = b"", kind: InputKind = InputKind.BYTES) -> bytes:
    assert len(content) == len(shape)
    return struct.pack("<IIQ", identifier, kind, len(content)) + content + shape


def allocation(name: str, *inside: dict, file: str = HARNESS) -> list[dict]:
    return [edge("call", name, file), *inside, edge("return", name, LIBRARY.format(name=name))]


def requested(size: int) -> dict:
    return assigned("malloc_size", integer(size, 64), 1)


def new_object(value: Any) -> dict:
    return assigned("dynamic_object$3", value, 43, LIBRARY.format(name="malloc"))


def result_of(name: str, value: Any) -> dict:
    return assigned(f"goto_symex$$return_value$${name}", value, 58, LIBRARY.format(name=name))


def own_model_input(name: str) -> dict:
    return assigned("leanc_any_result", integer(1), 3, LIBRARY.format(name=name), hidden=True)


def test_the_second_value_of_a_variable_that_starts_arbitrary_counts():
    trace = [assigned("x", integer(value), 4) for value in (1, 2, 3, 4)]
    twice = replace(SITES, valued_twice=frozenset({Place(HARNESS, 4, "x")}))
    assert replay_inputs(trace, twice).data == b"".join(record(3, bytes([value, 0, 0, 0]), b"s...") for value in (2, 4))


def test_values_are_read_in_the_order_of_the_path():
    trace = [
        assigned("x", integer(1), 4),
        {**assigned("x", integer(9), 4), "assignmentType": "actual-parameter"},
        assigned("return_value_nondet_int$2", integer(0), 5, hidden=True),
        assigned("return_value_nondet_int$2", integer(2), 5),
        assigned("y", integer(2), 5),
        assigned("return_value_nondet_pair", members(a=integer(3), b=integer(4)), 6),
        assigned("return_value_nondet_pair.a", integer(3), 6),
        assigned("x", integer(5), 7),
        assigned("x", integer(6), 8),
        assigned("return_value_twice", integer(7), 8),
        assigned("x", integer(8), 4),
    ]
    read = replay_inputs(trace, SITES)
    expected = [
        record(3, b"\1\0\0\0", b"s..."),
        record(1, b"\2\0\0\0", b"s..."),
        record(2, b"\3\0\0\0\4\0\0\0", b"s...s..."),
        record(1, b"\5\0\0\0", b"s..."),
        record(3, b"\x08\0\0\0", b"s..."),
    ]
    assert (read.data, read.exact) == (b"".join(expected), True)


ONE_BYTE = elements(integer(9, 8))
NOTHING_KNOWN = record(ALLOCATION_ID, kind=InputKind.UNKNOWN)


@pytest.mark.parametrize(
    ("trace", "data", "exact"),
    [
        (
            allocation("malloc", requested(1), new_object(ONE_BYTE), result_of("malloc", pointer("dynamic_object"))),
            record(ALLOCATION_ID, b"\x09", b"s"),
            True,
        ),
        (allocation("malloc", result_of("malloc", pointer("NULL"))), record(ALLOCATION_ID, kind=InputKind.NULL_POINTER), True),
        (allocation("malloc", requested(1), new_object(None)), NOTHING_KNOWN, False),
        (allocation("malloc", requested(1 << 23), new_object({"name": "unknown"})), NOTHING_KNOWN, False),
        (allocation("calloc", new_object(ONE_BYTE)), NOTHING_KNOWN, True),
        (allocation("realloc", *allocation("malloc", new_object(ONE_BYTE), file=LIBRARY.format(name="realloc"))), NOTHING_KNOWN, False),
        (allocation("malloc", new_object(ONE_BYTE), file=LIBRARY.format(name="strdup")), b"", True),
        ([assigned("return_value___VERIFIER_nondet_int", integer(1), 3, LIBRARY.format(name="getchar"))], b"", False),
        ([assigned("return_value___VERIFIER_nondet_int", integer(1), 3, LIBRARY.format(name="free"))], b"", True),
        ([own_model_input("strcmp")], b"", False),
        ([own_model_input("leanc_memory")], b"", True),
        (
            allocation("malloc", requested(1), own_model_input("leanc_allocation_may_fail"), {**new_object(ONE_BYTE), "hidden": True}),
            record(ALLOCATION_ID, b"\x09", b"s"),
            True,
        ),
        (allocation("malloc", requested(1), own_model_input("leanc_errno_changed"), new_object(ONE_BYTE)), record(ALLOCATION_ID, b"\x09", b"s"), False),
        ([assigned("i", integer(1), 9)], b"", False),
        ([assigned("x", {"name": "union"}, 4)], record(3, kind=InputKind.UNKNOWN), False),
    ],
    ids=[
        "malloc", "malloc fails", "no content", "content not shown", "calloc", "realloc", "library allocation", "library input", "free",
        "own model", "own memory function", "own malloc", "own malloc with errno", "no site", "union",
    ],
)
def test_allocations_and_values_that_cannot_be_taken_over(trace, data, exact):
    read = replay_inputs(trace, SITES)
    assert (read.data, read.exact) == (data, exact)


def inside_of(name: str, file: str, *steps: dict) -> list[dict]:
    call, ended = edge("call", name), edge("return", name, file)
    return [{**call, "function": {"displayName": name, "sourceLocation": {"file": file, "line": "1"}}}, *steps, ended]


def without_a_location(steps: list[dict]) -> list[dict]:
    return [{key: value for key, value in steps[0].items() if key != "sourceLocation"}, *steps[1:]]


def test_a_call_without_a_location_belongs_to_the_function_that_runs():
    one = without_a_location(allocation("malloc", requested(1), new_object(ONE_BYTE)))
    known = record(ALLOCATION_ID, b"\x09", b"s")
    helper, library = inside_of("helper", "src/p.c", *one), inside_of("strdup", LIBRARY.format(name="strdup"), *one)
    trace = inside_of("main", HARNESS, *one, *helper, *library, *inside_of("cut", HARNESS)[:1], edge("return", "unknown"), *one)
    assert replay_inputs(trace, SITES).data == known * 3
    assert replay_inputs(one, SITES).data == b""
