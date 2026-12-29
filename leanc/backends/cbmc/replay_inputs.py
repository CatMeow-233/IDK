from __future__ import annotations

import re
import struct
from collections.abc import Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from enum import IntEnum, StrEnum
from typing import Any

from leanc.backends.counterexample.json_fields import as_dict, as_list
from leanc.backends.counterexample.locations import is_cprover_pseudo_file, location_from_cbmc
from leanc.foundation.models import Location

__all__ = [
    "ALLOCATION_ID", "HEADER", "InputKind", "InputSites", "MemoryImage", "Place", "ReplayInputs", "ValueKind", "memory_image", "replay_inputs",
]

ALLOCATION_ID = 0
POINTER_BITS = 64
BITS_PER_BYTE = 8
HEADER = "<IIQ"
UNKNOWN_BIT = "?"
NO_IMAGE = "!"
DIGITS_RE = re.compile("[01]+")
FLOAT_WIDTHS = (32, 64)
BOOL_TYPE = "_Bool"
UNSIGNED_WORD = "unsigned"
NULL_RE = re.compile(r"NULL|\(\(.*\)NULL\)")
RETURNED_RE = re.compile(r"return_value_(?P<function>\w+)(?:\$[0-9]+)?")
NEW_OBJECT_RE = re.compile(r"dynamic_object(?:\$[0-9]+)?")
FILLED_ALLOCATOR = "malloc"
REQUESTED_SIZE = "malloc_size"
CLEARED_ALLOCATOR = "calloc"
PARAMETER = "actual-parameter"
ALLOCATORS = frozenset({FILLED_ALLOCATOR, CLEARED_ALLOCATOR, "realloc"})
RETURN_VALUE = "goto_symex$$return_value$${function}"
MODEL_INPUT_PREFIXES = ("return_value___VERIFIER_nondet_", "leanc_any_")
MEMORY_MODELS = frozenset(
    f"<builtin-library-{name}>" for name in (*ALLOCATORS, "free", "__CPROVER_deallocate", "leanc_allocation_may_fail", "leanc_memory")
)


@dataclass(frozen=True)
class Place:
    file: str
    line: int
    name: str


@dataclass(frozen=True)
class InputSites:
    functions: Mapping[str, int]
    variables: Mapping[Place, int | None]
    assigned: Mapping[Place, str]
    in_order: bool = True
    starts_as_built: bool = True
    valued_twice: frozenset[Place] = frozenset()


class InputKind(IntEnum):
    BYTES = 0
    UNKNOWN = 1
    NULL_POINTER = 2


class ValueKind(StrEnum):
    SIGNED = "s"
    UNSIGNED = "u"
    BOOL = "b"
    FLOAT = "f"
    POINTER = "p"
    CONTINUED = "."


@dataclass(frozen=True)
class MemoryImage:
    content: bytes
    shape: bytes
    exact: bool


@dataclass(frozen=True)
class ReplayInputs:
    data: bytes
    exact: bool


def _leaves(value: Any) -> Iterator[tuple[str, ValueKind]]:
    described = as_dict(value)
    name, digits, spelled = described.get("name"), str(described.get("binary")), str(described.get("type"))
    if name == "struct":
        for member in as_list(described.get("members")):
            yield from _leaves(as_dict(member).get("value"))
    elif name == "array":
        for position, element in enumerate(as_list(described.get("elements"))):
            yield from _leaves(as_dict(element).get("value") if as_dict(element).get("index") == position else None)
    elif name in ("pointer", "unknown"):
        yield ("0" if NULL_RE.fullmatch(str(described.get("data"))) else UNKNOWN_BIT) * POINTER_BITS, ValueKind.POINTER
    elif not DIGITS_RE.fullmatch(digits) or name not in ("integer", "float"):
        yield NO_IMAGE, ValueKind.POINTER
    elif name == "float":
        known = len(digits) in FLOAT_WIDTHS
        yield (digits, ValueKind.FLOAT) if known else (UNKNOWN_BIT * len(digits), ValueKind.POINTER)
    elif spelled.endswith(BOOL_TYPE):
        yield str(int("1" in digits)).rjust(len(digits), "0"), ValueKind.BOOL
    else:
        yield digits, ValueKind.UNSIGNED if UNSIGNED_WORD in spelled else ValueKind.SIGNED


def _shape(leaves: Iterable[tuple[str, ValueKind]]) -> bytes:
    shape = ""
    end = 0
    for digits, kind in leaves:
        start, end = end, end + len(digits)
        whole = not start % BITS_PER_BYTE and not end % BITS_PER_BYTE
        size = -(-end // BITS_PER_BYTE) - len(shape)
        shape += kind.ljust(size, ValueKind.CONTINUED) if whole and size else ValueKind.UNSIGNED * size
    return shape.encode("ascii")


def memory_image(value: Any) -> MemoryImage | None:
    leaves = list(_leaves(value))
    bits = "".join(digits for digits, _ in reversed(leaves))
    if NO_IMAGE in bits or len(bits) % BITS_PER_BYTE:
        return None
    content = int(bits.replace(UNKNOWN_BIT, "0") or "0", 2).to_bytes(len(bits) // BITS_PER_BYTE, "little")
    return MemoryImage(content, _shape(leaves), UNKNOWN_BIT not in bits)


@dataclass
class _Allocation:
    function: str
    size: int = 0
    content: Any = None
    failed: bool = False


@dataclass
class _Reader:
    sites: InputSites
    exact: bool
    data: bytearray = field(default_factory=bytearray)
    allocation: _Allocation | None = None
    valued_once: set[Place] = field(default_factory=set)
    running: list[tuple[str, Location | None]] = field(default_factory=list)

    def put(self, identifier: int, kind: InputKind, content: bytes = b"", shape: bytes = b"") -> None:
        self.data += struct.pack(HEADER, identifier, kind, len(content)) + content + shape

    def put_value(self, identifier: int, value: Any, size: int | None = None) -> None:
        image = memory_image(value)
        if image is None or size not in (None, len(image.content)):
            self.exact = False
            self.put(identifier, InputKind.UNKNOWN)
            return
        self.exact = self.exact and image.exact
        self.put(identifier, InputKind.BYTES, image.content, image.shape)

    def step(self, step: dict) -> None:
        kind = step.get("stepType")
        if kind == "function-call":
            self.called(step)
        elif kind == "function-return":
            self.returned(step)
        elif kind == "assignment":
            self.assigned(step, str(step.get("lhs")))

    def called(self, step: dict) -> None:
        function = as_dict(step.get("function"))
        name = str(function.get("displayName"))
        location = location_from_cbmc(step.get("sourceLocation")) or (self.running[-1][1] if self.running else None)
        self.running.append((name, location_from_cbmc(function.get("sourceLocation"))))
        in_project = location is not None and bool(location.file) and not is_cprover_pseudo_file(location.file)
        if self.allocation is None and name in ALLOCATORS and in_project:
            self.allocation = _Allocation(name)

    def returned(self, step: dict) -> None:
        allocation, name = self.allocation, as_dict(step.get("function")).get("displayName")
        names = [running for running, _ in self.running]
        if name in names:
            del self.running[len(names) - 1 - names[::-1].index(name) :]
        if allocation is None or name != allocation.function:
            return
        self.allocation = None
        if allocation.failed:
            self.put(ALLOCATION_ID, InputKind.NULL_POINTER)
        elif allocation.function == FILLED_ALLOCATOR:
            self.put_value(ALLOCATION_ID, allocation.content, allocation.size)
        else:
            self.exact = self.exact and allocation.function == CLEARED_ALLOCATOR
            self.put(ALLOCATION_ID, InputKind.UNKNOWN)

    def assigned(self, step: dict, target: str) -> None:
        value = as_dict(step.get("value"))
        location = location_from_cbmc(step.get("sourceLocation"))
        if target.startswith(MODEL_INPUT_PREFIXES) and location is not None and is_cprover_pseudo_file(location.file):
            self.exact = self.exact and location.file in MEMORY_MODELS
            return
        if self.allocation is not None:
            if target == REQUESTED_SIZE:
                image = memory_image(value)
                self.allocation.size = int.from_bytes(image.content, "little") if image else 0
            elif NEW_OBJECT_RE.fullmatch(target):
                self.allocation.content = value
            elif target == RETURN_VALUE.format(function=self.allocation.function):
                self.allocation.failed = bool(NULL_RE.fullmatch(str(value.get("data"))))
            return
        if step.get("hidden") or step.get("assignmentType") == PARAMETER or location is None or location.file is None or location.line is None:
            return
        self.harness_value(Place(location.file, location.line, target), value)

    def harness_value(self, place: Place, value: dict) -> None:
        returned = RETURNED_RE.fullmatch(place.name)
        function = self.sites.assigned.get(place) if returned is None else returned["function"]
        if function in self.sites.functions:
            self.put_value(self.sites.functions[function], value)
        elif place in self.sites.valued_twice and place not in self.valued_once:
            self.valued_once.add(place)
        elif place in self.sites.variables:
            self.valued_once.discard(place)
            identifier = self.sites.variables[place]
            if identifier is None:
                self.exact = False
            else:
                self.put_value(identifier, value)


def replay_inputs(trace: Sequence[dict], sites: InputSites) -> ReplayInputs:
    reader = _Reader(sites, exact=sites.in_order and sites.starts_as_built)
    for step in trace:
        reader.step(step)
    return ReplayInputs(bytes(reader.data), reader.exact)
